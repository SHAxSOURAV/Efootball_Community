"""Virtual Coin & Wallet Service with ACID Transactions, Immutable Ledger, and Fraud Bans."""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import Any

from beanie import PydanticObjectId
from bson import ObjectId
from fastapi import Request
from pymongo import ReturnDocument
from pymongo.asynchronous.client_session import AsyncClientSession
from pymongo.errors import DuplicateKeyError

from src.app.module.admin.admin_model import Admin
from src.app.module.admin.audit_log_model import AuditLog
from src.app.module.user.user_model import User
from src.app.module.wallet.wallet_admin_service import (
    admin_adjust_balance,
    admin_create_ban,
    admin_get_config,
    admin_list_bans,
    admin_list_topups,
    admin_reassign_topup,
    admin_reject_topup,
    admin_reopen_topup,
    admin_revoke_ban,
    admin_update_config,
    get_or_create_wallet_config,
)
from src.app.module.wallet.wallet_model import (
    CoinBan,
    CoinLedger,
    TopUpRequest,
    Wallet,
)
from src.config import config
from src.connection.connect_db import get_mongo_client
from src.error.api_error import ApiError
from src.types.auth_types import AuthUserPayload
from src.util.base_document import utcnow
from src.util.cache_helpers import distributed_lock
from src.util.enum import EnumAuditAction, EnumNotificationType, EnumUserRole
from src.util.fire_and_forget import fire_and_forget
from src.util.http_status import status
from src.util.logger import error_logger, logger
from src.util.post_notification import post_notification
from src.util.serialize import serialize

MAX_PENDING_TOPUPS_PER_USER = 3


def _oid(value: Any, label: str = "ID") -> ObjectId:
    try:
        return ObjectId(str(value))
    except Exception as exc:
        raise ApiError(status.BAD_REQUEST, f"Invalid {label} format") from exc


def get_trusted_client_ip(request: Request) -> str:
    """Extracts client IP safely using TRUSTED_PROXY_COUNT to prevent X-Forwarded-For spoofing."""
    peer_ip = request.client.host if request.client else "unknown"
    proxy_count = config.coin.trusted_proxy_count
    forwarded = request.headers.get("x-forwarded-for")
    if proxy_count <= 0 or not forwarded:
        return peer_ip
    parts = [p.strip() for p in forwarded.split(",") if p.strip()]
    if not parts:
        return peer_ip
    idx = max(0, len(parts) - proxy_count)
    return parts[idx]


async def _run_in_transaction[T](
    fn: Callable[[AsyncClientSession | None], Awaitable[T]],
) -> T:
    client = get_mongo_client()
    if client is None:
        return await fn(None)

    async with client.start_session() as session:
        async def _tx_cb(s: AsyncClientSession) -> T:
            return await fn(s)

        return await session.with_transaction(_tx_cb)


async def _resolve_profile(
    auth_oid: ObjectId, role: str | None = None
) -> dict[str, Any]:
    proj = {"_id": 1, "authId": 1, "name": 1, "email": 1}
    if role in (EnumUserRole.ADMIN, EnumUserRole.SUPER_ADMIN):
        doc = await Admin.get_pymongo_collection().find_one({"authId": auth_oid}, proj)
        if doc:
            return doc
    doc = await User.get_pymongo_collection().find_one({"authId": auth_oid}, proj)
    if doc:
        return doc
    doc = await Admin.get_pymongo_collection().find_one({"authId": auth_oid}, proj)
    if doc:
        return doc
    raise ApiError(status.NOT_FOUND, "User profile not found")


async def get_active_coin_ban(
    auth_oid: ObjectId,
    device_id: str | None = None,
    *,
    session: AsyncClientSession | None = None,
) -> dict[str, Any] | None:
    """Lazily checks active user or device bans (bannedUntil > now or permanent)."""
    now = utcnow()
    target_filters: list[dict[str, Any]] = [{"authId": auth_oid}]
    if device_id:
        target_filters.append({"deviceId": device_id})

    return await CoinBan.get_pymongo_collection().find_one(
        {
            "revokedAt": None,
            "$and": [
                {"$or": target_filters},
                {
                    "$or": [
                        {"bannedUntil": None},
                        {"bannedUntil": {"$gt": now}},
                    ]
                },
            ],
        },
        session=session,
    )


