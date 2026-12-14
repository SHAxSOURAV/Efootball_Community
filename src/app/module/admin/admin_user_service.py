from __future__ import annotations

import re
from datetime import timedelta
from typing import Any

from bson import ObjectId

from src.app.module.admin.admin_model import Admin
from src.app.module.admin.audit_log_model import AuditLog
from src.app.module.auth.auth_model import Auth
from src.app.module.auth.session_service import SessionService
from src.app.module.marketplace.marketplace_resolution_service import (
    freeze_active_orders_for_banned_user,
)
from src.app.module.marketplace.marketplace_service import (
    suspend_listings_for_banned_user,
)
from src.app.module.post.post_model import Post
from src.app.module.referral.referral_service import clawback_referrals_on_user_ban
from src.app.module.user.user_model import User
from src.connection.connect_redis import RedisService
from src.connection.socket_server import sio
from src.error.api_error import ApiError
from src.types.auth_types import AuthUserPayload
from src.util.base_document import utcnow
from src.util.email_helpers import EmailHelpers
from src.util.enum import EnumAccountStatus, EnumSocketEvent, EnumUserRole
from src.util.fire_and_forget import fire_and_forget
from src.util.http_status import status
from src.util.logger import error_logger

ROLE_WEIGHTS: dict[str, int] = {
    EnumUserRole.SUPER_ADMIN: 40,
    EnumUserRole.ADMIN: 30,
    EnumUserRole.DRIVER: 20,
    EnumUserRole.USER: 10,
}


def _oid(value: Any) -> ObjectId:
    return ObjectId(str(value))


