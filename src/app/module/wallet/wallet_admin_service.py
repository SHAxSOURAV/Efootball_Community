"""Admin Top-Up Queue, Balance Adjustments, and Fraud Ban Service."""

import asyncio
import re
from datetime import UTC, timedelta
from typing import Any

from beanie import PydanticObjectId
from bson import ObjectId
from pymongo import ReturnDocument
from pymongo.asynchronous.client_session import AsyncClientSession

from src.app.module.auth.auth_model import Auth
from src.app.module.user.user_model import User
from src.app.module.wallet.wallet_ledger_service import (
    resolve_wallet_profile as _resolve_profile,
)
from src.app.module.wallet.wallet_ledger_service import (
    run_in_transaction as _run_in_transaction,
)
from src.app.module.wallet.wallet_ledger_service import (
    wallet_oid as _oid,
)
from src.app.module.wallet.wallet_ledger_service import (
    write_coin_audit as _write_coin_audit,
)
from src.app.module.wallet.wallet_model import (
    CoinBan,
    CoinLedger,
    TopUpRequest,
    Wallet,
    WalletConfig,
)
from src.config import config
from src.connection.connect_redis import get_redis_client
from src.error.api_error import ApiError
from src.types.auth_types import AuthUserPayload
from src.util.base_document import utcnow
from src.util.cache_helpers import distributed_lock
from src.util.email_helpers import EmailHelpers
from src.util.enum import EnumAuditAction, EnumNotificationType, EnumUserRole
from src.util.fire_and_forget import fire_and_forget
from src.util.http_status import status
from src.util.post_notification import post_notification
from src.util.serialize import serialize


async def expire_stale_topups_for_admin(auth_oid: ObjectId | None = None) -> int:
    """Expires PENDING top-up requests older than TOPUP_PENDING_EXPIRY_HOURS."""
    now = utcnow()
    query: dict[str, Any] = {"status": "PENDING", "expiresAt": {"$lte": now}}
    if auth_oid is not None:
        query["authId"] = auth_oid

    col = TopUpRequest.get_pymongo_collection()
    stale = await col.find(query, {"_id": 1, "userId": 1, "trxId": 1}).to_list(
        length=200
    )
    if not stale:
        return 0

    stale_ids = [d["_id"] for d in stale]
    res = await col.update_many(
        {"_id": {"$in": stale_ids}, "status": "PENDING"},
        {
            "$set": {
                "status": "EXPIRED",
                "adminNote": "Automatically expired after 72 hours without review",
                "updatedAt": now,
            }
        },
    )
    for item in stale:
        fire_and_forget(
            post_notification(
                title="Top-Up Request Expired",
                message=f"Your bKash request (TrxID: {item.get('trxId', '')}) expired after 72h.",
                to_id=str(item["userId"]),
                notification_type=EnumNotificationType.PAYMENT,
                data={"type": "wallet", "action": "topup_expired"},
            )
        )
    return int(res.modified_count or 0)


async def admin_list_topups(query_params: dict[str, Any]) -> dict[str, Any]:
    await expire_stale_topups_for_admin()
    page = max(1, int(query_params.get("page", 1)))
    limit = max(1, min(50, int(query_params.get("limit", 15))))
    skip = (page - 1) * limit
    status_filter = str(query_params.get("status", "PENDING")).strip().upper()
    search = str(query_params.get("search", "")).strip()

    filter_query: dict[str, Any] = {}
    if status_filter and status_filter != "ALL":
        filter_query["status"] = status_filter
    if search:
        regex = {"$regex": re.escape(search), "$options": "i"}
        or_clauses: list[dict[str, Any]] = [
            {"trxId": regex},
            {"senderNumber": regex},
            {"deviceId": regex},
            {"ipAddress": regex},
            {"userName": regex},
            {"userEmail": regex},
        ]
        if ObjectId.is_valid(search):
            oid = ObjectId(search)
            or_clauses.extend([{"userId": oid}, {"authId": oid}, {"_id": oid}])
        filter_query["$or"] = or_clauses

    col = TopUpRequest.get_pymongo_collection()
    docs, total, pending_total, cfg_doc = await asyncio.gather(
        col.find(filter_query)
        .sort([("createdAt", -1)])
        .skip(skip)
        .limit(limit)
        .to_list(length=limit),
        col.count_documents(filter_query),
        col.count_documents({"status": "PENDING"}),
        get_or_create_wallet_config(),
    )

    auth_oids = list({d["authId"] for d in docs if d.get("authId")})
    now = utcnow()
    banned_auth_ids: set[str] = set()
    if auth_oids:
        ban_rows = (
            await CoinBan.get_pymongo_collection()
            .find(
                {
                    "authId": {"$in": auth_oids},
                    "revokedAt": None,
                    "$or": [{"bannedUntil": None}, {"bannedUntil": {"$gt": now}}],
                },
                {"authId": 1},
            )
            .to_list(length=len(auth_oids))
        )
        banned_auth_ids = {str(b["authId"]) for b in ban_rows}

    items = []
    for d in docs:
        item = serialize(d)
        item["isCoinBanned"] = str(d["authId"]) in banned_auth_ids
        items.append(item)

    total_page = (total + limit - 1) // limit if total > 0 else 1
    return {
        "data": items,
        "meta": {
            "page": page,
            "limit": limit,
            "total": total,
            "totalPage": total_page,
            "pendingTotal": pending_total,
            "coinName": config.coin.coin_name,
            "coinsPerBdt": config.coin.coins_per_bdt,
            "bkashNumber": str(cfg_doc.get("bkashNumber") or config.coin.bkash_number),
        },
    }


