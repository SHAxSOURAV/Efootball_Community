"""Wallet Configuration & Super Admin Step-Up Verification Service."""

from datetime import UTC, datetime
from typing import Any

from bson import ObjectId
from pymongo import ReturnDocument

from src.app.module.auth.auth_model import Auth
from src.app.module.wallet.wallet_ledger_service import (
    wallet_oid as _oid,
)
from src.app.module.wallet.wallet_ledger_service import (
    write_coin_audit as _write_coin_audit,
)
from src.app.module.wallet.wallet_model import WalletConfig
from src.config import config
from src.connection.connect_redis import get_redis_client
from src.error.api_error import ApiError
from src.types.auth_types import AuthUserPayload
from src.util.base_document import utcnow
from src.util.cache_helpers import distributed_lock
from src.util.email_helpers import EmailHelpers
from src.util.enum import EnumAuditAction, EnumUserRole
from src.util.fire_and_forget import fire_and_forget
from src.util.http_status import status
from src.util.serialize import serialize

_STEP_UP_MAX_FAILS = 5
_STEP_UP_LOCKOUT_SECONDS = 900


def _aware_utc(dt: datetime | None, fallback: datetime) -> datetime:
    if dt is None:
        return fallback
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def is_withdraw_currently_open(
    cfg_doc: dict[str, Any] | None, now: datetime | None = None
) -> tuple[bool, datetime]:
    current = now or utcnow()
    doc = cfg_doc or {}
    launch_at = _aware_utc(doc.get("withdrawLaunchAt"), config.coin.withdraw_launch_at)
    mode = str(doc.get("withdrawMode") or "auto")
    if mode == "paused":
        return False, launch_at
    if mode == "enabled":
        return True, launch_at
    return current >= launch_at, launch_at


async def get_or_create_wallet_config() -> dict[str, Any]:
    """Returns the singleton WalletConfig document, seeding from env on first read."""
    now = utcnow()
    doc = await WalletConfig.get_pymongo_collection().find_one_and_update(
        {"key": "default"},
        {
            "$setOnInsert": {
                "key": "default",
                "bkashNumber": config.coin.bkash_number,
                "withdrawMode": "auto",
                "withdrawLaunchAt": config.coin.withdraw_launch_at,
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
    return doc or {
        "bkashNumber": config.coin.bkash_number,
        "withdrawMode": "auto",
        "withdrawLaunchAt": config.coin.withdraw_launch_at,
    }


def _wallet_config_response(doc: dict[str, Any]) -> dict[str, Any]:
    is_open, launch_at = is_withdraw_currently_open(doc)
    bdt_per_coin = max(1, config.coin.bdt_per_coin)
    min_wd_coins = max(1, (config.coin.min_withdraw_bdt + bdt_per_coin - 1) // bdt_per_coin)
    max_wd_coins = max(min_wd_coins, config.coin.max_withdraw_bdt // bdt_per_coin)
    return serialize(
        {
            "coinName": config.coin.coin_name,
            "sparksName": config.coin.sparks_name,
            "bdtPerCoin": bdt_per_coin,
            "sparksPerCoin": config.coin.sparks_per_coin,
            "bkashNumber": str(doc.get("bkashNumber") or config.coin.bkash_number),
            "minTopupBdt": config.coin.min_topup_bdt,
            "maxTopupBdt": config.coin.max_topup_bdt,
            "pendingExpiryHours": config.coin.pending_expiry_hours,
            "withdrawMode": str(doc.get("withdrawMode") or "auto"),
            "isWithdrawOpen": is_open,
            "withdrawLaunchAt": launch_at,
            "minWithdrawBdt": config.coin.min_withdraw_bdt,
            "maxWithdrawBdt": config.coin.max_withdraw_bdt,
            "minWithdrawCoins": min_wd_coins,
            "maxWithdrawCoins": max_wd_coins,
            "withdrawFeePercent": config.coin.withdraw_fee_percent,
            "updatedAt": doc.get("updatedAt"),
        }
    )


async def admin_get_config() -> dict[str, Any]:
    doc = await get_or_create_wallet_config()
    return _wallet_config_response(doc)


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
    attempted_action: str,
    ip_address: str,
    user_agent: str,
) -> dict[str, Any]:
    """Enforces live DB SUPER_ADMIN role, active state, session freshness, and bcrypt step-up."""
    if admin.get("role") != EnumUserRole.SUPER_ADMIN:
        raise ApiError(
            status.FORBIDDEN,
            "Only Super Admin can change wallet configuration",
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
            "Only Super Admin can change wallet configuration",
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
            note="Failed Super Admin password verification for wallet config update",
            ip=ip_address,
            user_agent=user_agent,
            metadata={"attemptedAction": attempted_action},
        )
        _notify_bkash_config_event(
            [actor_email, config.super_admin.email],
            event="FAILED",
            actor_email=actor_email,
            prev_number="UNCHANGED",
            new_number=attempted_action,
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
    new_number = (
        str(payload["bkashNumber"]).strip()
        if payload.get("bkashNumber") is not None
        else None
    )
    new_withdraw_mode = (
        str(payload["withdrawMode"]).strip()
        if payload.get("withdrawMode") is not None
        else None
    )
    current_password = str(payload.get("currentPassword") or "")

    auth_doc = await _verify_super_admin_step_up(
        admin,
        admin_oid,
        current_password,
        new_number or f"withdrawMode:{new_withdraw_mode}",
        ip_address,
        user_agent,
    )

    async with distributed_lock("wallet_config_update", timeout_seconds=5):
        current = await get_or_create_wallet_config()
        prev_number = str(current.get("bkashNumber") or config.coin.bkash_number)
        prev_mode = str(current.get("withdrawMode") or "auto")
        now = utcnow()

        set_fields: dict[str, Any] = {"updatedBy": admin_oid, "updatedAt": now}
        if new_number is not None:
            set_fields["bkashNumber"] = new_number
        if new_withdraw_mode is not None:
            set_fields["withdrawMode"] = new_withdraw_mode

        updated = await WalletConfig.get_pymongo_collection().find_one_and_update(
            {"key": "default"},
            {"$set": set_fields},
            return_document=ReturnDocument.AFTER,
        )

        actor_email = str(auth_doc.get("email") or admin.get("email") or "")
        if new_number is not None and prev_number != new_number:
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
        if new_withdraw_mode is not None and prev_mode != new_withdraw_mode:
            await _write_coin_audit(
                admin,
                EnumAuditAction.COIN_CONFIG_UPDATE,
                admin_oid,
                None,
                actor_email,
                prev_mode,
                new_withdraw_mode,
                target_role=EnumUserRole.SUPER_ADMIN,
                note=f"Updated withdrawMode from {prev_mode} to {new_withdraw_mode}",
                ip=ip_address,
                user_agent=user_agent,
                metadata={
                    "withdrawMode": new_withdraw_mode,
                    "previousWithdrawMode": prev_mode,
                },
            )

    return _wallet_config_response(
        updated
        or {
            "bkashNumber": new_number or prev_number,
            "withdrawMode": new_withdraw_mode or prev_mode,
            "updatedAt": now,
        }
    )