async def manage_user_status(
    admin_user: AuthUserPayload,
    target_id: str,
    payload: dict[str, Any],
    ip: str = "unknown",
    user_agent: str = "",
) -> dict[str, Any]:
    """Manages user lifecycle status (BAN, SUSPEND, UNAPPROVE, ACTIVE, UNBAN)."""
    # 1. Resolve Target Account (allows searching by Auth _id or User profile _id)
    target_auth = await Auth.get_pymongo_collection().find_one({"_id": _oid(target_id)})
    target_user_id = None

    if not target_auth:
        user_doc = await User.get_pymongo_collection().find_one({"_id": _oid(target_id)})
        if user_doc and user_doc.get("authId"):
            target_auth = await Auth.get_pymongo_collection().find_one(
                {"_id": user_doc["authId"]}
            )
            target_user_id = user_doc["_id"]
    else:
        user_doc = await User.get_pymongo_collection().find_one(
            {"authId": target_auth["_id"]}
        )
        if user_doc:
            target_user_id = user_doc["_id"]

    if not target_auth:
        raise ApiError(status.NOT_FOUND, "Target account not found")

    # 2. Self-Action Prevention (Pillar 2)
    admin_auth_id = str(admin_user.get("authId") or "")
    if admin_auth_id == str(target_auth["_id"]):
        raise ApiError(
            status.BAD_REQUEST,
            "Self-action forbidden: You cannot ban or change status of your own account.",
        )

    # 3. Role Hierarchy Enforcement (Pillar 2)
    admin_role = admin_user.get("role", "")
    target_role = target_auth.get("role", "")
    admin_weight = ROLE_WEIGHTS.get(admin_role, 0)
    target_weight = ROLE_WEIGHTS.get(target_role, 0)

    if admin_weight <= target_weight:
        raise ApiError(
            status.FORBIDDEN,
            "Permission denied: You cannot change status of an account with equal or higher role privilege.",
        )

    action = payload["action"].upper()
    reason = payload.get("reason")
    internal_note = payload.get("internal_note")
    duration_hours = payload.get("duration_hours")
    revoke_sessions = payload.get("revoke_sessions", True)
    notify_user = payload.get("notify_user", True)

    current_status = target_auth.get("status") or (
        EnumAccountStatus.BANNED if target_auth.get("isBlocked") else EnumAccountStatus.ACTIVE
    )

    # 4. Idempotency Check (Pillar 6)
    if current_status == action and action not in ("SUSPEND",):
        return {
            "authId": str(target_auth["_id"]),
            "email": target_auth["email"],
            "status": current_status,
            "unchanged": True,
            "message": f"Account is already in {action} state.",
        }

    now = utcnow()
    ban_expires_at = None
    banned_at = None
    banned_by = None
    ban_reason = None
    unapproved_at = None

    # 5. State Machine & Duration Calculations (Pillar 3)
    if action == "BAN":
        new_status = EnumAccountStatus.BANNED
        is_blocked = True
        is_active = False
        banned_at = now
        banned_by = _oid(admin_auth_id)
        ban_reason = reason
        redis_ttl = 2592000  # 30 days
    elif action == "SUSPEND":
        new_status = EnumAccountStatus.SUSPENDED
        is_blocked = True
        is_active = False
        banned_at = now
        banned_by = _oid(admin_auth_id)
        ban_reason = reason
        hours = duration_hours or 24
        ban_expires_at = now + timedelta(hours=hours)
        redis_ttl = int(hours * 3600)
    elif action == "UNAPPROVE":
        new_status = EnumAccountStatus.UNAPPROVED
        is_blocked = True
        is_active = False
        unapproved_at = now
        ban_reason = reason
        redis_ttl = 2592000
    elif action in ("UNBAN", "ACTIVE"):
        new_status = EnumAccountStatus.ACTIVE
        is_blocked = False
        is_active = True
        redis_ttl = 0
    else:
        raise ApiError(status.BAD_REQUEST, f"Unsupported action: {action}")

    # 6. Atomic MongoDB Persistence (Pillar 3)
    update_fields: dict[str, Any] = {
        "status": new_status,
        "isBlocked": is_blocked,
        "isActive": is_active,
        "bannedAt": banned_at,
        "bannedBy": banned_by,
        "banReason": ban_reason,
        "banExpiresAt": ban_expires_at,
        "unapprovedAt": unapproved_at,
        "updatedAt": now,
    }
    await Auth.get_pymongo_collection().update_one(
        {"_id": target_auth["_id"]}, {"$set": update_fields}
    )

    # 7. Instant Token Invalidation, Redis Blacklist & Socket Force Logout (Pillars 1 & 4)
    if is_blocked:
        if revoke_sessions:
            await SessionService.revoke_all_user_sessions(target_auth["_id"])
            await RedisService.ban_user(target_auth["_id"], duration_seconds=redis_ttl)

        force_logout_payload = {
            "action": action,
            "status": new_status,
            "reason": reason or "Your account has been restricted by administration.",
            "expiresAt": ban_expires_at.isoformat() if ban_expires_at else None,
        }
        try:
            target_rooms = [str(target_auth["_id"])]
            if target_user_id:
                target_rooms.append(str(target_user_id))
            for room_id in set(target_rooms):
                await sio.emit(
                    EnumSocketEvent.FORCE_LOGOUT, force_logout_payload, room=room_id
                )
        except Exception as exc:
            error_logger.error(f"Socket FORCE_LOGOUT emit error: {exc}")
    else:
        # User unbanned / reactivated: clear Redis ban immediately
        await RedisService.unban_user(target_auth["_id"])

    # 8. Immutable Audit Trail (Pillar 5)
    if action == "BAN":
        fire_and_forget(
            clawback_referrals_on_user_ban(
                target_auth["_id"], admin_user, reason or "Account banned"
            )
        )
    if action in ("BAN", "SUSPEND", "UNAPPROVE"):
        fire_and_forget(suspend_listings_for_banned_user(target_auth["_id"]))
        fire_and_forget(
            freeze_active_orders_for_banned_user(
                target_auth["_id"], reason or f"Account {action}"
            )
        )

    audit_log = AuditLog(
        action=f"USER_{action}",
        performedBy=_oid(admin_auth_id),
        performedByRole=admin_role,
        targetAuthId=target_auth["_id"],
        targetUserId=_oid(target_user_id) if target_user_id else None,
        targetEmail=target_auth["email"],
        targetRole=target_role,
        reason=reason,
        internalNote=internal_note,
        oldStatus=current_status,
        newStatus=new_status,
        ip=ip,
        userAgent=user_agent,
        metadata={
            "durationHours": duration_hours,
            "banExpiresAt": ban_expires_at.isoformat() if ban_expires_at else None,
            "revokeSessions": revoke_sessions,
            "notifyUser": notify_user,
        },
    )
    await audit_log.insert()

    # 9. Asynchronous Transactional Notification (Pillars 4 & 6)
    if notify_user:
        fire_and_forget(
            EmailHelpers.send_account_status_email(
                email=target_auth["email"],
                data={
                    "name": target_auth.get("name", "User"),
                    "action": action,
                    "reason": reason or "Administrative decision.",
                    "expiresAt": ban_expires_at.strftime("%Y-%m-%d %H:%M:%S UTC")
                    if ban_expires_at
                    else None,
                },
            )
        )

    return {
        "authId": str(target_auth["_id"]),
        "targetUserId": str(target_user_id) if target_user_id else None,
        "email": target_auth["email"],
        "previousStatus": current_status,
        "status": new_status,
        "isBlocked": is_blocked,
        "banExpiresAt": ban_expires_at,
        "auditLogId": str(audit_log.id),
        "message": f"User status successfully updated to {new_status}.",
    }


