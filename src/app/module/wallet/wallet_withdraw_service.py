"""Manual bKash Withdrawal Submission, Cancel & Admin Payout Queue (COIN only)."""

import asyncio
import re
from typing import Any

from bson import ObjectId
from pymongo import ReturnDocument
from pymongo.asynchronous.client_session import AsyncClientSession
from pymongo.errors import DuplicateKeyError

from src.app.module.wallet.wallet_config_service import (
    get_or_create_wallet_config,
    is_withdraw_currently_open,
)
from src.app.module.wallet.wallet_ledger_service import (
    apply_wallet_ledger_mutation,
    get_active_coin_ban_for_auth,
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
from src.app.module.wallet.wallet_model import CoinBan, Wallet, WithdrawRequest
from src.app.module.wallet.wallet_validation import normalize_trx_id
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

MAX_PENDING_WITHDRAWS_PER_USER = 1


def calculate_withdraw_breakdown(amount_coins: int) -> tuple[int, int, int]:
    """Returns `(gross_bdt, fee_bdt, net_payout_bdt)` for COIN (1 COIN = 1 BDT)."""
    bdt_per_coin = max(1, config.coin.bdt_per_coin)
    gross_bdt = int(amount_coins) * bdt_per_coin
    fee_pct = max(0, config.coin.withdraw_fee_percent)
    fee_bdt = 0 if fee_pct <= 0 else max(1, (gross_bdt * fee_pct + 99) // 100)
    net_payout_bdt = gross_bdt - fee_bdt
    return gross_bdt, fee_bdt, net_payout_bdt


async def submit_withdraw(
    user_data: AuthUserPayload, payload: dict[str, Any], ip_address: str
) -> dict[str, Any]:
    """Submits a bKash withdraw request, atomically holding COIN (Sparks cannot be withdrawn)."""
    auth_oid = _oid(user_data["authId"])
    profile = await _resolve_profile(auth_oid, user_data.get("role"))
    user_oid = ObjectId(str(profile["_id"]))
    device_id = str(payload["deviceId"])
    idem_key = str(payload["idempotencyKey"])
    receiver_number = str(payload["receiverNumber"])
    amount_coins = int(payload["amountCoins"])

    active_ban = await get_active_coin_ban_for_auth(auth_oid, device_id)
    if active_ban:
        until = active_ban.get("bannedUntil")
        msg = (
            f"Wallet access suspended until {until.isoformat()}"
            if until
            else "Wallet access permanently suspended"
        )
        raise ApiError(status.FORBIDDEN, f"{msg}. Reason: {active_ban.get('reason', '')}")

    cfg_doc = await get_or_create_wallet_config()
    is_open, launch_at = is_withdraw_currently_open(cfg_doc)
    if not is_open:
        mode = str(cfg_doc.get("withdrawMode") or "auto")
        if mode == "paused":
            raise ApiError(
                status.FORBIDDEN,
                "Withdrawals are currently paused by admin. Please check back later.",
            )
        raise ApiError(
            status.FORBIDDEN,
            f"Withdrawals open on {launch_at.strftime('%Y-%m-%d %H:%M UTC')}.",
        )

    req_col = WithdrawRequest.get_pymongo_collection()
    existing_idem = await req_col.find_one(
        {"authId": auth_oid, "idempotencyKey": idem_key}
    )
    if existing_idem:
        return serialize(existing_idem)

    async with distributed_lock(f"withdraw_submit:{auth_oid}", timeout_seconds=5):
        pending_count = await req_col.count_documents(
            {"authId": auth_oid, "status": "PENDING"}
        )
        if pending_count >= MAX_PENDING_WITHDRAWS_PER_USER:
            raise ApiError(
                status.TOO_MANY_REQUESTS,
                "You already have a pending withdrawal request. Cancel it or wait for admin review.",
            )

        gross_bdt, fee_bdt, net_payout_bdt = calculate_withdraw_breakdown(amount_coins)
        if net_payout_bdt <= 0:
            raise ApiError(status.BAD_REQUEST, "Net payout amount must be positive")

        req_oid = ObjectId()
        bdt_per_coin = max(1, config.coin.bdt_per_coin)

        async def _tx(session: AsyncClientSession | None) -> dict[str, Any]:
            now = utcnow()
            ledger_doc, _ = await apply_wallet_ledger_mutation(
                auth_oid=auth_oid,
                user_oid=user_oid,
                ledger_type="WITHDRAW_REQUEST",
                currency="COIN",
                amount=-amount_coins,
                reference_id=str(req_oid),
                idempotency_key=f"withdraw_req:{idem_key}",
                note=f"Withdraw {amount_coins} {config.coin.coin_name} ({net_payout_bdt} BDT net) to bKash {receiver_number}",
                device_id=device_id,
                check_ban=True,
                require_unfrozen=True,
                session=session,
            )

            doc = {
                "_id": req_oid,
                "userId": user_oid,
                "authId": auth_oid,
                "userName": profile.get("name") or "Player",
                "userEmail": profile.get("email") or str(user_data.get("email") or ""),
                "method": "bkash",
                "currency": "COIN",
                "receiverNumber": receiver_number,
                "requestedCoins": amount_coins,
                "bdtPerCoin": bdt_per_coin,
                "grossBdt": gross_bdt,
                "feePercent": config.coin.withdraw_fee_percent,
                "feeBdt": fee_bdt,
                "netPayoutBdt": net_payout_bdt,
                "status": "PENDING",
                "payoutTrxId": None,
                "deviceId": device_id,
                "ipAddress": ip_address,
                "idempotencyKey": idem_key,
                "adminNote": None,
                "reviewedBy": None,
                "reviewedAt": None,
                "cancelledAt": None,
                "holdLedgerId": str(ledger_doc["_id"]),
                "refundLedgerId": None,
                "isDeleted": False,
                "deletedAt": None,
                "createdAt": now,
                "updatedAt": now,
            }
            try:
                await req_col.insert_one(doc, session=session)
            except DuplicateKeyError:
                existing_again = await req_col.find_one(
                    {"authId": auth_oid, "idempotencyKey": idem_key},
                    session=session,
                )
                if existing_again:
                    return serialize(existing_again)
                raise
            return serialize(doc)

        result = await _run_in_transaction(_tx)

    fire_and_forget(
        post_notification(
            title="New bKash Withdraw Request",
            message=(
                f"{result.get('userName', 'Player')} requested {net_payout_bdt} BDT net "
                f"({amount_coins} {config.coin.coin_name}) to {receiver_number}."
            ),
            to_id=None,
            notification_type=EnumNotificationType.PAYMENT,
            data={
                "type": "coin_withdraw",
                "requestId": str(result.get("_id", req_oid)),
                "receiverNumber": receiver_number,
            },
        )
    )
    return result


async def cancel_withdraw(user_data: AuthUserPayload, request_id: str) -> dict[str, Any]:
    """Allows the owner to cancel a PENDING withdraw and get an instant COIN refund."""
    auth_oid = _oid(user_data["authId"])
    req_oid = _oid(request_id, "withdraw request ID")

    async def _tx(session: AsyncClientSession | None) -> dict[str, Any]:
        now = utcnow()
        req_col = WithdrawRequest.get_pymongo_collection()
        updated = await req_col.find_one_and_update(
            {"_id": req_oid, "authId": auth_oid, "status": "PENDING"},
            {
                "$set": {
                    "status": "CANCELLED",
                    "cancelledAt": now,
                    "updatedAt": now,
                }
            },
            return_document=ReturnDocument.AFTER,
            session=session,
        )
        if not updated:
            raise ApiError(
                status.CONFLICT, "Only your PENDING withdraw request can be cancelled"
            )

        bdt_per_coin = max(1, config.coin.bdt_per_coin)
        refund_coins = (
            int(updated["requestedCoins"])
            if updated.get("bdtPerCoin") is not None
            else max(1, int(updated["requestedCoins"]) // bdt_per_coin)
        )
        ledger_doc, _ = await apply_wallet_ledger_mutation(
            auth_oid=auth_oid,
            user_oid=updated["userId"],
            ledger_type="WITHDRAW_REFUND",
            currency="COIN",
            amount=refund_coins,
            reference_id=str(req_oid),
            idempotency_key=f"withdraw_cancel:{req_oid}",
            note="Withdrawal cancelled by user",
            check_ban=False,
            require_unfrozen=False,
            session=session,
        )
        final_doc = await req_col.find_one_and_update(
            {"_id": req_oid},
            {"$set": {"refundLedgerId": str(ledger_doc["_id"]), "updatedAt": now}},
            return_document=ReturnDocument.AFTER,
            session=session,
        )
        return serialize(final_doc or updated)

    return await _run_in_transaction(_tx)


async def admin_list_withdraws(query_params: dict[str, Any]) -> dict[str, Any]:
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
            {"payoutTrxId": regex},
            {"receiverNumber": regex},
            {"deviceId": regex},
            {"ipAddress": regex},
            {"userName": regex},
            {"userEmail": regex},
        ]
        if ObjectId.is_valid(search):
            oid = ObjectId(search)
            or_clauses.extend([{"userId": oid}, {"authId": oid}, {"_id": oid}])
        filter_query["$or"] = or_clauses

    col = WithdrawRequest.get_pymongo_collection()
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
    wallet_map: dict[str, dict[str, Any]] = {}
    if auth_oids:
        ban_rows, wallet_rows = await asyncio.gather(
            CoinBan.get_pymongo_collection()
            .find(
                {
                    "authId": {"$in": auth_oids},
                    "revokedAt": None,
                    "$or": [{"bannedUntil": None}, {"bannedUntil": {"$gt": now}}],
                },
                {"authId": 1},
            )
            .to_list(length=len(auth_oids)),
            Wallet.get_pymongo_collection()
            .find(
                {"authId": {"$in": auth_oids}},
                {
                    "authId": 1,
                    "coinBalance": 1,
                    "sparksBalance": 1,
                    "balance": 1,
                    "withdrawableBalance": 1,
                    "bonusBalance": 1,
                    "isFrozen": 1,
                },
            )
            .to_list(length=len(auth_oids)),
        )
        banned_auth_ids = {str(b["authId"]) for b in ban_rows}
        wallet_map = {str(w["authId"]): w for w in wallet_rows}

    items = []
    for d in docs:
        item = serialize(d)
        aid = str(d["authId"])
        w_doc = wallet_map.get(aid)
        c_bal, s_bal = resolve_wallet_balances(w_doc)
        item["isCoinBanned"] = aid in banned_auth_ids
        item["walletFrozen"] = bool((w_doc or {}).get("isFrozen", False))
        item["coinBalance"] = c_bal
        item["sparksBalance"] = s_bal
        items.append(item)

    is_open, launch_at = is_withdraw_currently_open(cfg_doc)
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
            "withdrawMode": str(cfg_doc.get("withdrawMode") or "auto"),
            "isWithdrawOpen": is_open,
            "withdrawLaunchAt": launch_at,
        },
    }


