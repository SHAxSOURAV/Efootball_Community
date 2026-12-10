"""Shared ACID Wallet & CoinLedger Mutation Helpers for Giveaway, Referral & Daily Bonus."""

from collections.abc import Awaitable, Callable
from typing import Any

from bson import ObjectId
from pymongo import ReturnDocument
from pymongo.asynchronous.client_session import AsyncClientSession
from pymongo.errors import DuplicateKeyError

from src.app.module.admin.admin_model import Admin
from src.app.module.admin.audit_log_model import AuditLog
from src.app.module.user.user_model import User
from src.app.module.wallet.wallet_model import CoinBan, CoinLedger, LedgerType, Wallet
from src.config import config
from src.connection.connect_db import get_mongo_client
from src.error.api_error import ApiError
from src.types.auth_types import AuthUserPayload
from src.util.base_document import utcnow
from src.util.enum import EnumUserRole
from src.util.http_status import status


def wallet_oid(value: Any, label: str = "ID") -> ObjectId:
    try:
        return ObjectId(str(value))
    except Exception as exc:
        raise ApiError(status.BAD_REQUEST, f"Invalid {label} format") from exc


async def resolve_wallet_profile(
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


async def write_coin_audit(
    admin: AuthUserPayload,
    action: str,
    target_auth_oid: ObjectId,
    target_user_oid: ObjectId | None,
    target_email: str,
    old_status: str,
    new_status: str,
    *,
    target_role: str = EnumUserRole.USER,
    reason: str | None = None,
    note: str | None = None,
    ip: str | None = None,
    user_agent: str | None = None,
    metadata: dict[str, Any] | None = None,
    session: AsyncClientSession | None = None,
) -> None:
    now = utcnow()
    await AuditLog.get_pymongo_collection().insert_one(
        {
            "action": action,
            "performedBy": wallet_oid(admin["authId"], "admin authId"),
            "performedByRole": admin.get("role", EnumUserRole.ADMIN),
            "targetAuthId": target_auth_oid,
            "targetUserId": target_user_oid,
            "targetEmail": target_email,
            "targetRole": target_role,
            "reason": reason,
            "internalNote": note,
            "oldStatus": old_status,
            "newStatus": new_status,
            "ip": ip,
            "userAgent": user_agent,
            "metadata": metadata or {},
            "isDeleted": False,
            "deletedAt": None,
            "createdAt": now,
            "updatedAt": now,
        },
        session=session,
    )


async def run_in_transaction[T](
    fn: Callable[[AsyncClientSession | None], Awaitable[T]],
) -> T:
    """Executes `fn` inside a MongoDB multi-document ACID transaction when available."""
    client = get_mongo_client()
    if client is None:
        return await fn(None)

    async with client.start_session() as session:
        async def _tx_cb(s: AsyncClientSession) -> T:
            return await fn(s)

        return await session.with_transaction(_tx_cb)


async def get_active_coin_ban_for_auth(
    auth_oid: ObjectId,
    device_id: str | None = None,
    *,
    session: AsyncClientSession | None = None,
) -> dict[str, Any] | None:
    """Checks whether the user or device currently has an unrevoked active CoinBan."""
    now = utcnow()
    target_filters: list[dict[str, Any]] = [{"authId": auth_oid}]
    if device_id:
        target_filters.append({"deviceId": device_id})

    return await CoinBan.get_pymongo_collection().find_one(
        {
            "revokedAt": None,
            "$and": [
                {"$or": target_filters},
                {"$or": [{"bannedUntil": None}, {"bannedUntil": {"$gt": now}}]},
            ],
        },
        session=session,
    )


async def apply_wallet_ledger_mutation(
    *,
    auth_oid: ObjectId,
    user_oid: ObjectId,
    ledger_type: LedgerType,
    amount: int,
    reference_id: str,
    idempotency_key: str,
    note: str | None = None,
    performed_by: ObjectId | None = None,
    device_id: str | None = None,
    check_ban: bool = True,
    require_unfrozen: bool = True,
    allow_negative: bool = False,
    freeze_on_shortfall: bool = False,
    session: AsyncClientSession | None = None,
) -> tuple[dict[str, Any], bool]:
    """Atomically mutates Wallet.balance and appends an immutable CoinLedger entry.

    Returns `(ledger_doc, created)` where `created=False` indicates idempotent replay.
    Must be executed inside a `run_in_transaction` session when combined with other writes.
    """
    if amount == 0:
        raise ApiError(status.BAD_REQUEST, "Ledger mutation amount cannot be zero")

    ledger_col = CoinLedger.get_pymongo_collection()
    existing = await ledger_col.find_one(
        {
            "authId": auth_oid,
            "type": ledger_type,
            "idempotencyKey": idempotency_key,
        },
        session=session,
    )
    if existing:
        return existing, False

    if check_ban:
        active_ban = await get_active_coin_ban_for_auth(
            auth_oid, device_id, session=session
        )
        if active_ban:
            raise ApiError(
                status.FORBIDDEN,
                f"Wallet access suspended: {active_ban.get('reason', 'Policy violation')}",
            )

    now = utcnow()
    wallet_col = Wallet.get_pymongo_collection()

    if amount > 0:
        # Ensure wallet exists first, then enforce freeze check if required
        wallet = await wallet_col.find_one_and_update(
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
        if not wallet:
            raise ApiError(status.INTERNAL_SERVER_ERROR, "Unable to initialize wallet")
        if require_unfrozen and wallet.get("isFrozen"):
            raise ApiError(status.FORBIDDEN, "Wallet is frozen")

        updated_wallet = await wallet_col.find_one_and_update(
            {"_id": wallet["_id"]},
            {"$inc": {"balance": amount}, "$set": {"updatedAt": now}},
            return_document=ReturnDocument.AFTER,
            session=session,
        )
        if not updated_wallet:
            raise ApiError(status.CONFLICT, "Concurrent wallet update conflict")
    else:
        debit = abs(amount)
        if allow_negative:
            wallet = await wallet_col.find_one_and_update(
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
            if not wallet:
                raise ApiError(status.INTERNAL_SERVER_ERROR, "Unable to initialize wallet")
            new_bal_preview = int(wallet.get("balance") or 0) - debit
            set_fields: dict[str, Any] = {"updatedAt": now}
            if freeze_on_shortfall and new_bal_preview < 0:
                set_fields["isFrozen"] = True
            updated_wallet = await wallet_col.find_one_and_update(
                {"_id": wallet["_id"]},
                {"$inc": {"balance": -debit}, "$set": set_fields},
                return_document=ReturnDocument.AFTER,
                session=session,
            )
        else:
            query: dict[str, Any] = {
                "authId": auth_oid,
                "balance": {"$gte": debit},
            }
            if require_unfrozen:
                query["isFrozen"] = {"$ne": True}
            updated_wallet = await wallet_col.find_one_and_update(
                query,
                {"$inc": {"balance": -debit}, "$set": {"updatedAt": now}},
                return_document=ReturnDocument.AFTER,
                session=session,
            )
        if not updated_wallet:
            raise ApiError(
                status.BAD_REQUEST,
                f"Insufficient {config.coin.coin_name} balance or wallet frozen",
            )

    ledger_doc: dict[str, Any] = {
        "userId": user_oid,
        "authId": auth_oid,
        "type": ledger_type,
        "amount": amount,
        "balanceAfter": int(updated_wallet["balance"]),
        "referenceId": reference_id,
        "idempotencyKey": idempotency_key,
        "note": note,
        "performedBy": performed_by,
        "isDeleted": False,
        "deletedAt": None,
        "createdAt": now,
        "updatedAt": now,
    }
    try:
        ins = await ledger_col.insert_one(ledger_doc, session=session)
        ledger_doc["_id"] = ins.inserted_id
    except DuplicateKeyError:
        replay = await ledger_col.find_one(
            {
                "authId": auth_oid,
                "type": ledger_type,
                "idempotencyKey": idempotency_key,
            },
            session=session,
        )
        if replay:
            return replay, False
        raise
    return ledger_doc, True
