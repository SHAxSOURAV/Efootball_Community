"""Manual bKash Top-Up Submission, Approval, Reversal & Queue Service (COIN only)."""

import asyncio
import re
from datetime import timedelta
from typing import Any

from beanie import PydanticObjectId
from bson import ObjectId
from pymongo import ReturnDocument
from pymongo.asynchronous.client_session import AsyncClientSession
from pymongo.errors import DuplicateKeyError

from src.app.module.user.user_model import User
from src.app.module.wallet.wallet_config_service import get_or_create_wallet_config
from src.app.module.wallet.wallet_ledger_service import (
    apply_wallet_ledger_mutation,
    get_active_coin_ban_for_auth,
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
from src.app.module.wallet.wallet_model import CoinBan, TopUpRequest, Wallet
from src.config import config
from src.error.api_error import ApiError
from src.types.auth_types import AuthUserPayload
from src.util.base_document import utcnow
from src.util.cache_helpers import distributed_lock
from src.util.enum import EnumAuditAction, EnumNotificationType
from src.util.fire_and_forget import fire_and_forget
from src.util.http_status import status
from src.util.post_notification import post_notification
from src.util.serialize import serialize

MAX_PENDING_TOPUPS_PER_USER = 3


async def expire_stale_topups(auth_oid: ObjectId | None = None) -> int:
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


async def submit_topup(
    user_data: AuthUserPayload, payload: dict[str, Any], ip_address: str
) -> dict[str, Any]:
    """Submits a manual bKash top-up request crediting COIN (1 BDT = 1 COIN)."""
    auth_oid = _oid(user_data["authId"])
    profile = await _resolve_profile(auth_oid, user_data.get("role"))
    user_oid = ObjectId(str(profile["_id"]))
    device_id = str(payload["deviceId"])
    idem_key = str(payload["idempotencyKey"])
    trx_id = str(payload["trxId"])
    amount_bdt = int(payload["amountBdt"])
    bdt_per_coin = max(1, config.coin.bdt_per_coin)

    if amount_bdt % bdt_per_coin != 0:
        raise ApiError(
            status.BAD_REQUEST,
            f"amountBdt must be a multiple of {bdt_per_coin} BDT ({bdt_per_coin} BDT = 1 {config.coin.coin_name})",
        )

    active_ban = await get_active_coin_ban_for_auth(auth_oid, device_id)
    if active_ban:
        until = active_ban.get("bannedUntil")
        msg = (
            f"Top-up access suspended until {until.isoformat()}"
            if until
            else "Top-up access permanently suspended"
        )
        raise ApiError(status.FORBIDDEN, f"{msg}. Reason: {active_ban.get('reason', '')}")

    req_col = TopUpRequest.get_pymongo_collection()
    existing_idem = await req_col.find_one(
        {"authId": auth_oid, "idempotencyKey": idem_key}
    )
    if existing_idem:
        return serialize(existing_idem)

    async with distributed_lock(f"topup_submit:{auth_oid}", timeout_seconds=5):
        await expire_stale_topups(auth_oid)

        pending_count = await req_col.count_documents(
            {"authId": auth_oid, "status": "PENDING"}
        )
        if pending_count >= MAX_PENDING_TOPUPS_PER_USER:
            raise ApiError(
                status.TOO_MANY_REQUESTS,
                f"You already have {MAX_PENDING_TOPUPS_PER_USER} pending top-up requests. Please wait for admin review.",
            )

        dup_trx = await req_col.find_one(
            {"trxId": trx_id},
            {"_id": 1, "authId": 1, "status": 1, "userName": 1},
        )
        if dup_trx:
            is_other_user = str(dup_trx.get("authId") or "") != str(auth_oid)
            if is_other_user:
                attempted_by = profile.get("name") or "Player"
                existing_owner = dup_trx.get("userName") or "another user"
                existing_status = dup_trx.get("status") or "UNKNOWN"
                fire_and_forget(
                    post_notification(
                        title="Duplicate bKash TrxID Attempt",
                        message=(
                            f"{attempted_by} tried to reuse TrxID {trx_id} "
                            f"(already submitted by {existing_owner} · {existing_status})."
                        ),
                        to_id=None,
                        notification_type=EnumNotificationType.PAYMENT,
                        data={
                            "type": "coin_topup_duplicate_trx",
                            "trxId": trx_id,
                            "existingRequestId": str(dup_trx["_id"]),
                            "existingStatus": existing_status,
                        },
                    )
                )
                raise ApiError(
                    status.CONFLICT,
                    "This bKash TrxID has already been used by another account",
                )
            existing_status = str(dup_trx.get("status") or "PENDING")
            raise ApiError(
                status.CONFLICT,
                f"This bKash TrxID has already been submitted ({existing_status})",
            )

        now = utcnow()
        requested_coins = amount_bdt // bdt_per_coin
        expires_at = now + timedelta(hours=config.coin.pending_expiry_hours)

        doc = TopUpRequest(
            userId=PydanticObjectId(user_oid),
            authId=PydanticObjectId(auth_oid),
            userName=profile.get("name") or "Player",
            userEmail=profile.get("email") or str(user_data.get("email") or ""),
            senderNumber=payload["senderNumber"],
            trxId=trx_id,
            currency="COIN",
            amountBdt=amount_bdt,
            bdtPerCoin=bdt_per_coin,
            requestedCoins=requested_coins,
            status="PENDING",
            deviceId=device_id,
            ipAddress=ip_address,
            idempotencyKey=idem_key,
            expiresAt=expires_at,
            createdAt=now,
            updatedAt=now,
        )
        try:
            await doc.insert()
        except DuplicateKeyError as exc:
            existing_again = await req_col.find_one(
                {"authId": auth_oid, "idempotencyKey": idem_key}
            )
            if existing_again:
                return serialize(existing_again)
            raise ApiError(
                status.CONFLICT,
                "This bKash TrxID has already been submitted",
            ) from exc

    fire_and_forget(
        post_notification(
            title="New bKash Top-Up Request",
            message=f"{doc.userName} submitted {amount_bdt} BDT ({requested_coins} {config.coin.coin_name}) · TrxID: {trx_id}",
            to_id=None,
            notification_type=EnumNotificationType.PAYMENT,
            data={"type": "coin_topup", "requestId": str(doc.id), "trxId": trx_id},
        )
    )
    return serialize(doc.model_dump(by_alias=True))


async def admin_list_topups(query_params: dict[str, Any]) -> dict[str, Any]:
    await expire_stale_topups()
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
            "sparksName": config.coin.sparks_name,
            "bdtPerCoin": config.coin.bdt_per_coin,
            "sparksPerCoin": config.coin.sparks_per_coin,
            "bkashNumber": str(cfg_doc.get("bkashNumber") or config.coin.bkash_number),
        },
    }