async def admin_approve_withdraw(
    admin: AuthUserPayload, request_id: str, payload: dict[str, Any]
) -> dict[str, Any]:
    """Marks a PENDING withdraw APPROVED after recording unique payout bKash TrxID."""
    req_oid = _oid(request_id, "withdraw request ID")
    admin_oid = _oid(admin["authId"], "admin authId")
    payout_trx_id = normalize_trx_id(payload["payoutTrxId"])
    admin_note = payload.get("adminNote")

    req_col = WithdrawRequest.get_pymongo_collection()
    preview = await req_col.find_one({"_id": req_oid})
    if not preview:
        raise ApiError(status.NOT_FOUND, "Withdraw request not found")

    if str(preview["authId"]) == str(admin_oid):
        raise ApiError(
            status.FORBIDDEN, "You cannot approve your own withdraw request"
        )

    dup_trx = await req_col.find_one(
        {"payoutTrxId": payout_trx_id, "_id": {"$ne": req_oid}},
        {"_id": 1},
    )
    if dup_trx:
        raise ApiError(
            status.CONFLICT,
            f"Payout TrxID {payout_trx_id} is already used by another withdrawal",
        )

    active_ban = await get_active_coin_ban_for_auth(
        preview["authId"], preview.get("deviceId")
    )
    if active_ban:
        raise ApiError(
            status.FORBIDDEN,
            f"Cannot approve: user or device is banned ({active_ban.get('reason', '')})",
        )

    wallet = await Wallet.get_pymongo_collection().find_one(
        {"authId": preview["authId"]}, {"isFrozen": 1}
    )
    if wallet and wallet.get("isFrozen"):
        raise ApiError(status.FORBIDDEN, "Cannot approve: user wallet is frozen")

    now = utcnow()
    try:
        updated = await req_col.find_one_and_update(
            {"_id": req_oid, "status": "PENDING"},
            {
                "$set": {
                    "status": "APPROVED",
                    "payoutTrxId": payout_trx_id,
                    "adminNote": admin_note,
                    "reviewedBy": admin_oid,
                    "reviewedAt": now,
                    "updatedAt": now,
                }
            },
            return_document=ReturnDocument.AFTER,
        )
    except DuplicateKeyError as exc:
        raise ApiError(
            status.CONFLICT,
            f"Payout TrxID {payout_trx_id} is already used by another withdrawal",
        ) from exc

    if not updated:
        raise ApiError(
            status.CONFLICT, "Only PENDING withdraw requests can be approved"
        )

    await _write_coin_audit(
        admin,
        EnumAuditAction.COIN_WITHDRAW_APPROVED,
        updated["authId"],
        updated["userId"],
        updated.get("userEmail", ""),
        "PENDING",
        "APPROVED",
        note=admin_note,
        metadata={
            "requestId": str(req_oid),
            "payoutTrxId": payout_trx_id,
            "requestedCoins": updated["requestedCoins"],
            "netPayoutBdt": updated["netPayoutBdt"],
            "receiverNumber": updated["receiverNumber"],
        },
    )

    fire_and_forget(
        post_notification(
            title="Withdrawal Completed",
            message=(
                f"Your {updated['netPayoutBdt']} BDT bKash payout to "
                f"{updated['receiverNumber']} is complete (TrxID: {payout_trx_id})."
            ),
            to_id=str(updated["userId"]),
            sender_id=str(admin.get("userId") or ""),
            notification_type=EnumNotificationType.PAYMENT,
            data={
                "type": "wallet",
                "action": "withdraw_approved",
                "requestId": str(req_oid),
                "payoutTrxId": payout_trx_id,
            },
        )
    )
    return serialize(updated)