async def _ensure_wallet(
    auth_oid: ObjectId,
    user_oid: ObjectId,
    *,
    session: AsyncClientSession | None = None,
) -> dict[str, Any]:
    now = utcnow()
    doc = await Wallet.get_pymongo_collection().find_one_and_update(
        {"authId": auth_oid},
        {
            "$setOnInsert": {
                "userId": user_oid,
                "authId": auth_oid,
                "balance": 0,
                "isFrozen": False,
                "isDeleted": False,
                "deletedAt": None,
                "createdAt": now,
                "updatedAt": now,
            }
        },
        upsert=True,
        return_document=ReturnDocument.AFTER,
        session=session,
    )
    if doc is None:
        raise ApiError(status.INTERNAL_SERVER_ERROR, "Could not initialize wallet")
    return doc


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


async def _write_coin_audit(
    admin: AuthUserPayload,
    action: str,
    target_auth_oid: ObjectId,
    target_user_oid: ObjectId | None,
    target_email: str,
    old_status: str,
    new_status: str,
    *,
    reason: str | None = None,
    note: str | None = None,
    metadata: dict[str, Any] | None = None,
    session: AsyncClientSession | None = None,
) -> None:
    now = utcnow()
    await AuditLog.get_pymongo_collection().insert_one(
        {
            "action": action,
            "performedBy": _oid(admin["authId"], "admin authId"),
            "performedByRole": admin.get("role", EnumUserRole.ADMIN),
            "targetAuthId": target_auth_oid,
            "targetUserId": target_user_oid,
            "targetEmail": target_email,
            "targetRole": EnumUserRole.USER,
            "reason": reason,
            "internalNote": note,
            "oldStatus": old_status,
            "newStatus": new_status,
            "metadata": metadata or {},
            "isDeleted": False,
            "deletedAt": None,
            "createdAt": now,
            "updatedAt": now,
        },
        session=session,
    )


def _coin_config_dict(bkash_number: str | None = None) -> dict[str, Any]:
    return {
        "coinName": config.coin.coin_name,
        "coinsPerBdt": config.coin.coins_per_bdt,
        "bkashNumber": bkash_number or config.coin.bkash_number,
        "minTopupBdt": config.coin.min_topup_bdt,
        "maxTopupBdt": config.coin.max_topup_bdt,
        "pendingExpiryHours": config.coin.pending_expiry_hours,
        "maxPendingRequests": MAX_PENDING_TOPUPS_PER_USER,
    }


async def get_my_wallet(user_data: AuthUserPayload) -> dict[str, Any]:
    """Returns current balance, active ban state, top-up timeline, and immutable ledger."""
    auth_oid = _oid(user_data["authId"])
    profile = await _resolve_profile(auth_oid, user_data.get("role"))
    user_oid = ObjectId(str(profile["_id"]))

    await expire_stale_topups(auth_oid)

    wallet, requests, ledgers, active_ban, cfg_doc = await asyncio.gather(
        _ensure_wallet(auth_oid, user_oid),
        TopUpRequest.get_pymongo_collection()
        .find({"authId": auth_oid})
        .sort([("createdAt", -1)])
        .limit(30)
        .to_list(length=30),
        CoinLedger.get_pymongo_collection()
        .find({"authId": auth_oid})
        .sort([("createdAt", -1)])
        .limit(50)
        .to_list(length=50),
        get_active_coin_ban(auth_oid),
        get_or_create_wallet_config(),
    )

    return serialize(
        {
            "wallet": {
                "_id": wallet["_id"],
                "balance": int(wallet.get("balance") or 0),
                "isFrozen": bool(wallet.get("isFrozen", False)),
                "updatedAt": wallet.get("updatedAt"),
            },
            "config": _coin_config_dict(
                str(cfg_doc.get("bkashNumber") or config.coin.bkash_number)
            ),
            "activeBan": (
                {
                    "_id": active_ban["_id"],
                    "reason": active_ban.get("reason"),
                    "bannedUntil": active_ban.get("bannedUntil"),
                    "deviceBanned": bool(active_ban.get("deviceId")),
                    "createdAt": active_ban.get("createdAt"),
                }
                if active_ban
                else None
            ),
            "topupRequests": requests,
            "ledger": ledgers,
        }
    )


