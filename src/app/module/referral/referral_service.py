"""Referral Program Service: Code Generation, Fraud Checks, Rewards & Clawbacks."""

import asyncio
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

from bson import ObjectId
from pymongo import ReturnDocument
from pymongo.asynchronous.client_session import AsyncClientSession
from pymongo.errors import DuplicateKeyError

from src.app.module.admin.audit_log_model import AuditLog
from src.app.module.auth.auth_model import Auth
from src.app.module.referral.email_guard_service import (
    invalidate_blocked_domains_cache,
    list_blocked_domains_summary,
)
from src.app.module.referral.referral_model import (
    DisposableEmailDomain,
    Referral,
    ReferralConfig,
)
from src.app.module.user.user_model import User
from src.app.module.wallet.wallet_ledger_service import (
    apply_wallet_ledger_mutation,
    run_in_transaction,
)
from src.error.api_error import ApiError
from src.types.auth_types import AuthUserPayload
from src.util.base_document import utcnow
from src.util.enum import EnumAuditAction, EnumNotificationType, EnumUserRole
from src.util.fire_and_forget import fire_and_forget
from src.util.http_status import status
from src.util.post_notification import post_notification
from src.util.serialize import serialize

_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _oid(value: Any, label: str = "ID") -> ObjectId:
    try:
        return ObjectId(str(value))
    except Exception as exc:
        raise ApiError(status.BAD_REQUEST, f"Invalid {label} format") from exc


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


