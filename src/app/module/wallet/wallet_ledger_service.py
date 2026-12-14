"""Shared ACID Wallet & Dual-Currency CoinLedger Mutation Helpers (COIN & Sparks)."""

from collections.abc import Awaitable, Callable
from typing import Any

from bson import ObjectId
from fastapi import Request
from pymongo import ReturnDocument
from pymongo.asynchronous.client_session import AsyncClientSession
from pymongo.errors import DuplicateKeyError

from src.app.module.admin.admin_model import Admin
from src.app.module.admin.audit_log_model import AuditLog
from src.app.module.user.user_model import User
from src.app.module.wallet.wallet_model import (
    CoinBan,
    CoinLedger,
    CurrencyType,
    LedgerType,
    Wallet,
)
from src.config import config
from src.connection.connect_db import get_mongo_client
from src.error.api_error import ApiError
from src.types.auth_types import AuthUserPayload
from src.util.base_document import utcnow
from src.util.enum import EnumUserRole
from src.util.http_status import status

COIN_ONLY_LEDGER_TYPES: frozenset[str] = frozenset(
    {
        "TOPUP",
        "WITHDRAW_REQUEST",
        "WITHDRAW_REFUND",
        "REVERSAL",
        "SPEND",
        "MARKETPLACE_ESCROW_HOLD",
        "MARKETPLACE_RELEASE",
        "MARKETPLACE_REFUND",
    }
)
SPARKS_ONLY_LEDGER_TYPES: frozenset[str] = frozenset(
    {
        "DAILY_BONUS",
        "REFERRAL_REWARD",
        "REFERRAL_CLAWBACK",
        "PROMO_POST_REWARD",
        "PROMO_LIKE_REWARD",
        "PROMO_COMMENT_REWARD",
        "PROMO_REWARD_CLAWBACK",
    }
)
DUAL_LEDGER_TYPES: frozenset[str] = frozenset(
    {
        "GIVEAWAY_ENTRY",
        "GIVEAWAY_REFUND",
        "ADMIN_ADJUSTMENT",
        "CURRENCY_MIGRATION",
        "MARKETPLACE_COMPENSATION",
    }
)


def wallet_oid(value: Any, label: str = "ID") -> ObjectId:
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


def resolve_wallet_balances(wallet_doc: dict[str, Any] | None) -> tuple[int, int]:
    """Returns `(coinBalance, sparksBalance)`, safely converting legacy un-migrated docs."""
    if not wallet_doc:
        return 0, 0
    raw_coin = wallet_doc.get("coinBalance")
    raw_sparks = wallet_doc.get("sparksBalance")
    if raw_coin is not None and raw_sparks is not None:
        return int(raw_coin), int(raw_sparks)

    # Legacy fallback before one-time migration script runs
    rate = max(1, config.coin.bdt_per_coin)
    if wallet_doc.get("withdrawableBalance") is not None or wallet_doc.get("bonusBalance") is not None:
        old_w = int(wallet_doc.get("withdrawableBalance") or 0)
        old_b = int(wallet_doc.get("bonusBalance") or 0)
        return old_w // rate, old_b + (old_w % rate)
    old_bal = int(wallet_doc.get("balance") or 0)
    return old_bal // rate, old_bal % rate


def validate_ledger_currency(ledger_type: LedgerType, currency: CurrencyType) -> None:
    """Enforces strict separation: Sparks cannot be topped up/withdrawn; COIN is required for paid flows."""
    if currency not in ("COIN", "SPARKS"):
        raise ApiError(status.BAD_REQUEST, f"Invalid currency: {currency}")
    if ledger_type in COIN_ONLY_LEDGER_TYPES and currency != "COIN":
        raise ApiError(
            status.BAD_REQUEST,
            f"Operation {ledger_type} is only permitted for {config.coin.coin_name}",
        )
    if ledger_type in SPARKS_ONLY_LEDGER_TYPES and currency != "SPARKS":
        raise ApiError(
            status.BAD_REQUEST,
            f"Operation {ledger_type} is only permitted for {config.coin.sparks_name}",
        )
    if ledger_type not in (COIN_ONLY_LEDGER_TYPES | SPARKS_ONLY_LEDGER_TYPES | DUAL_LEDGER_TYPES):
        raise ApiError(status.BAD_REQUEST, f"Unsupported ledger type: {ledger_type}")


def _currency_label(currency: CurrencyType) -> str:
    return config.coin.coin_name if currency == "COIN" else config.coin.sparks_name