async def submit_topup(
    user_data: AuthUserPayload, payload: dict[str, Any], ip_address: str
) -> dict[str, Any]:
    """Submits a manual bKash top-up request with ban checks, TrxID uniqueness & lock."""
    auth_oid = _oid(user_data["authId"])
    profile = await _resolve_profile(auth_oid, user_data.get("role"))
    user_oid = ObjectId(str(profile["_id"]))
    device_id = str(payload["deviceId"])
    idem_key = str(payload["idempotencyKey"])
    trx_id = str(payload["trxId"])

    active_ban = await get_active_coin_ban(auth_oid, device_id)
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
        rate = config.coin.coins_per_bdt
        amount_bdt = int(payload["amountBdt"])
        requested_coins = amount_bdt * rate
        expires_at = now + timedelta(hours=config.coin.pending_expiry_hours)

        doc = TopUpRequest(
            userId=PydanticObjectId(user_oid),
            authId=PydanticObjectId(auth_oid),
            userName=profile.get("name") or "Player",
            userEmail=profile.get("email") or str(user_data.get("email") or ""),
            senderNumber=payload["senderNumber"],
            trxId=trx_id,
            amountBdt=amount_bdt,
            coinsPerBdt=rate,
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


async def spend_coins(
    user_data: AuthUserPayload,
    amount: int,
    reference_id: str,
    idempotency_key: str,
    note: str | None = None,
) -> dict[str, Any]:
    """Atomic negative-balance-safe coin debit with immutable ledger entry."""
    if amount <= 0:
        raise ApiError(status.BAD_REQUEST, "Spend amount must be positive")
    auth_oid = _oid(user_data["authId"])
    profile = await _resolve_profile(auth_oid, user_data.get("role"))
    user_oid = ObjectId(str(profile["_id"]))

    active_ban = await get_active_coin_ban(auth_oid)
    if active_ban:
        raise ApiError(status.FORBIDDEN, "Wallet access suspended")

    async def _tx(session: AsyncClientSession | None) -> dict[str, Any]:
        ledger_col = CoinLedger.get_pymongo_collection()
        existing_ledger = await ledger_col.find_one(
            {
                "authId": auth_oid,
                "type": "SPEND",
                "idempotencyKey": idempotency_key,
            },
            session=session,
        )
        if existing_ledger:
            return serialize(existing_ledger)

        now = utcnow()
        wallet = await Wallet.get_pymongo_collection().find_one_and_update(
            {
                "authId": auth_oid,
                "isFrozen": {"$ne": True},
                "balance": {"$gte": amount},
            },
            {"$inc": {"balance": -amount}, "$set": {"updatedAt": now}},
            return_document=ReturnDocument.AFTER,
            session=session,
        )
        if not wallet:
            raise ApiError(
                status.BAD_REQUEST,
                f"Insufficient {config.coin.coin_name} balance or wallet frozen",
            )

        ledger_doc = {
            "userId": user_oid,
            "authId": auth_oid,
            "type": "SPEND",
            "amount": -amount,
            "balanceAfter": int(wallet["balance"]),
            "referenceId": reference_id,
            "idempotencyKey": idempotency_key,
            "note": note,
            "performedBy": None,
            "isDeleted": False,
            "deletedAt": None,
            "createdAt": now,
            "updatedAt": now,
        }
        ins = await ledger_col.insert_one(ledger_doc, session=session)
        ledger_doc["_id"] = ins.inserted_id
        return serialize(ledger_doc)

    return await _run_in_transaction(_tx)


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

    requested_coins = int(preview["requestedCoins"])
    final_coins = (
        int(payload["approvedCoins"])
        if payload.get("approvedCoins") is not None
        else requested_coins
    )
    if final_coins > config.coin.max_approved_coins:
        raise ApiError(
            status.BAD_REQUEST,
            f"approvedCoins cannot exceed {config.coin.max_approved_coins}",
        )

    admin_note = payload.get("adminNote")
    if final_coins != requested_coins and (not admin_note or len(admin_note.strip()) < 3):
        raise ApiError(
            status.BAD_REQUEST,
            "An adminNote (min 3 chars) is required when modifying the coin amount",
        )

    async def _tx(session: AsyncClientSession | None) -> dict[str, Any]:
        now = utcnow()
        # Lock order: 1. Claim PENDING request atomically -> 2. Check ban -> 3. Wallet -> 4. Ledger
        updated_req = await req_col.find_one_and_update(
            {"_id": req_oid, "status": "PENDING"},
            {
                "$set": {
                    "status": "APPROVED",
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

        active_ban = await get_active_coin_ban(
            updated_req["authId"],
            updated_req.get("deviceId"),
            session=session,
        )
        if active_ban:
            raise ApiError(
                status.FORBIDDEN,
                f"Cannot approve: user or device is banned ({active_ban.get('reason', '')})",
            )

        wallet = await Wallet.get_pymongo_collection().find_one_and_update(
            {"authId": updated_req["authId"]},
            {
                "$inc": {"balance": final_coins},
                "$set": {"updatedAt": now},
                "$setOnInsert": {
                    "userId": updated_req["userId"],
                    "authId": updated_req["authId"],
                    "isFrozen": False,
                    "isDeleted": False,
                    "deletedAt": None,
                    "createdAt": now,
                },
            },
            upsert=True,
            return_document=ReturnDocument.AFTER,
            session=session,
        )

        if wallet is None:
            raise ApiError(status.INTERNAL_SERVER_ERROR, "Could not update wallet")

        ledger_col = CoinLedger.get_pymongo_collection()
        await ledger_col.insert_one(
            {
                "userId": updated_req["userId"],
                "authId": updated_req["authId"],
                "type": "TOPUP",
                "amount": final_coins,
                "balanceAfter": int(wallet["balance"]),
                "referenceId": str(req_oid),
                "idempotencyKey": f"topup_approve:{req_oid}",
                "note": admin_note or f"bKash TrxID {updated_req['trxId']}",
                "performedBy": admin_oid,
                "isDeleted": False,
                "deletedAt": None,
                "createdAt": now,
                "updatedAt": now,
            },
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


async def admin_reverse_topup(
    admin: AuthUserPayload, request_id: str, payload: dict[str, Any]
) -> dict[str, Any]:
    """Reverses an APPROVED top-up via an immutable REVERSAL ledger entry."""
    req_oid = _oid(request_id, "top-up request ID")
    admin_oid = _oid(admin["authId"], "admin authId")
    note = str(payload["adminNote"])
    freeze_on_shortfall = bool(payload.get("freezeWalletOnShortfall", True))

    async def _tx(session: AsyncClientSession | None) -> dict[str, Any]:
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
            updated_req.get("approvedCoins") or updated_req["requestedCoins"]
        )
        wallet_col = Wallet.get_pymongo_collection()
        wallet = await _ensure_wallet(
            updated_req["authId"], updated_req["userId"], session=session
        )
        current_bal = int(wallet.get("balance") or 0)
        deduct = min(current_bal, coins_to_reverse)
        shortfall = coins_to_reverse - deduct

        wallet_update: dict[str, Any] = {
            "$inc": {"balance": -deduct},
            "$set": {"updatedAt": now},
        }
        if shortfall > 0 and freeze_on_shortfall:
            wallet_update["$set"]["isFrozen"] = True

        new_wallet = await wallet_col.find_one_and_update(
            {"_id": wallet["_id"], "balance": {"$gte": deduct}},
            wallet_update,
            return_document=ReturnDocument.AFTER,
            session=session,
        )
        if not new_wallet:
            raise ApiError(status.CONFLICT, "Concurrent wallet balance conflict")

        await CoinLedger.get_pymongo_collection().insert_one(
            {
                "userId": updated_req["userId"],
                "authId": updated_req["authId"],
                "type": "REVERSAL",
                "amount": -deduct,
                "balanceAfter": int(new_wallet["balance"]),
                "referenceId": str(req_oid),
                "idempotencyKey": f"topup_reverse:{req_oid}",
                "note": (
                    f"{note} (shortfall={shortfall}, frozen={bool(shortfall > 0 and freeze_on_shortfall)})"
                    if shortfall > 0
                    else note
                ),
                "performedBy": admin_oid,
                "isDeleted": False,
                "deletedAt": None,
                "createdAt": now,
                "updatedAt": now,
            },
            session=session,
        )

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
                "reversedCoins": deduct,
                "shortfall": shortfall,
                "walletFrozen": bool(shortfall > 0 and freeze_on_shortfall),
            },
            session=session,
        )

        return serialize(updated_req)

    return await _run_in_transaction(_tx)


async def reconcile_wallets_and_ledgers() -> dict[str, Any]:
    """Verifies SUM(CoinLedger.amount) == Wallet.balance across all wallets."""
    ledger_totals_cursor = await CoinLedger.get_pymongo_collection().aggregate(
        [{"$group": {"_id": "$authId", "ledgerSum": {"$sum": "$amount"}}}]
    )
    ledger_rows = await ledger_totals_cursor.to_list(length=10000)
    ledger_by_auth = {str(r["_id"]): int(r["ledgerSum"]) for r in ledger_rows}

    wallets = (
        await Wallet.get_pymongo_collection()
        .find({}, {"_id": 1, "authId": 1, "userId": 1, "balance": 1})
        .to_list(length=10000)
    )

    mismatches: list[dict[str, Any]] = []
    for w in wallets:
        aid = str(w["authId"])
        w_bal = int(w.get("balance") or 0)
        l_sum = ledger_by_auth.get(aid, 0)
        if w_bal != l_sum:
            mismatches.append(
                {
                    "walletId": str(w["_id"]),
                    "authId": aid,
                    "walletBalance": w_bal,
                    "ledgerSum": l_sum,
                    "delta": w_bal - l_sum,
                }
            )

    if mismatches:
        error_logger.error(
            f"COIN RECONCILIATION MISMATCH: {len(mismatches)} wallet(s) out of sync: {mismatches[:5]}"
        )
    else:
        logger.info(f"Coin reconciliation OK ({len(wallets)} wallets verified)")

    return {
        "checkedAt": utcnow(),
        "walletsChecked": len(wallets),
        "mismatchCount": len(mismatches),
        "mismatches": mismatches[:25],
    }


class WalletService:
    get_my_wallet = staticmethod(get_my_wallet)
    submit_topup = staticmethod(submit_topup)
    spend_coins = staticmethod(spend_coins)
    admin_list_topups = staticmethod(admin_list_topups)
    admin_approve_topup = staticmethod(admin_approve_topup)
    admin_reject_topup = staticmethod(admin_reject_topup)
    admin_reopen_topup = staticmethod(admin_reopen_topup)
    admin_reverse_topup = staticmethod(admin_reverse_topup)
    admin_reassign_topup = staticmethod(admin_reassign_topup)
    admin_adjust_balance = staticmethod(admin_adjust_balance)
    admin_create_ban = staticmethod(admin_create_ban)
    admin_revoke_ban = staticmethod(admin_revoke_ban)
    admin_list_bans = staticmethod(admin_list_bans)
    admin_get_config = staticmethod(admin_get_config)
    admin_update_config = staticmethod(admin_update_config)
    reconcile_wallets_and_ledgers = staticmethod(reconcile_wallets_and_ledgers)