async def get_or_create_referral_config() -> dict[str, Any]:
    now = utcnow()
    doc = await ReferralConfig.get_pymongo_collection().find_one_and_update(
        {"key": "default"},
        {
            "$setOnInsert": {
                "key": "default",
                "isEnabled": True,
                "campaignName": "Invite & Earn Sparks",
                "startAt": None,
                "endAt": None,
                "referrerRewardSparks": 5,
                "inviteeRewardSparks": 2,
                "requireFirstAction": "daily_claim",
                "maxRewardedPerUserDaily": 10,
                "maxRewardedPerUserTotal": 100,
                "maxSignupsPerDevice": 2,
                "maxSignupsPerIpHourly": 5,
                "clawbackOnBan": True,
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
    return doc or {}


async def ensure_user_referral_code(auth_oid: ObjectId) -> str:
    """Returns existing referral code or generates a unique 8-char code for the user."""
    auth_col = Auth.get_pymongo_collection()
    doc = await auth_col.find_one({"_id": auth_oid}, {"referralCode": 1})
    if doc and doc.get("referralCode"):
        return str(doc["referralCode"])

    for _ in range(10):
        candidate = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(8))
        try:
            updated = await auth_col.find_one_and_update(
                {"_id": auth_oid, "referralCode": None},
                {"$set": {"referralCode": candidate, "updatedAt": utcnow()}},
                return_document=ReturnDocument.AFTER,
            )
            if updated and updated.get("referralCode"):
                return str(updated["referralCode"])
            recheck = await auth_col.find_one({"_id": auth_oid}, {"referralCode": 1})
            if recheck and recheck.get("referralCode"):
                return str(recheck["referralCode"])
        except DuplicateKeyError:
            continue
    raise ApiError(status.INTERNAL_SERVER_ERROR, "Unable to generate referral code")


async def register_referral_on_signup(
    *,
    invitee_auth_oid: ObjectId,
    referral_code: str,
    canonical_email: str,
    device_id: str | None,
    ip_address: str,
    user_agent: str,
) -> dict[str, Any]:
    """Validates referral code, detects fraud signals, and creates a pending Referral."""
    cfg = await get_or_create_referral_config()
    now = utcnow()
    if not cfg.get("isEnabled", True):
        raise ApiError(status.BAD_REQUEST, "Referral program is currently paused")

    start_at = _aware(cfg.get("startAt"))
    end_at = _aware(cfg.get("endAt"))
    if start_at and now < start_at:
        raise ApiError(status.BAD_REQUEST, "Referral campaign has not started yet")
    if end_at and now > end_at:
        raise ApiError(status.BAD_REQUEST, "Referral campaign has ended")

    cleaned_code = referral_code.strip().upper()
    referrer = await Auth.get_pymongo_collection().find_one(
        {
            "referralCode": cleaned_code,
            "isDeleted": {"$ne": True},
            "isBlocked": {"$ne": True},
            "isActive": True,
        },
        {
            "_id": 1,
            "referredByAuthId": 1,
            "role": 1,
            "signupDeviceId": 1,
            "signupIp": 1,
        },
    )
    if not referrer:
        raise ApiError(status.BAD_REQUEST, "Invalid referral code")

    if referrer["_id"] == invitee_auth_oid:
        raise ApiError(status.BAD_REQUEST, "You cannot use your own referral code")

    if referrer.get("referredByAuthId") == invitee_auth_oid:
        raise ApiError(status.BAD_REQUEST, "Mutual referral loops are not allowed")

    ref_col = Referral.get_pymongo_collection()
    fraud_flags: list[str] = []

    # Check duplicate canonical email across referrals or existing other auths
    dup_auth = await Auth.get_pymongo_collection().find_one(
        {"canonicalEmail": canonical_email, "_id": {"$ne": invitee_auth_oid}},
        {"_id": 1},
    )
    if dup_auth:
        fraud_flags.append("DUPLICATE_CANONICAL_EMAIL")

    prior_ref = await ref_col.find_one(
        {"canonicalEmail": canonical_email, "inviteeAuthId": {"$ne": invitee_auth_oid}},
        {"_id": 1},
    )
    if prior_ref:
        fraud_flags.append("REFERRED_ON_DELETED_ACCOUNT")

    if not device_id:
        fraud_flags.append("MISSING_DEVICE_ID")
    else:
        referrer_dev = str(referrer.get("signupDeviceId") or "").strip()
        if referrer_dev and referrer_dev == device_id:
            fraud_flags.append("SAME_DEVICE_AS_REFERRER")
        dev_count = await ref_col.count_documents({"deviceId": device_id})
        if dev_count >= int(cfg.get("maxSignupsPerDevice") or 2):
            fraud_flags.append("DEVICE_CAP_EXCEEDED")

    if ip_address and ip_address != "unknown":
        referrer_ip = str(referrer.get("signupIp") or "").strip()
        if referrer_ip and referrer_ip != "unknown" and referrer_ip == ip_address:
            fraud_flags.append("SAME_IP_AS_REFERRER")
        hour_ago = now - timedelta(hours=1)
        ip_count = await ref_col.count_documents(
            {"ipAddress": ip_address, "createdAt": {"$gte": hour_ago}}
        )
        if ip_count >= int(cfg.get("maxSignupsPerIpHourly") or 5):
            fraud_flags.append("IP_RATE_EXCEEDED")

    doc: dict[str, Any] = {
        "referrerAuthId": referrer["_id"],
        "inviteeAuthId": invitee_auth_oid,
        "referralCodeUsed": cleaned_code,
        "status": "pending",
        "referrerRewardSnapshot": int(cfg.get("referrerRewardSparks") or 0),
        "inviteeRewardSnapshot": int(cfg.get("inviteeRewardSparks") or 0),
        "signupAt": now,
        "verifiedAt": None,
        "firstActionAt": None,
        "confirmedAt": None,
        "clawedBackAt": None,
        "clawbackReason": None,
        "canonicalEmail": canonical_email,
        "deviceId": device_id,
        "ipAddress": ip_address,
        "userAgent": user_agent[:300],
        "fraudFlags": fraud_flags,
        "isDeleted": False,
        "deletedAt": None,
        "createdAt": now,
        "updatedAt": now,
    }
    try:
        ins = await ref_col.insert_one(doc)
        doc["_id"] = ins.inserted_id
    except DuplicateKeyError:
        existing = await ref_col.find_one({"inviteeAuthId": invitee_auth_oid})
        return existing or doc

    await Auth.get_pymongo_collection().update_one(
        {"_id": invitee_auth_oid},
        {"$set": {"referredByAuthId": referrer["_id"], "updatedAt": now}},
    )
    high_risk = {
        "SAME_DEVICE_AS_REFERRER",
        "DUPLICATE_CANONICAL_EMAIL",
        "REFERRED_ON_DELETED_ACCOUNT",
    }
    if any(flag in high_risk for flag in fraud_flags):
        fire_and_forget(
            post_notification(
                title="Suspicious Referral Flagged",
                message=f"Signup via code {cleaned_code} triggered fraud flags: {', '.join(fraud_flags)}.",
                to_id=None,
                notification_type=EnumNotificationType.SECURITY,
                data={
                    "type": "referral_fraud",
                    "referralId": str(doc["_id"]),
                    "referralCode": cleaned_code,
                    "flags": ",".join(fraud_flags),
                },
            )
        )
    return doc


async def _reward_referral_pair(
    referral_doc: dict[str, Any],
    *,
    bypass_caps: bool = False,
    admin_oid: ObjectId | None = None,
) -> dict[str, Any] | None:
    ref_oid = referral_doc["_id"]
    referrer_auth_oid = referral_doc["referrerAuthId"]
    invitee_auth_oid = referral_doc["inviteeAuthId"]

    if not bypass_caps:
        cfg = await get_or_create_referral_config()
        if not cfg.get("isEnabled", True):
            return None

        day_ago = utcnow() - timedelta(hours=24)
        ref_col = Referral.get_pymongo_collection()
        daily_cnt, total_cnt = await asyncio.gather(
            ref_col.count_documents(
                {
                    "referrerAuthId": referrer_auth_oid,
                    "status": "confirmed",
                    "confirmedAt": {"$gte": day_ago},
                }
            ),
            ref_col.count_documents(
                {"referrerAuthId": referrer_auth_oid, "status": "confirmed"}
            ),
        )
        if daily_cnt >= int(cfg.get("maxRewardedPerUserDaily") or 10):
            await ref_col.update_one(
                {"_id": ref_oid},
                {"$addToSet": {"fraudFlags": "REFERRER_DAILY_CAP"}},
            )
            return None
        if total_cnt >= int(cfg.get("maxRewardedPerUserTotal") or 100):
            await ref_col.update_one(
                {"_id": ref_oid},
                {"$addToSet": {"fraudFlags": "REFERRER_TOTAL_CAP"}},
            )
            return None

    referrer_user, invitee_user = await asyncio.gather(
        User.get_pymongo_collection().find_one(
            {"authId": referrer_auth_oid}, {"_id": 1}
        ),
        User.get_pymongo_collection().find_one(
            {"authId": invitee_auth_oid}, {"_id": 1}
        ),
    )
    if not referrer_user or not invitee_user:
        return None

    ref_reward = int(referral_doc.get("referrerRewardSnapshot") or 0)
    inv_reward = int(referral_doc.get("inviteeRewardSnapshot") or 0)

    async def _tx(session: AsyncClientSession | None) -> dict[str, Any] | None:
        now = utcnow()
        claimed = await Referral.get_pymongo_collection().find_one_and_update(
            {"_id": ref_oid, "status": "pending"},
            {"$set": {"status": "confirmed", "confirmedAt": now, "updatedAt": now}},
            return_document=ReturnDocument.AFTER,
            session=session,
        )
        if not claimed:
            return None

        if ref_reward > 0:
            await apply_wallet_ledger_mutation(
                auth_oid=referrer_auth_oid,
                user_oid=referrer_user["_id"],
                ledger_type="REFERRAL_REWARD",
                currency="SPARKS",
                amount=ref_reward,
                reference_id=str(ref_oid),
                idempotency_key=f"referral_ref:{ref_oid}",
                note="Referral bonus (friend joined)",
                performed_by=admin_oid,
                check_ban=True,
                require_unfrozen=True,
                session=session,
            )
        if inv_reward > 0:
            await apply_wallet_ledger_mutation(
                auth_oid=invitee_auth_oid,
                user_oid=invitee_user["_id"],
                ledger_type="REFERRAL_REWARD",
                currency="SPARKS",
                amount=inv_reward,
                reference_id=str(ref_oid),
                idempotency_key=f"referral_inv:{ref_oid}",
                note="Welcome referral bonus",
                performed_by=admin_oid,
                check_ban=True,
                require_unfrozen=True,
                session=session,
            )
        return claimed

    confirmed = await run_in_transaction(_tx)
    if confirmed:
        if ref_reward > 0:
            fire_and_forget(
                post_notification(
                    title="Referral Bonus Earned",
                    message=f"You earned +{ref_reward} Sparks from a referral!",
                    to_id=str(referrer_user["_id"]),
                    notification_type=EnumNotificationType.REWARD,
                    data={"type": "referral_reward", "referralId": str(ref_oid)},
                )
            )
        if inv_reward > 0:
            fire_and_forget(
                post_notification(
                    title="Welcome Sparks Credited",
                    message=f"You received +{inv_reward} referral bonus Sparks!",
                    to_id=str(invitee_user["_id"]),
                    notification_type=EnumNotificationType.REWARD,
                    data={"type": "referral_reward", "referralId": str(ref_oid)},
                )
            )
    return confirmed


async def confirm_referral_if_eligible(
    invitee_auth_oid: ObjectId, trigger_event: str
) -> dict[str, Any] | None:
    """Evaluates pending referral eligibility on verification or first action."""
    ref_col = Referral.get_pymongo_collection()
    ref_doc = await ref_col.find_one(
        {"inviteeAuthId": invitee_auth_oid, "status": "pending"}
    )
    if not ref_doc:
        return None

    now = utcnow()
    set_fields: dict[str, Any] = {"updatedAt": now}
    if trigger_event == "verified" and not ref_doc.get("verifiedAt"):
        set_fields["verifiedAt"] = now
    if trigger_event in ("daily_claim", "giveaway_entry", "post_create") and not ref_doc.get(
        "firstActionAt"
    ):
        set_fields["firstActionAt"] = now

    ref_doc = await ref_col.find_one_and_update(
        {"_id": ref_doc["_id"], "status": "pending"},
        {"$set": set_fields},
        return_document=ReturnDocument.AFTER,
    )
    if not ref_doc:
        return None

    if ref_doc.get("fraudFlags"):
        return None

    cfg = await get_or_create_referral_config()
    req_action = cfg.get("requireFirstAction", "none")

    if req_action == "none":
        if not ref_doc.get("verifiedAt"):
            return None
    elif req_action != trigger_event:
        return None

    signup_at = _aware(ref_doc.get("signupAt"))
    start_at = _aware(cfg.get("startAt"))
    end_at = _aware(cfg.get("endAt"))
    if signup_at:
        if start_at and signup_at < start_at:
            return None
        if end_at and signup_at > end_at:
            return None

    return await _reward_referral_pair(ref_doc)


async def get_my_referral_summary(user_data: AuthUserPayload) -> dict[str, Any]:
    auth_oid = _oid(user_data["authId"], "authId")
    code, cfg, rows = await asyncio.gather(
        ensure_user_referral_code(auth_oid),
        get_or_create_referral_config(),
        Referral.get_pymongo_collection()
        .find({"referrerAuthId": auth_oid})
        .sort([("createdAt", -1)])
        .limit(30)
        .to_list(length=30),
    )

    invitee_oids = [r["inviteeAuthId"] for r in rows]
    user_map: dict[str, str] = {}
    if invitee_oids:
        users = (
            await User.get_pymongo_collection()
            .find({"authId": {"$in": invitee_oids}}, {"authId": 1, "name": 1})
            .to_list(length=len(invitee_oids))
        )
        user_map = {str(u["authId"]): u.get("name") or "Player" for u in users}

    confirmed_count = sum(1 for r in rows if r["status"] == "confirmed")
    pending_count = sum(1 for r in rows if r["status"] == "pending")
    earned_sparks = sum(
        int(r.get("referrerRewardSnapshot") or 0)
        for r in rows
        if r["status"] == "confirmed"
    )

    return {
        "referralCode": code,
        "campaign": serialize(
            {
                "isEnabled": cfg.get("isEnabled", True),
                "campaignName": cfg.get("campaignName", "Invite & Earn Sparks"),
                "referrerRewardSparks": cfg.get("referrerRewardSparks", 5),
                "inviteeRewardSparks": cfg.get("inviteeRewardSparks", 2),
                "requireFirstAction": cfg.get("requireFirstAction", "none"),
                "startAt": cfg.get("startAt"),
                "endAt": cfg.get("endAt"),
            }
        ),
        "stats": {
            "confirmedCount": confirmed_count,
            "pendingCount": pending_count,
            "totalEarnedSparks": earned_sparks,
        },
        "referrals": [
            serialize(
                {
                    "_id": r["_id"],
                    "inviteeName": user_map.get(str(r["inviteeAuthId"]), "Player"),
                    "status": r["status"],
                    "rewardSparks": r.get("referrerRewardSnapshot", 0),
                    "createdAt": r.get("createdAt"),
                    "confirmedAt": r.get("confirmedAt"),
                }
            )
            for r in rows
        ],
    }


async def admin_update_referral_config(
    admin: AuthUserPayload, payload: dict[str, Any]
) -> dict[str, Any]:
    await get_or_create_referral_config()
    admin_oid = _oid(admin["authId"], "admin authId")
    clear_dates = bool(payload.pop("clearDates", False))
    updates = {k: v for k, v in payload.items() if v is not None}
    if clear_dates:
        updates["startAt"] = None
        updates["endAt"] = None
    updates["updatedBy"] = admin_oid
    updates["updatedAt"] = utcnow()

    updated = await ReferralConfig.get_pymongo_collection().find_one_and_update(
        {"key": "default"},
        {"$set": updates},
        return_document=ReturnDocument.AFTER,
    )
    await AuditLog.get_pymongo_collection().insert_one(
        {
            "action": EnumAuditAction.REFERRAL_CONFIG_UPDATE,
            "performedBy": admin_oid,
            "performedByRole": admin.get("role", EnumUserRole.ADMIN),
            "oldStatus": "CONFIG",
            "newStatus": "CONFIG",
            "metadata": {"updatedFields": list(updates.keys())},
            "isDeleted": False,
            "deletedAt": None,
            "createdAt": utcnow(),
            "updatedAt": utcnow(),
        }
    )
    return serialize(updated)


async def admin_list_referrals(query_params: dict[str, Any]) -> dict[str, Any]:
    page = max(1, int(query_params.get("page", 1)))
    limit = max(1, min(50, int(query_params.get("limit", 20))))
    skip = (page - 1) * limit
    status_filter = str(query_params.get("status", "all")).strip().lower()
    flagged_only = str(query_params.get("flaggedOnly", "false")).lower() == "true"

    filter_query: dict[str, Any] = {}
    if status_filter and status_filter != "all":
        filter_query["status"] = status_filter
    if flagged_only:
        filter_query["fraudFlags.0"] = {"$exists": True}

    col = Referral.get_pymongo_collection()
    docs, total = await asyncio.gather(
        col.find(filter_query)
        .sort([("createdAt", -1)])
        .skip(skip)
        .limit(limit)
        .to_list(length=limit),
        col.count_documents(filter_query),
    )

    auth_oids = list(
        {d["referrerAuthId"] for d in docs} | {d["inviteeAuthId"] for d in docs}
    )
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
        ref_u = user_map.get(str(d["referrerAuthId"]), {})
        inv_u = user_map.get(str(d["inviteeAuthId"]), {})
        item["referrerName"] = ref_u.get("name") or "Player"
        item["referrerEmail"] = ref_u.get("email") or ""
        item["inviteeName"] = inv_u.get("name") or "Player"
        item["inviteeEmail"] = inv_u.get("email") or ""
        items.append(item)

    total_page = (total + limit - 1) // limit if total > 0 else 1
    return {
        "data": items,
        "meta": {"page": page, "limit": limit, "total": total, "totalPage": total_page},
    }


async def admin_approve_referral(
    admin: AuthUserPayload, referral_id: str
) -> dict[str, Any]:
    ref_oid = _oid(referral_id, "referral ID")
    admin_oid = _oid(admin["authId"], "admin authId")
    doc = await Referral.get_pymongo_collection().find_one({"_id": ref_oid})
    if not doc:
        raise ApiError(status.NOT_FOUND, "Referral not found")
    if doc["status"] != "pending":
        raise ApiError(status.CONFLICT, "Only pending referrals can be approved")

    confirmed = await _reward_referral_pair(doc, bypass_caps=True, admin_oid=admin_oid)
    if not confirmed:
        raise ApiError(status.CONFLICT, "Unable to confirm referral")

    await AuditLog.get_pymongo_collection().insert_one(
        {
            "action": EnumAuditAction.REFERRAL_CONFIRMED,
            "performedBy": admin_oid,
            "performedByRole": admin.get("role", EnumUserRole.ADMIN),
            "targetAuthId": doc["inviteeAuthId"],
            "oldStatus": "pending",
            "newStatus": "confirmed",
            "metadata": {"referralId": str(ref_oid)},
            "isDeleted": False,
            "deletedAt": None,
            "createdAt": utcnow(),
            "updatedAt": utcnow(),
        }
    )
    return serialize(confirmed)


async def admin_clawback_referral(
    admin: AuthUserPayload, referral_id: str, reason: str
) -> dict[str, Any]:
    ref_oid = _oid(referral_id, "referral ID")
    admin_oid = _oid(admin["authId"], "admin authId")
    doc = await Referral.get_pymongo_collection().find_one({"_id": ref_oid})
    if not doc:
        raise ApiError(status.NOT_FOUND, "Referral not found")
    if doc["status"] not in ("pending", "confirmed"):
        raise ApiError(
            status.CONFLICT,
            f"Referral in '{doc['status']}' state cannot be clawed back",
        )

    old_status = doc["status"]
    referrer_user, invitee_user = await asyncio.gather(
        User.get_pymongo_collection().find_one(
            {"authId": doc["referrerAuthId"]}, {"_id": 1}
        ),
        User.get_pymongo_collection().find_one(
            {"authId": doc["inviteeAuthId"]}, {"_id": 1}
        ),
    )

    async def _tx(session: AsyncClientSession | None) -> dict[str, Any]:
        now = utcnow()
        target_status = "rejected" if old_status == "pending" else "clawed_back"
        updated = await Referral.get_pymongo_collection().find_one_and_update(
            {"_id": ref_oid, "status": old_status},
            {
                "$set": {
                    "status": target_status,
                    "clawedBackAt": now,
                    "clawbackReason": reason,
                    "updatedAt": now,
                }
            },
            return_document=ReturnDocument.AFTER,
            session=session,
        )
        if not updated:
            raise ApiError(status.CONFLICT, "Referral state changed concurrently")

        if old_status == "confirmed":
            ref_amt = int(doc.get("referrerRewardSnapshot") or 0)
            inv_amt = int(doc.get("inviteeRewardSnapshot") or 0)
            if ref_amt > 0 and referrer_user:
                await apply_wallet_ledger_mutation(
                    auth_oid=doc["referrerAuthId"],
                    user_oid=referrer_user["_id"],
                    ledger_type="REFERRAL_CLAWBACK",
                    currency="SPARKS",
                    amount=-ref_amt,
                    reference_id=str(ref_oid),
                    idempotency_key=f"referral_claw_ref:{ref_oid}",
                    note=f"Referral clawback: {reason}",
                    performed_by=admin_oid,
                    check_ban=False,
                    require_unfrozen=False,
                    allow_negative=True,
                    freeze_on_shortfall=True,
                    session=session,
                )
            if inv_amt > 0 and invitee_user:
                await apply_wallet_ledger_mutation(
                    auth_oid=doc["inviteeAuthId"],
                    user_oid=invitee_user["_id"],
                    ledger_type="REFERRAL_CLAWBACK",
                    currency="SPARKS",
                    amount=-inv_amt,
                    reference_id=str(ref_oid),
                    idempotency_key=f"referral_claw_inv:{ref_oid}",
                    note=f"Referral clawback: {reason}",
                    performed_by=admin_oid,
                    check_ban=False,
                    require_unfrozen=False,
                    allow_negative=True,
                    freeze_on_shortfall=True,
                    session=session,
                )
        return updated

    updated = await run_in_transaction(_tx)
    await AuditLog.get_pymongo_collection().insert_one(
        {
            "action": EnumAuditAction.REFERRAL_CLAWBACK,
            "performedBy": admin_oid,
            "performedByRole": admin.get("role", EnumUserRole.ADMIN),
            "targetAuthId": doc["inviteeAuthId"],
            "reason": reason,
            "oldStatus": old_status,
            "newStatus": updated["status"],
            "metadata": {"referralId": str(ref_oid)},
            "isDeleted": False,
            "deletedAt": None,
            "createdAt": utcnow(),
            "updatedAt": utcnow(),
        }
    )
    return serialize(updated)


async def clawback_referrals_on_user_ban(
    target_auth_oid: ObjectId, admin: AuthUserPayload, reason: str
) -> int:
    cfg = await get_or_create_referral_config()
    if not cfg.get("clawbackOnBan", True):
        return 0
    rows = (
        await Referral.get_pymongo_collection()
        .find(
            {
                "$or": [
                    {"inviteeAuthId": target_auth_oid},
                    {"referrerAuthId": target_auth_oid},
                ],
                "status": {"$in": ["pending", "confirmed"]},
            },
            {"_id": 1},
        )
        .to_list(length=50)
    )
    count = 0
    for r in rows:
        try:
            await admin_clawback_referral(admin, str(r["_id"]), f"User banned: {reason}")
            count += 1
        except Exception:
            pass
    return count


async def admin_add_blocked_domain(
    admin: AuthUserPayload, domain: str
) -> dict[str, Any]:
    admin_oid = _oid(admin["authId"], "admin authId")
    now = utcnow()
    doc = await DisposableEmailDomain.get_pymongo_collection().find_one_and_update(
        {"domain": domain},
        {
            "$set": {
                "isBlocked": True,
                "source": "admin",
                "addedBy": admin_oid,
                "updatedAt": now,
            },
            "$setOnInsert": {
                "domain": domain,
                "isDeleted": False,
                "deletedAt": None,
                "createdAt": now,
            },
        },
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    await invalidate_blocked_domains_cache()
    await AuditLog.get_pymongo_collection().insert_one(
        {
            "action": EnumAuditAction.REFERRAL_DOMAIN_UPDATE,
            "performedBy": admin_oid,
            "performedByRole": admin.get("role", EnumUserRole.ADMIN),
            "oldStatus": "ALLOWED",
            "newStatus": "BLOCKED",
            "metadata": {"domain": domain},
            "isDeleted": False,
            "deletedAt": None,
            "createdAt": now,
            "updatedAt": now,
        }
    )
    return serialize(doc)


async def admin_remove_blocked_domain(
    admin: AuthUserPayload, domain: str
) -> dict[str, Any]:
    admin_oid = _oid(admin["authId"], "admin authId")
    cleaned = domain.strip().lower()
    res = await DisposableEmailDomain.get_pymongo_collection().delete_one(
        {"domain": cleaned}
    )
    await invalidate_blocked_domains_cache()
    await AuditLog.get_pymongo_collection().insert_one(
        {
            "action": EnumAuditAction.REFERRAL_DOMAIN_UPDATE,
            "performedBy": admin_oid,
            "performedByRole": admin.get("role", EnumUserRole.ADMIN),
            "oldStatus": "BLOCKED",
            "newStatus": "REMOVED",
            "metadata": {"domain": cleaned},
            "isDeleted": False,
            "deletedAt": None,
            "createdAt": utcnow(),
            "updatedAt": utcnow(),
        }
    )
    return {"domain": cleaned, "deleted": res.deleted_count > 0}


async def admin_list_blocked_domains() -> dict[str, Any]:
    return await list_blocked_domains_summary()