async def admin_reject_withdraw(
    admin: AuthUserPayload, request_id: str, payload: dict[str, Any]
) -> dict[str, Any]:
    """Rejects a PENDING withdraw and atomically refunds held COIN."""
    req_oid = _oid(request_id, "withdraw request ID")
    admin_oid = _oid(admin["authId"], "admin authId")
    note = str(payload["adminNote"])

    async def _tx(session: AsyncClientSession | None) -> dict[str, Any]:
        now = utcnow()
        req_col = WithdrawRequest.get_pymongo_collection()
        updated = await req_col.find_one_and_update(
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
            session=session,
        )
        if not updated:
            raise ApiError(
                status.CONFLICT, "Only PENDING withdraw requests can be rejected"
            )

        bdt_per_coin = max(1, config.coin.bdt_per_coin)
        refund_coins = (
            int(updated["requestedCoins"])
            if updated.get("bdtPerCoin") is not None
            else max(1, int(updated["requestedCoins"]) // bdt_per_coin)
        )
        ledger_doc, _ = await apply_wallet_ledger_mutation(
            auth_oid=updated["authId"],
            user_oid=updated["userId"],
            ledger_type="WITHDRAW_REFUND",
            currency="COIN",
            amount=refund_coins,
            reference_id=str(req_oid),
            idempotency_key=f"withdraw_reject:{req_oid}",
            note=f"Withdraw rejected refund: {note}",
            performed_by=admin_oid,
            check_ban=False,
            require_unfrozen=False,
            session=session,
        )
        refund_ledger_id = str(ledger_doc["_id"])
        final_doc = await req_col.find_one_and_update(
            {"_id": req_oid},
            {"$set": {"refundLedgerId": refund_ledger_id, "updatedAt": now}},
            return_document=ReturnDocument.AFTER,
            session=session,
        )

        await _write_coin_audit(
            admin,
            EnumAuditAction.COIN_WITHDRAW_REJECTED,
            updated["authId"],
            updated["userId"],
            updated.get("userEmail", ""),
            "PENDING",
            "REJECTED",
            note=note,
            metadata={
                "requestId": str(req_oid),
                "currency": "COIN",
                "refundedCoins": refund_coins,
                "receiverNumber": updated["receiverNumber"],
            },
            session=session,
        )
        return serialize(final_doc or updated)

    result = await _run_in_transaction(_tx)

    fire_and_forget(
        post_notification(
            title="Withdrawal Request Rejected",
            message=(
                f"Your withdrawal of {result['requestedCoins']} {config.coin.coin_name} was rejected "
                f"and refunded to your {config.coin.coin_name} balance. Reason: {note}"
            ),
            to_id=str(result["userId"]),
            sender_id=str(admin.get("userId") or ""),
            notification_type=EnumNotificationType.PAYMENT,
            data={
                "type": "wallet",
                "action": "withdraw_rejected",
                "requestId": str(req_oid),
            },
        )
    )
    return result