def _resolve_expected_topup_coins(preview: dict[str, Any]) -> int:
    """Protects against 10x inflation on legacy pre-v2 PENDING requests."""
    if preview.get("bdtPerCoin") is not None:
        return int(preview["requestedCoins"])
    bdt_per_coin = max(1, config.coin.bdt_per_coin)
    return int(preview["amountBdt"]) // bdt_per_coin


async def admin_approve_topup(
    admin: AuthUserPayload, request_id: str, payload: dict[str, Any]
) -> dict[str, Any]:
    req_oid = _oid(request_id, "top-up request ID")
    admin_oid = _oid(admin["authId"], "admin authId")

    req_col = TopUpRequest.get_pymongo_collection()
    preview = await req_col.find_one({"_id": req_oid})
    if not preview:
        raise ApiError(status.NOT_FOUND, "Top-up request not found")

    if str(preview["authId"]) == str(admin_oid):
        raise ApiError(
            status.FORBIDDEN, "You cannot approve your own top-up request"
        )

    bdt_per_coin = max(1, config.coin.bdt_per_coin)
    is_legacy = preview.get("bdtPerCoin") is None
    if is_legacy and int(preview["amountBdt"]) % bdt_per_coin != 0 and payload.get("approvedCoins") is None:
        raise ApiError(
            status.BAD_REQUEST,
            f"Legacy top-up amount ({preview['amountBdt']} BDT) is not divisible by {bdt_per_coin}. Provide explicit approvedCoins and adminNote.",
        )

    requested_coins = _resolve_expected_topup_coins(preview)
    final_coins = (
        int(payload["approvedCoins"])
        if payload.get("approvedCoins") is not None
        else requested_coins
    )
    if final_coins <= 0:
        raise ApiError(status.BAD_REQUEST, "approvedCoins must be positive")
    if final_coins > config.coin.max_approved_coins:
        raise ApiError(
            status.BAD_REQUEST,
            f"approvedCoins cannot exceed {config.coin.max_approved_coins}",
        )

    admin_note = payload.get("adminNote")
    if final_coins != requested_coins and (not admin_note or len(admin_note.strip()) < 3):
        raise ApiError(
            status.BAD_REQUEST,
            "An adminNote (min 3 chars) is required when modifying the COIN amount",
        )

    async def _tx(session: AsyncClientSession | None) -> dict[str, Any]:
        now = utcnow()
        updated_req = await req_col.find_one_and_update(
            {"_id": req_oid, "status": "PENDING"},
            {
                "$set": {
                    "status": "APPROVED",
                    "currency": "COIN",
                    "bdtPerCoin": bdt_per_coin,
                    "approvedCoins": final_coins,
                    "adminNote": admin_note,
                    "reviewedBy": admin_oid,
                    "reviewedAt": now,
                    "updatedAt": now,
                }
            },
            return_document=ReturnDocument.AFTER,
            session=session,
        )
        if not updated_req:
            raise ApiError(
                status.CONFLICT,
                "Top-up request is no longer PENDING (already processed or expired)",
            )

        active_ban = await get_active_coin_ban_for_auth(
            updated_req["authId"],
            updated_req.get("deviceId"),
            session=session,
        )
        if active_ban:
            raise ApiError(
                status.FORBIDDEN,
                f"Cannot approve: user or device is banned ({active_ban.get('reason', '')})",
            )

        existing_wallet = await Wallet.get_pymongo_collection().find_one(
            {"authId": updated_req["authId"]}, {"isFrozen": 1}, session=session
        )
        if existing_wallet and existing_wallet.get("isFrozen"):
            raise ApiError(
                status.FORBIDDEN,
                "Cannot approve: user wallet is frozen pending review",
            )

        await apply_wallet_ledger_mutation(
            auth_oid=updated_req["authId"],
            user_oid=updated_req["userId"],
            ledger_type="TOPUP",
            currency="COIN",
            amount=final_coins,
            reference_id=str(req_oid),
            idempotency_key=f"topup_approve:{req_oid}",
            note=admin_note or f"bKash TrxID {updated_req['trxId']}",
            performed_by=admin_oid,
            check_ban=False,
            require_unfrozen=True,
            session=session,
        )

        await _write_coin_audit(
            admin,
            EnumAuditAction.COIN_TOPUP_APPROVED,
            updated_req["authId"],
            updated_req["userId"],
            updated_req.get("userEmail", ""),
            "PENDING",
            "APPROVED",
            note=admin_note,
            metadata={
                "requestId": str(req_oid),
                "trxId": updated_req["trxId"],
                "currency": "COIN",
                "requestedCoins": requested_coins,
                "approvedCoins": final_coins,
            },
            session=session,
        )

        return serialize(updated_req)

    result = await _run_in_transaction(_tx)

    fire_and_forget(
        post_notification(
            title=f"{config.coin.coin_name} Credited",
            message=f"+{final_coins} {config.coin.coin_name} added to your wallet (TrxID: {preview['trxId']}).",
            to_id=str(preview["userId"]),
            sender_id=str(admin.get("userId") or ""),
            notification_type=EnumNotificationType.PAYMENT,
            data={"type": "wallet", "action": "topup_approved", "requestId": str(req_oid)},
        )
    )
    return result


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