async def get_all_users(
    query_params: dict[str, Any],
    requester: AuthUserPayload | None = None,
) -> dict[str, Any]:
    """Retrieves paginated lightweight user summaries with filters.

    - Excludes ADMIN and SUPER_ADMIN by default.
    - Only SUPER_ADMIN can filter by ADMIN or SUPER_ADMIN roles.
    - Supports status filters including BANNED, SUSPENDED, UNAPPROVED, ACTIVE, UNVERIFIED.
    """
    requester_role = requester.get("role", "") if requester else ""
    requested_role = str(query_params.get("role", "")).strip().upper()

    if requested_role in (EnumUserRole.ADMIN, EnumUserRole.SUPER_ADMIN):
        if requester_role != EnumUserRole.SUPER_ADMIN:
            raise ApiError(
                status.FORBIDDEN,
                "Only Super Admin can view administrator accounts.",
            )

    filter_query: dict[str, Any] = {"isDeleted": {"$ne": True}}

    # 1. Filter by status (ACTIVE, BANNED, SUSPENDED, UNAPPROVED, UNVERIFIED)
    status_filter = query_params.get("status")
    if status_filter:
        status_upper = status_filter.upper()
        if status_upper == "BANNED":
            filter_query["$or"] = [
                {"status": "BANNED"},
                {"isBlocked": True},
            ]
        elif status_upper == "UNVERIFIED":
            filter_query["$or"] = [
                {"isVerified": False},
                {"isActive": {"$ne": True}},
            ]
        else:
            filter_query["status"] = status_upper

    # Direct isBlocked / isVerified filters if explicitly passed
    if "isBlocked" in query_params:
        filter_query["isBlocked"] = (
            str(query_params["isBlocked"]).lower() == "true"
        )
    if "isVerified" in query_params:
        filter_query["isVerified"] = (
            str(query_params["isVerified"]).lower() == "true"
        )

    # 2. Filter by role (non-admin by default; ADMIN/SUPER_ADMIN strictly for SUPER_ADMIN)
    if requested_role:
        filter_query["role"] = requested_role
    else:
        filter_query["role"] = {
            "$nin": [EnumUserRole.ADMIN, EnumUserRole.SUPER_ADMIN]
        }

    # 3. Search Term (case-insensitive regex on name/email, plus direct ObjectId lookup)
    search_term = str(query_params.get("searchTerm", "")).strip()
    if search_term:
        escaped_term = re.escape(search_term)
        name_regex = {"$regex": escaped_term, "$options": "i"}
        email_regex = {"$regex": escaped_term, "$options": "i"}
        search_or: list[dict[str, Any]] = [
            {"name": name_regex},
            {"email": email_regex},
        ]
        if ObjectId.is_valid(search_term):
            search_or.append({"_id": ObjectId(search_term)})
        if "$or" in filter_query:
            filter_query["$and"] = [
                {"$or": filter_query.pop("$or")},
                {"$or": search_or},
            ]
        else:
            filter_query["$or"] = search_or

    page = max(1, int(query_params.get("page", 1)))
    limit = max(1, min(100, int(query_params.get("limit", 20))))
    skip_count = str(query_params.get("skipCount", "")).strip().lower() in (
        "1",
        "true",
        "yes",
    )
    skip = (page - 1) * limit

    # Sort order: if searching for banned users, sort by bannedAt desc, else createdAt desc
    sort_field = (
        "bannedAt"
        if status_filter and status_filter.upper() == "BANNED"
        else "createdAt"
    )

    projection = {
        "_id": 1,
        "name": 1,
        "email": 1,
        "role": 1,
        "status": 1,
        "isBlocked": 1,
        "isActive": 1,
        "isVerified": 1,
        "createdAt": 1,
    }

    cursor = (
        Auth.get_pymongo_collection()
        .find(filter_query, projection)
        .sort([(sort_field, -1), ("_id", -1)])
        .skip(skip)
        .limit(limit)
    )
    auth_docs = await cursor.to_list(length=limit)
    if skip_count:
        total = len(auth_docs)
        total_page = 1
    else:
        total = await Auth.get_pymongo_collection().count_documents(filter_query)
        total_page = (total + limit - 1) // limit if total > 0 else 1

    if not auth_docs:
        return {
            "data": [],
            "meta": {
                "page": page,
                "limit": limit,
                "total": total,
                "totalPage": total_page,
            },
        }

    # 4. Lightweight Application-Level Batch Population (Dual primary index query via $in)
    auth_ids = [doc["_id"] for doc in auth_docs]

    user_cursor = User.get_pymongo_collection().find(
        {"authId": {"$in": auth_ids}},
        {
            "authId": 1,
            "profile_image": 1,
            "playStyle": 1,
            "favoriteFormation": 1,
            "isOnline": 1,
        },
    )
    user_profiles = {
        p["authId"]: p for p in await user_cursor.to_list(length=len(auth_ids))
    }

    admin_auth_ids = [
        doc["_id"]
        for doc in auth_docs
        if doc.get("role") in (EnumUserRole.ADMIN, EnumUserRole.SUPER_ADMIN)
    ]
    admin_profiles: dict[Any, dict[str, Any]] = {}
    if admin_auth_ids:
        admin_cursor = Admin.get_pymongo_collection().find(
            {"authId": {"$in": admin_auth_ids}},
            {
                "authId": 1,
                "profile_image": 1,
                "playStyle": 1,
                "favoriteFormation": 1,
            },
        )
        admin_profiles = {
            a["authId"]: a
            for a in await admin_cursor.to_list(length=len(admin_auth_ids))
        }

    # Batch post count per user via indexed $match + $group (skip in lightweight picker mode)
    post_counts: dict[Any, int] = {}
    if not skip_count:
        post_count_cursor = await Post.get_pymongo_collection().aggregate(
            [
                {"$match": {"authorId": {"$in": auth_ids}, "isDeleted": {"$ne": True}}},
                {"$group": {"_id": "$authorId", "count": {"$sum": 1}}},
            ]
        )
        post_counts = {
            row["_id"]: int(row["count"])
            for row in await post_count_cursor.to_list(length=len(auth_ids))
        }

    # 5. Lightweight List Summary Response
    results = []
    for doc in auth_docs:
        auth_id = doc["_id"]
        profile = user_profiles.get(auth_id) or admin_profiles.get(auth_id) or {}

        results.append(
            {
                "authId": str(auth_id),
                "profileId": str(profile.get("_id")) if profile.get("_id") else None,
                "name": doc.get("name"),
                "email": doc.get("email"),
                "role": doc.get("role"),
                "status": doc.get("status")
                or ("BANNED" if doc.get("isBlocked") else "ACTIVE"),
                "isBlocked": bool(doc.get("isBlocked", False)),
                "isActive": bool(doc.get("isActive", False)),
                "isVerified": bool(
                    doc.get("isVerified")
                    if doc.get("isVerified") is not None
                    else doc.get("isActive", False)
                ),
                "profile_image": profile.get("profile_image"),
                "playStyle": profile.get("playStyle"),
                "favoriteFormation": profile.get("favoriteFormation"),
                "isOnline": bool(profile.get("isOnline", False)),
                "postCount": post_counts.get(auth_id, 0),
                "createdAt": doc.get("createdAt"),
            }
        )

    return {
        "data": results,
        "meta": {
            "page": page,
            "limit": limit,
            "total": total,
            "totalPage": total_page,
        },
    }