async def admin_reject_topup(
    admin: AuthUserPayload, request_id: str, payload: dict[str, Any]
) -> dict[str, Any]:
    req_oid = _oid(request_id, "top-up request ID")
    admin_oid = _oid(admin["authId"], "admin authId")
    now = utcnow()
    note = payload.get("adminNote")

    updated = await TopUpRequest.get_pymongo_collection().find_one_and_update(
        {"_id": req_oid, "status": "PENDING"},
        {
            "$set": {
                "status": "REJECTED",
                "adminNote": note,
                "reviewedBy": admin_oid,
                "reviewedAt": now,
                "updatedAt": now,
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    if not updated:
        raise ApiError(status.CONFLICT, "Only PENDING requests can be rejected")

    await _write_coin_audit(
        admin,
        EnumAuditAction.COIN_TOPUP_REJECTED,
        updated["authId"],
        updated["userId"],
        updated.get("userEmail", ""),
        "PENDING",
        "REJECTED",
        note=note,
        metadata={"requestId": str(req_oid), "trxId": updated["trxId"]},
    )

    fire_and_forget(
        post_notification(
            title="Top-Up Request Rejected",
            message=note
            or f"Your bKash request (TrxID: {updated['trxId']}) was rejected.",
            to_id=str(updated["userId"]),
            sender_id=str(admin.get("userId") or ""),
            notification_type=EnumNotificationType.PAYMENT,
            data={"type": "wallet", "action": "topup_rejected", "requestId": str(req_oid)},
        )
    )
    return serialize(updated)


async def admin_reopen_topup(
    admin: AuthUserPayload, request_id: str, payload: dict[str, Any]
) -> dict[str, Any]:
    """Reopens a mistakenly REJECTED or EXPIRED request back to PENDING."""
    req_oid = _oid(request_id, "top-up request ID")
    admin_oid = _oid(admin["authId"], "admin authId")
    now = utcnow()
    note = payload.get("adminNote")

    updated = await TopUpRequest.get_pymongo_collection().find_one_and_update(
        {"_id": req_oid, "status": {"$in": ["REJECTED", "EXPIRED"]}},
        {
            "$set": {
                "status": "PENDING",
                "adminNote": note,
                "reopenedBy": admin_oid,
                "reopenedAt": now,
                "expiresAt": now + timedelta(hours=config.coin.pending_expiry_hours),
                "updatedAt": now,
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    if not updated:
        raise ApiError(
            status.CONFLICT, "Only REJECTED or EXPIRED requests can be reopened"
        )

    await _write_coin_audit(
        admin,
        EnumAuditAction.COIN_TOPUP_REOPENED,
        updated["authId"],
        updated["userId"],
        updated.get("userEmail", ""),
        "REJECTED",
        "PENDING",
        note=note,
        metadata={"requestId": str(req_oid), "trxId": updated["trxId"]},
    )
    return serialize(updated)


async def admin_reassign_topup(
    admin: AuthUserPayload, request_id: str, payload: dict[str, Any]
) -> dict[str, Any]:
    """Reassigns a PENDING TrxID claim to the legitimate owner in front-running disputes."""
    req_oid = _oid(request_id, "top-up request ID")
    target_oid = _oid(payload["targetUserId"], "targetUserId")
    note = str(payload["adminNote"])

    target_profile = await User.get_pymongo_collection().find_one(
        {"$or": [{"_id": target_oid}, {"authId": target_oid}]},
        {"_id": 1, "authId": 1, "name": 1, "email": 1},
    )
    if not target_profile:
        raise ApiError(status.NOT_FOUND, "Target user not found")

    now = utcnow()
    updated = await TopUpRequest.get_pymongo_collection().find_one_and_update(
        {"_id": req_oid, "status": "PENDING"},
        {
            "$set": {
                "userId": target_profile["_id"],
                "authId": target_profile["authId"],
                "userName": target_profile.get("name") or "Player",
                "userEmail": target_profile.get("email") or "",
                "adminNote": f"Reassigned: {note}",
                "updatedAt": now,
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    if not updated:
        raise ApiError(status.CONFLICT, "Only PENDING requests can be reassigned")

    await _write_coin_audit(
        admin,
        EnumAuditAction.COIN_TOPUP_REASSIGNED,
        target_profile["authId"],
        target_profile["_id"],
        target_profile.get("email", ""),
        "PENDING",
        "PENDING",
        note=note,
        metadata={"requestId": str(req_oid), "trxId": updated["trxId"]},
    )
    return serialize(updated)


async def admin_adjust_balance(
    admin: AuthUserPayload, payload: dict[str, Any]
) -> dict[str, Any]:
    """Manual admin credit/debit adjustment with immutable ledger & audit trail."""
    target_auth_oid = _oid(payload["targetAuthId"], "targetAuthId")
    admin_oid = _oid(admin["authId"], "admin authId")
    amount = int(payload["amount"])
    note = str(payload["note"])
    idem_key = str(payload["idempotencyKey"])

    profile = await _resolve_profile(target_auth_oid)
    target_user_oid = ObjectId(str(profile["_id"]))

    async def _tx(session: AsyncClientSession | None) -> dict[str, Any]:
        ledger_col = CoinLedger.get_pymongo_collection()
        existing = await ledger_col.find_one(
            {
                "authId": target_auth_oid,
                "type": "ADMIN_ADJUSTMENT",
                "idempotencyKey": idem_key,
            },
            session=session,
        )
        if existing:
            return serialize(existing)

        now = utcnow()
        query: dict[str, Any] = {"authId": target_auth_oid}
        if amount < 0:
            query["balance"] = {"$gte": abs(amount)}

        wallet = await Wallet.get_pymongo_collection().find_one_and_update(
            query,
            {
                "$inc": {"balance": amount},
                "$set": {"updatedAt": now},
                "$setOnInsert": {
                    "userId": target_user_oid,
                    "authId": target_auth_oid,
                    "isFrozen": False,
                    "isDeleted": False,
                    "deletedAt": None,
                    "createdAt": now,
                },
            },
            upsert=amount > 0,
            return_document=ReturnDocument.AFTER,
            session=session,
        )
        if not wallet:
            raise ApiError(
                status.BAD_REQUEST, "Insufficient wallet balance for debit adjustment"
            )

        ledger_doc = {
            "userId": target_user_oid,
            "authId": target_auth_oid,
            "type": "ADMIN_ADJUSTMENT",
            "amount": amount,
            "balanceAfter": int(wallet["balance"]),
            "referenceId": f"admin:{admin_oid}",
            "idempotencyKey": idem_key,
            "note": note,
            "performedBy": admin_oid,
            "isDeleted": False,
            "deletedAt": None,
            "createdAt": now,
            "updatedAt": now,
        }
        ins = await ledger_col.insert_one(ledger_doc, session=session)
        ledger_doc["_id"] = ins.inserted_id

        await _write_coin_audit(
            admin,
            EnumAuditAction.COIN_ADJUSTMENT,
            target_auth_oid,
            target_user_oid,
            profile.get("email", ""),
            "ACTIVE",
            "ACTIVE",
            note=note,
            metadata={"amount": amount, "balanceAfter": int(wallet["balance"])},
            session=session,
        )
        return serialize(ledger_doc)

    return await _run_in_transaction(_tx)


async def admin_create_ban(
    admin: AuthUserPayload, payload: dict[str, Any]
) -> dict[str, Any]:
    """Bans a user (and optionally their Android device_id) for durationHours or permanently."""
    target_auth_oid = _oid(payload["targetAuthId"], "targetAuthId")
    admin_oid = _oid(admin["authId"], "admin authId")
    if str(target_auth_oid) == str(admin_oid):
        raise ApiError(status.BAD_REQUEST, "You cannot ban yourself")

    profile = await _resolve_profile(target_auth_oid)
    target_user_oid = ObjectId(str(profile["_id"]))
    now = utcnow()
    duration_hours = payload.get("durationHours")
    banned_until = (
        now + timedelta(hours=int(duration_hours))
        if duration_hours is not None
        else None
    )

    ban_doc = CoinBan(
        authId=PydanticObjectId(target_auth_oid),
        userId=PydanticObjectId(target_user_oid),
        deviceId=payload.get("deviceId"),
        reason=payload["reason"],
        bannedUntil=banned_until,
        bannedBy=PydanticObjectId(admin_oid),
        createdAt=now,
        updatedAt=now,
    )
    await ban_doc.insert()

    if payload.get("autoRejectPending", True):
        await TopUpRequest.get_pymongo_collection().update_many(
            {"authId": target_auth_oid, "status": "PENDING"},
            {
                "$set": {
                    "status": "REJECTED",
                    "adminNote": f"Auto-rejected due to fraud ban: {payload['reason']}",
                    "reviewedBy": admin_oid,
                    "reviewedAt": now,
                    "updatedAt": now,
                }
            },
        )

    await _write_coin_audit(
        admin,
        EnumAuditAction.COIN_BAN,
        target_auth_oid,
        target_user_oid,
        profile.get("email", ""),
        "ACTIVE",
        "BANNED",
        reason=payload["reason"],
        metadata={
            "banId": str(ban_doc.id),
            "deviceId": payload.get("deviceId"),
            "durationHours": duration_hours,
        },
    )

    fire_and_forget(
        post_notification(
            title="Wallet Access Suspended",
            message=f"Your coin wallet access was suspended. Reason: {payload['reason']}",
            to_id=str(target_user_oid),
            sender_id=str(admin.get("userId") or ""),
            notification_type=EnumNotificationType.SECURITY,
            data={"type": "wallet", "action": "coin_ban"},
        )
    )
    return serialize(ban_doc.model_dump(by_alias=True))


async def admin_revoke_ban(
    admin: AuthUserPayload, ban_id: str, payload: dict[str, Any]
) -> dict[str, Any]:
    """Revokes an active coin ban without deleting historical ban rows."""
    ban_oid = _oid(ban_id, "ban ID")
    admin_oid = _oid(admin["authId"], "admin authId")
    now = utcnow()
    revoke_note = payload.get("revokeNote")

    updated = await CoinBan.get_pymongo_collection().find_one_and_update(
        {"_id": ban_oid, "revokedAt": None},
        {
            "$set": {
                "revokedAt": now,
                "revokedBy": admin_oid,
                "revokeNote": revoke_note,
                "updatedAt": now,
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    if not updated:
        raise ApiError(status.NOT_FOUND, "Active ban record not found")

    await _write_coin_audit(
        admin,
        EnumAuditAction.COIN_UNBAN,
        updated["authId"],
        updated.get("userId"),
        "",
        "BANNED",
        "ACTIVE",
        note=revoke_note,
        metadata={"banId": str(ban_oid)},
    )
    return serialize(updated)


async def admin_list_bans(query_params: dict[str, Any]) -> dict[str, Any]:
    page = max(1, int(query_params.get("page", 1)))
    limit = max(1, min(50, int(query_params.get("limit", 15))))
    skip = (page - 1) * limit
    active_only = str(query_params.get("activeOnly", "true")).lower() == "true"

    now = utcnow()
    filter_query: dict[str, Any] = {}
    if active_only:
        filter_query = {
            "revokedAt": None,
            "$or": [{"bannedUntil": None}, {"bannedUntil": {"$gt": now}}],
        }

    col = CoinBan.get_pymongo_collection()
    docs, total = await asyncio.gather(
        col.find(filter_query)
        .sort([("createdAt", -1)])
        .skip(skip)
        .limit(limit)
        .to_list(length=limit),
        col.count_documents(filter_query),
    )

    auth_oids = list({d["authId"] for d in docs if d.get("authId")})
    user_map: dict[str, dict[str, Any]] = {}
    if auth_oids:
        users = (
            await User.get_pymongo_collection()
            .find({"authId": {"$in": auth_oids}}, {"authId": 1, "name": 1, "email": 1})
            .to_list(length=len(auth_oids))
        )
        user_map = {str(u["authId"]): u for u in users}

    items = []
    for d in docs:
        item = serialize(d)
        u = user_map.get(str(d["authId"]), {})
        item["userName"] = u.get("name", "Player")
        item["userEmail"] = u.get("email", "")
        items.append(item)

    total_page = (total + limit - 1) // limit if total > 0 else 1
    return {
        "data": items,
        "meta": {"page": page, "limit": limit, "total": total, "totalPage": total_page},
    }


async def get_or_create_wallet_config() -> dict[str, Any]:
    """Returns the singleton WalletConfig document, seeding from env on first read."""
    now = utcnow()
    doc = await WalletConfig.get_pymongo_collection().find_one_and_update(
        {"key": "default"},
        {
            "$setOnInsert": {
                "key": "default",
                "bkashNumber": config.coin.bkash_number,
                "updatedBy": None,
                "isDeleted": False,
                "deletedAt": None,
                "createdAt": now,
                "updatedAt": now,
            }
        },
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    return doc or {"bkashNumber": config.coin.bkash_number}


def _wallet_config_response(doc: dict[str, Any]) -> dict[str, Any]:
    return serialize(
        {
            "coinName": config.coin.coin_name,
            "coinsPerBdt": config.coin.coins_per_bdt,
            "bkashNumber": str(doc.get("bkashNumber") or config.coin.bkash_number),
            "minTopupBdt": config.coin.min_topup_bdt,
            "maxTopupBdt": config.coin.max_topup_bdt,
            "pendingExpiryHours": config.coin.pending_expiry_hours,
            "updatedAt": doc.get("updatedAt"),
        }
    )


async def admin_get_config() -> dict[str, Any]:
    doc = await get_or_create_wallet_config()
    return _wallet_config_response(doc)


_STEP_UP_MAX_FAILS = 5
_STEP_UP_LOCKOUT_SECONDS = 900


def _notify_bkash_config_event(
    emails: list[str | None],
    *,
    event: str,
    actor_email: str,
    prev_number: str,
    new_number: str,
    ip_address: str,
    user_agent: str,
    timestamp_str: str,
) -> None:
    seen: set[str] = set()
    for raw in emails:
        if not raw:
            continue
        cleaned = raw.strip().lower()
        if not cleaned or cleaned in seen:
            continue
        seen.add(cleaned)
        fire_and_forget(
            EmailHelpers.send_bkash_config_alert_email(
                cleaned,
                {
                    "event": event,
                    "actorEmail": actor_email,
                    "actorRole": EnumUserRole.SUPER_ADMIN,
                    "previousNumber": prev_number,
                    "newNumber": new_number,
                    "ip": ip_address,
                    "userAgent": user_agent or "Unknown",
                    "timestamp": timestamp_str,
                },
            )
        )


async def _verify_super_admin_step_up(
    admin: AuthUserPayload,
    admin_oid: ObjectId,
    current_password: str,
    attempted_number: str,
    ip_address: str,
    user_agent: str,
) -> dict[str, Any]:
    """Enforces live DB SUPER_ADMIN role, active state, session freshness, and bcrypt step-up."""
    if admin.get("role") != EnumUserRole.SUPER_ADMIN:
        raise ApiError(
            status.FORBIDDEN,
            "Only Super Admin can change the receiving bKash number",
        )

    auth_doc = await Auth.get_pymongo_collection().find_one({"_id": admin_oid})
    if not auth_doc or auth_doc.get("isDeleted"):
        raise ApiError(status.FORBIDDEN, "Super Admin account not found or deleted")
    if (
        auth_doc.get("isBlocked")
        or not auth_doc.get("isActive", False)
        or auth_doc.get("status") not in (None, "ACTIVE")
    ):
        raise ApiError(status.FORBIDDEN, "Super Admin account is not active")
    if auth_doc.get("role") != EnumUserRole.SUPER_ADMIN:
        raise ApiError(
            status.FORBIDDEN,
            "Only Super Admin can change the receiving bKash number",
        )

    pwd_changed_at = auth_doc.get("passwordChangedAt")
    token_iat = admin.get("iat")
    if pwd_changed_at is not None and token_iat is not None:
        aware_changed = (
            pwd_changed_at
            if pwd_changed_at.tzinfo is not None
            else pwd_changed_at.replace(tzinfo=UTC)
        )
        if int(token_iat) < int(aware_changed.timestamp()):
            raise ApiError(
                status.UNAUTHORIZED,
                "Password was changed recently. Please sign in again.",
            )

    redis_client = get_redis_client()
    fail_key = f"wallet:bkash_cfg:fail:{admin_oid}"
    if redis_client is not None:
        try:
            fail_count = await redis_client.get(fail_key)
            if fail_count is not None and int(fail_count) >= _STEP_UP_MAX_FAILS:
                raise ApiError(
                    status.TOO_MANY_REQUESTS,
                    "Too many failed Super Admin password attempts. Please try again in 15 minutes.",
                )
        except ApiError:
            raise
        except Exception:
            pass

    stored_hash = str(auth_doc.get("password") or "")
    is_valid = bool(current_password and stored_hash) and await Auth.is_password_matched(
        current_password, stored_hash
    )
    if not is_valid:
        if redis_client is not None:
            try:
                cnt = await redis_client.incr(fail_key)
                if cnt == 1:
                    await redis_client.expire(fail_key, _STEP_UP_LOCKOUT_SECONDS)
            except Exception:
                pass

        actor_email = str(auth_doc.get("email") or admin.get("email") or "")
        await _write_coin_audit(
            admin,
            EnumAuditAction.COIN_CONFIG_UPDATE_FAILED,
            admin_oid,
            None,
            actor_email,
            "DENIED",
            "DENIED",
            target_role=EnumUserRole.SUPER_ADMIN,
            note="Failed Super Admin password verification for bKash number update",
            ip=ip_address,
            user_agent=user_agent,
            metadata={"attemptedBkashNumber": attempted_number},
        )
        _notify_bkash_config_event(
            [actor_email, config.super_admin.email],
            event="FAILED",
            actor_email=actor_email,
            prev_number="UNCHANGED",
            new_number=attempted_number,
            ip_address=ip_address,
            user_agent=user_agent,
            timestamp_str=utcnow().strftime("%Y-%m-%d %H:%M:%S UTC"),
        )
        raise ApiError(
            status.FORBIDDEN,
            "Incorrect Super Admin password. Action denied.",
        )

    if redis_client is not None:
        try:
            await redis_client.delete(fail_key)
        except Exception:
            pass

    return auth_doc


async def admin_update_config(
    admin: AuthUserPayload,
    payload: dict[str, Any],
    *,
    ip_address: str = "unknown",
    user_agent: str = "",
) -> dict[str, Any]:
    admin_oid = _oid(admin["authId"], "admin authId")
    new_number = str(payload["bkashNumber"]).strip()
    current_password = str(payload.get("currentPassword") or "")

    auth_doc = await _verify_super_admin_step_up(
        admin,
        admin_oid,
        current_password,
        new_number,
        ip_address,
        user_agent,
    )

    async with distributed_lock("wallet_config_update", timeout_seconds=5):
        current = await get_or_create_wallet_config()
        prev_number = str(current.get("bkashNumber") or config.coin.bkash_number)
        now = utcnow()

        updated = await WalletConfig.get_pymongo_collection().find_one_and_update(
            {"key": "default"},
            {
                "$set": {
                    "bkashNumber": new_number,
                    "updatedBy": admin_oid,
                    "updatedAt": now,
                }
            },
            return_document=ReturnDocument.AFTER,
        )

        if prev_number != new_number:
            actor_email = str(auth_doc.get("email") or admin.get("email") or "")
            await _write_coin_audit(
                admin,
                EnumAuditAction.COIN_CONFIG_UPDATE,
                admin_oid,
                None,
                actor_email,
                prev_number,
                new_number,
                target_role=EnumUserRole.SUPER_ADMIN,
                note="Updated receiving bKash top-up number",
                ip=ip_address,
                user_agent=user_agent,
                metadata={
                    "bkashNumber": new_number,
                    "previousBkashNumber": prev_number,
                },
            )
            _notify_bkash_config_event(
                [actor_email, config.super_admin.email],
                event="UPDATED",
                actor_email=actor_email,
                prev_number=prev_number,
                new_number=new_number,
                ip_address=ip_address,
                user_agent=user_agent,
                timestamp_str=now.strftime("%Y-%m-%d %H:%M:%S UTC"),
            )

    return _wallet_config_response(
        updated or {"bkashNumber": new_number, "updatedAt": now}
    )