async def admin_reverse_topup(
    admin: AuthUserPayload, request_id: str, payload: dict[str, Any]
) -> dict[str, Any]:
    """Reverses an APPROVED top-up strictly on COIN (allows negative COIN debt & freezes wallet, never touches Sparks)."""
    req_oid = _oid(request_id, "top-up request ID")
    admin_oid = _oid(admin["authId"], "admin authId")
    note = str(payload["adminNote"])
    freeze_on_shortfall = bool(payload.get("freezeWalletOnShortfall", True))

    notify_info: dict[str, Any] | None = None

    async def _tx(session: AsyncClientSession | None) -> dict[str, Any]:
        nonlocal notify_info
        now = utcnow()
        req_col = TopUpRequest.get_pymongo_collection()
        updated_req = await req_col.find_one_and_update(
            {"_id": req_oid, "status": "APPROVED"},
            {
                "$set": {
                    "status": "REJECTED",
                    "adminNote": f"REVERSED: {note}",
                    "reviewedBy": admin_oid,
                    "reviewedAt": now,
                    "updatedAt": now,
                }
            },
            return_document=ReturnDocument.AFTER,
            session=session,
        )
        if not updated_req:
            raise ApiError(status.CONFLICT, "Only APPROVED requests can be reversed")

        coins_to_reverse = int(
            updated_req.get("approvedCoins") or _resolve_expected_topup_coins(updated_req)
        )
        ledger_doc, _ = await apply_wallet_ledger_mutation(
            auth_oid=updated_req["authId"],
            user_oid=updated_req["userId"],
            ledger_type="REVERSAL",
            currency="COIN",
            amount=-coins_to_reverse,
            reference_id=str(req_oid),
            idempotency_key=f"topup_reverse:{req_oid}",
            note=note,
            performed_by=admin_oid,
            check_ban=False,
            require_unfrozen=False,
            allow_negative=True,
            freeze_on_shortfall=freeze_on_shortfall,
            session=session,
        )

        bal_after = int(ledger_doc["balanceAfter"])
        shortfall = abs(bal_after) if bal_after < 0 else 0
        wallet_frozen = bool(shortfall > 0 and freeze_on_shortfall)
        await _write_coin_audit(
            admin,
            EnumAuditAction.COIN_TOPUP_REVERSED,
            updated_req["authId"],
            updated_req["userId"],
            updated_req.get("userEmail", ""),
            "APPROVED",
            "REJECTED",
            note=note,
            metadata={
                "requestId": str(req_oid),
                "currency": "COIN",
                "reversedCoins": coins_to_reverse,
                "coinBalanceAfter": bal_after,
                "shortfall": shortfall,
                "walletFrozen": wallet_frozen,
            },
            session=session,
        )

        notify_info = {
            "userId": str(updated_req["userId"]),
            "reversedCoins": coins_to_reverse,
            "walletFrozen": wallet_frozen,
            "shortfall": shortfall,
        }
        return serialize(updated_req)

    result = await _run_in_transaction(_tx)
    if notify_info:
        frozen = bool(notify_info["walletFrozen"])
        reversed_coins = int(notify_info["reversedCoins"])
        title = (
            "Wallet Frozen — Top-Up Reversed"
            if frozen
            else "Top-Up Reversed"
        )
        msg = (
            f"A top-up of {reversed_coins} COIN was reversed ({note}). "
            f"Your wallet is temporarily frozen due to a {notify_info['shortfall']} COIN shortfall."
            if frozen
            else f"Your approved top-up of {reversed_coins} COIN was reversed. Reason: {note}"
        )
        fire_and_forget(
            post_notification(
                title=title,
                message=msg,
                to_id=notify_info["userId"],
                sender_id=str(admin.get("userId") or ""),
                notification_type=(
                    EnumNotificationType.SECURITY
                    if frozen
                    else EnumNotificationType.PAYMENT
                ),
                data={
                    "type": "wallet",
                    "action": "topup_reversed",
                    "requestId": str(req_oid),
                    "walletFrozen": str(frozen).lower(),
                },
            )
        )
    return result