async def get_user_by_id(
    target_id: str,
    requester: AuthUserPayload | None = None,
) -> dict[str, Any]:
    """Retrieves full profile, eFootball metadata, and moderation details for one user."""
    try:
        oid = _oid(target_id)
    except Exception as exc:
        raise ApiError(status.BAD_REQUEST, "Invalid user ID format.") from exc

    safe_auth_projection = {
        "password": 0,
        "verificationCode": 0,
        "verificationCodeExpire": 0,
        "activationCode": 0,
        "activationCodeExpire": 0,
    }

    auth_doc = await Auth.get_pymongo_collection().find_one(
        {"_id": oid, "isDeleted": {"$ne": True}}, safe_auth_projection
    )
    profile_doc: dict[str, Any] | None = None

    if not auth_doc:
        profile_doc = await User.get_pymongo_collection().find_one({"_id": oid})
        if not profile_doc:
            profile_doc = await Admin.get_pymongo_collection().find_one({"_id": oid})
        if profile_doc and profile_doc.get("authId"):
            auth_doc = await Auth.get_pymongo_collection().find_one(
                {"_id": profile_doc["authId"], "isDeleted": {"$ne": True}},
                safe_auth_projection,
            )

    if not auth_doc:
        raise ApiError(status.NOT_FOUND, "User not found")

    target_role = auth_doc.get("role", EnumUserRole.USER)
    requester_role = requester.get("role", "") if requester else ""
    if (
        target_role in (EnumUserRole.ADMIN, EnumUserRole.SUPER_ADMIN)
        and requester_role != EnumUserRole.SUPER_ADMIN
    ):
        raise ApiError(
            status.FORBIDDEN,
            "Only Super Admin can view administrator account details.",
        )

    if not profile_doc:
        col = (
            Admin.get_pymongo_collection()
            if target_role in (EnumUserRole.ADMIN, EnumUserRole.SUPER_ADMIN)
            else User.get_pymongo_collection()
        )
        profile_doc = await col.find_one({"authId": auth_doc["_id"]}) or {}

    banned_by_info = None
    if auth_doc.get("bannedBy"):
        admin_info = await Admin.get_pymongo_collection().find_one(
            {"authId": auth_doc["bannedBy"]},
            {"authId": 1, "name": 1, "email": 1},
        )
        if admin_info:
            banned_by_info = {
                "authId": str(auth_doc["bannedBy"]),
                "name": admin_info.get("name"),
                "email": admin_info.get("email"),
            }
        else:
            banned_by_info = {"authId": str(auth_doc["bannedBy"])}

    post_count = await Post.get_pymongo_collection().count_documents(
        {"authorId": auth_doc["_id"], "isDeleted": {"$ne": True}}
    )

    return {
        "authId": str(auth_doc["_id"]),
        "profileId": str(profile_doc.get("_id")) if profile_doc.get("_id") else None,
        "name": profile_doc.get("name") or auth_doc.get("name"),
        "email": auth_doc.get("email"),
        "role": target_role,
        "status": auth_doc.get("status")
        or ("BANNED" if auth_doc.get("isBlocked") else "ACTIVE"),
        "isBlocked": bool(auth_doc.get("isBlocked", False)),
        "isActive": bool(auth_doc.get("isActive", False)),
        "isVerified": bool(
            auth_doc.get("isVerified")
            if auth_doc.get("isVerified") is not None
            else auth_doc.get("isActive", False)
        ),
        "profile_image": profile_doc.get("profile_image"),
        "game_plan_image": profile_doc.get("game_plan_image"),
        "phoneNumber": profile_doc.get("phoneNumber"),
        "gender": profile_doc.get("gender"),
        "dateOfBirth": profile_doc.get("dateOfBirth"),
        "playStyle": profile_doc.get("playStyle"),
        "favoritePlayer": profile_doc.get("favoritePlayer"),
        "favoriteFormation": profile_doc.get("favoriteFormation"),
        "profileCompleted": bool(profile_doc.get("profileCompleted", False)),
        "address": profile_doc.get("address"),
        "isOnline": bool(profile_doc.get("isOnline", False)),
        "postCount": int(post_count),
        "authProvider": (
            "GOOGLE"
            if auth_doc.get("googleId")
            else ("APPLE" if auth_doc.get("appleId") else "EMAIL_PASSWORD")
        ),
        "failedLoginAttempts": int(auth_doc.get("failedLoginAttempts") or 0),
        "lockUntil": auth_doc.get("lockUntil"),
        "bannedAt": auth_doc.get("bannedAt"),
        "banReason": auth_doc.get("banReason"),
        "banExpiresAt": auth_doc.get("banExpiresAt"),
        "bannedBy": banned_by_info,
        "unapprovedAt": auth_doc.get("unapprovedAt"),
        "createdAt": auth_doc.get("createdAt"),
        "updatedAt": profile_doc.get("updatedAt") or auth_doc.get("updatedAt"),
    }