async def ensure_wallet(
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
                "coinBalance": 0,
                "sparksBalance": 0,
                "isFrozen": False,
                "freezeReason": None,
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


async def apply_wallet_ledger_mutation(
    *,
    auth_oid: ObjectId,
    user_oid: ObjectId,
    ledger_type: LedgerType,
    currency: CurrencyType,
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
    """Atomically mutates Wallet.coinBalance OR Wallet.sparksBalance and appends an immutable CoinLedger entry.

    Returns `(ledger_doc, created)` where `created=False` indicates idempotent replay.
    """
    if amount == 0:
        raise ApiError(status.BAD_REQUEST, "Ledger mutation amount cannot be zero")
    validate_ledger_currency(ledger_type, currency)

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
    target_field = "coinBalance" if currency == "COIN" else "sparksBalance"
    label = _currency_label(currency)

    if amount > 0:
        wallet = await ensure_wallet(auth_oid, user_oid, session=session)
        if require_unfrozen and wallet.get("isFrozen"):
            raise ApiError(status.FORBIDDEN, "Wallet is frozen")

        cur_coin, cur_sparks = resolve_wallet_balances(wallet)
        has_dual = (
            wallet.get("coinBalance") is not None
            and wallet.get("sparksBalance") is not None
        )
        if has_dual:
            update_doc: dict[str, Any] = {
                "$inc": {target_field: amount},
                "$set": {"updatedAt": now},
            }
        else:
            new_coin = cur_coin + (amount if currency == "COIN" else 0)
            new_sparks = cur_sparks + (amount if currency == "SPARKS" else 0)
            update_doc = {
                "$set": {
                    "coinBalance": new_coin,
                    "sparksBalance": new_sparks,
                    "updatedAt": now,
                }
            }

        updated_wallet = await wallet_col.find_one_and_update(
            {"_id": wallet["_id"]},
            update_doc,
            return_document=ReturnDocument.AFTER,
            session=session,
        )
        if not updated_wallet:
            raise ApiError(status.CONFLICT, "Concurrent wallet update conflict")
    else:
        debit = abs(amount)
        if allow_negative:
            wallet = await ensure_wallet(auth_oid, user_oid, session=session)
            cur_coin, cur_sparks = resolve_wallet_balances(wallet)
            cur_target = cur_coin if currency == "COIN" else cur_sparks
            new_target = cur_target - debit
            set_fields: dict[str, Any] = {"updatedAt": now}
            if freeze_on_shortfall and new_target < 0:
                set_fields["isFrozen"] = True
                set_fields["freezeReason"] = f"Negative {label} shortfall ({new_target})"

            has_dual = (
                wallet.get("coinBalance") is not None
                and wallet.get("sparksBalance") is not None
            )
            if has_dual:
                neg_update: dict[str, Any] = {
                    "$inc": {target_field: -debit},
                    "$set": set_fields,
                }
            else:
                set_fields["coinBalance"] = (
                    cur_coin - debit if currency == "COIN" else cur_coin
                )
                set_fields["sparksBalance"] = (
                    cur_sparks - debit if currency == "SPARKS" else cur_sparks
                )
                neg_update = {"$set": set_fields}

            updated_wallet = await wallet_col.find_one_and_update(
                {"_id": wallet["_id"]},
                neg_update,
                return_document=ReturnDocument.AFTER,
                session=session,
            )
        else:
            existing_wallet = await wallet_col.find_one(
                {"authId": auth_oid}, session=session
            )
            if not existing_wallet:
                raise ApiError(
                    status.BAD_REQUEST,
                    f"Insufficient {label} balance or wallet frozen",
                )
            if require_unfrozen and existing_wallet.get("isFrozen"):
                raise ApiError(
                    status.BAD_REQUEST,
                    f"Insufficient {label} balance or wallet frozen",
                )

            cur_coin, cur_sparks = resolve_wallet_balances(existing_wallet)
            cur_target = cur_coin if currency == "COIN" else cur_sparks
            if cur_target < debit:
                raise ApiError(
                    status.BAD_REQUEST,
                    f"Insufficient {label} balance",
                )

            has_dual = (
                existing_wallet.get("coinBalance") is not None
                and existing_wallet.get("sparksBalance") is not None
            )
            query: dict[str, Any] = {"_id": existing_wallet["_id"]}
            if require_unfrozen:
                query["isFrozen"] = {"$ne": True}

            if has_dual:
                query[target_field] = {"$gte": debit}
                pos_update: dict[str, Any] = {
                    "$inc": {target_field: -debit},
                    "$set": {"updatedAt": now},
                }
            else:
                pos_update = {
                    "$set": {
                        "coinBalance": (
                            cur_coin - debit if currency == "COIN" else cur_coin
                        ),
                        "sparksBalance": (
                            cur_sparks - debit if currency == "SPARKS" else cur_sparks
                        ),
                        "updatedAt": now,
                    }
                }

            updated_wallet = await wallet_col.find_one_and_update(
                query,
                pos_update,
                return_document=ReturnDocument.AFTER,
                session=session,
            )
        if not updated_wallet:
            raise ApiError(
                status.BAD_REQUEST,
                f"Insufficient {label} balance or wallet frozen",
            )

    balance_after = int(updated_wallet.get(target_field) or 0)
    ledger_doc: dict[str, Any] = {
        "userId": user_oid,
        "authId": auth_oid,
        "currency": currency,
        "type": ledger_type,
        "amount": amount,
        "balanceAfter": balance_after,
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
