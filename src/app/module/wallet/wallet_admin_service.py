"""Admin Balance Adjustments (COIN & Sparks) and Fraud Ban Service."""

import asyncio
from datetime import timedelta
from typing import Any

from beanie import PydanticObjectId
from bson import ObjectId
from pymongo import ReturnDocument
from pymongo.asynchronous.client_session import AsyncClientSession

from src.app.module.user.user_model import User
from src.app.module.wallet.wallet_ledger_service import (
    apply_wallet_ledger_mutation,
    resolve_wallet_balances,
)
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
    CurrencyType,
    TopUpRequest,
    Wallet,
)
from src.error.api_error import ApiError
from src.types.auth_types import AuthUserPayload
from src.util.base_document import utcnow
from src.util.enum import EnumAuditAction, EnumNotificationType
from src.util.fire_and_forget import fire_and_forget
from src.util.http_status import status
from src.util.post_notification import post_notification
from src.util.serialize import serialize


async def admin_adjust_balance(
    admin: AuthUserPayload, payload: dict[str, Any]
) -> dict[str, Any]:
    """Manual admin credit/debit adjustment on COIN or Sparks with immutable ledger & audit trail."""
    target_auth_oid = _oid(payload["targetAuthId"], "targetAuthId")
    admin_oid = _oid(admin["authId"], "admin authId")
    amount = int(payload["amount"])
    currency: CurrencyType = (
        "SPARKS" if str(payload.get("currency") or "COIN").upper() == "SPARKS" else "COIN"
    )
    note = str(payload["note"])
    idem_key = str(payload["idempotencyKey"])
    unfreeze_wallet = bool(payload.get("unfreezeWallet", False))

    profile = await _resolve_profile(target_auth_oid)
    target_user_oid = ObjectId(str(profile["_id"]))

    created_flag = False
    unfroze_flag = False

    async def _tx(session: AsyncClientSession | None) -> dict[str, Any]:
        nonlocal created_flag, unfroze_flag
        ledger_doc, created = await apply_wallet_ledger_mutation(
            auth_oid=target_auth_oid,
            user_oid=target_user_oid,
            ledger_type="ADMIN_ADJUSTMENT",
            currency=currency,
            amount=amount,
            reference_id=f"admin:{admin_oid}",
            idempotency_key=idem_key,
            note=note,
            performed_by=admin_oid,
            check_ban=False,
            require_unfrozen=False,
            allow_negative=False,
            session=session,
        )
        if not created:
            return serialize(ledger_doc)

        created_flag = True
        unfroze = False
        if unfreeze_wallet:
            w_doc = await Wallet.get_pymongo_collection().find_one(
                {"authId": target_auth_oid}, session=session
            )
            c_bal, s_bal = resolve_wallet_balances(w_doc)
            if c_bal < 0 or s_bal < 0:
                raise ApiError(
                    status.BAD_REQUEST,
                    "Cannot unfreeze wallet while COIN or Sparks balance is negative",
                )
            await Wallet.get_pymongo_collection().update_one(
                {"authId": target_auth_oid},
                {"$set": {"isFrozen": False, "freezeReason": None, "updatedAt": utcnow()}},
                session=session,
            )
            unfroze = True
            unfroze_flag = True

        await _write_coin_audit(
            admin,
            EnumAuditAction.COIN_ADJUSTMENT,
            target_auth_oid,
            target_user_oid,
            profile.get("email", ""),
            "ACTIVE",
            "ACTIVE",
            note=note,
            metadata={
                "currency": currency,
                "amount": amount,
                "balanceAfter": int(ledger_doc["balanceAfter"]),
                "unfrozeWallet": unfroze,
            },
            session=session,
        )
        return serialize(ledger_doc)

    result = await _run_in_transaction(_tx)
    if created_flag:
        unit_label = "COIN" if currency == "COIN" else "Sparks"
        verb = "credited to" if amount > 0 else "deducted from"
        unfreeze_suffix = " Your wallet has also been unfrozen." if unfroze_flag else ""
        fire_and_forget(
            post_notification(
                title="Wallet Balance Updated",
                message=(
                    f"{abs(amount)} {unit_label} was {verb} your wallet by Admin."
                    f"{unfreeze_suffix} Reason: {note}"
                ),
                to_id=str(target_user_oid),
                sender_id=str(admin.get("userId") or ""),
                notification_type=EnumNotificationType.PAYMENT,
                data={
                    "type": "wallet",
                    "action": "admin_adjustment",
                    "currency": currency,
                    "amount": str(amount),
                    "unfrozeWallet": str(unfroze_flag).lower(),
                },
            )
        )
    return result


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
            message=f"Your wallet access was suspended. Reason: {payload['reason']}",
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
    target_user_id = str(updated.get("userId") or "")
    if not target_user_id and updated.get("authId"):
        try:
            prof = await _resolve_profile(ObjectId(str(updated["authId"])))
            target_user_id = str(prof["_id"])
        except Exception:
            target_user_id = ""
    if target_user_id:
        fire_and_forget(
            post_notification(
                title="Wallet Access Restored",
                message="Your wallet restriction has been lifted. You can now use all wallet features.",
                to_id=target_user_id,
                sender_id=str(admin.get("userId") or ""),
                notification_type=EnumNotificationType.SECURITY,
                data={"type": "wallet", "action": "coin_unban", "banId": str(ban_oid)},
            )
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