async def get_audit_logs(query_params: dict[str, Any]) -> dict[str, Any]:
    """Retrieves paginated audit logs with optional filtering (Pillar 5)."""
    filter_query: dict[str, Any] = {}
    if query_params.get("action"):
        filter_query["action"] = query_params["action"]
    if query_params.get("targetAuthId"):
        filter_query["targetAuthId"] = _oid(query_params["targetAuthId"])
    if query_params.get("performedBy"):
        filter_query["performedBy"] = _oid(query_params["performedBy"])

    page = max(1, int(query_params.get("page", 1)))
    limit = max(1, min(100, int(query_params.get("limit", 20))))
    skip = (page - 1) * limit

    cursor = (
        AuditLog.get_pymongo_collection()
        .find(filter_query)
        .sort("createdAt", -1)
        .skip(skip)
        .limit(limit)
    )
    docs = await cursor.to_list(length=limit)
    total = await AuditLog.get_pymongo_collection().count_documents(filter_query)
    total_page = (total + limit - 1) // limit if total > 0 else 1

    formatted_docs = []
    for doc in docs:
        doc["_id"] = str(doc["_id"])
        doc["performedBy"] = str(doc.get("performedBy", ""))
        doc["targetAuthId"] = str(doc.get("targetAuthId", ""))
        if doc.get("targetUserId"):
            doc["targetUserId"] = str(doc["targetUserId"])
        formatted_docs.append(doc)

    return {
        "data": formatted_docs,
        "meta": {
            "page": page,
            "limit": limit,
            "total": total,
            "totalPage": total_page,
        },
    }
