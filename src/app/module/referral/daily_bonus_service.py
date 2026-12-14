"""Server-Timezone Daily Bonus Streak Engine with Double-Claim Lock & Admin Freeze."""

import asyncio
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from bson import ObjectId
from pymongo import ReturnDocument
from pymongo.asynchronous.client_session import AsyncClientSession
from pymongo.errors import DuplicateKeyError

from src.app.module.admin.audit_log_model import AuditLog
from src.app.module.referral.daily_bonus_model import (
    DailyBonusClaim,
    DailyBonusConfig,
    DailyBonusState,
)
from src.app.module.referral.referral_service import confirm_referral_if_eligible
from src.app.module.user.user_model import User
from src.app.module.wallet.wallet_ledger_service import (
    apply_wallet_ledger_mutation,
    resolve_wallet_balances,
    run_in_transaction,
)
from src.app.module.wallet.wallet_model import Wallet
from src.error.api_error import ApiError
from src.types.auth_types import AuthUserPayload
from src.util.base_document import utcnow
from src.util.cache_helpers import distributed_lock
from src.util.enum import EnumAuditAction, EnumUserRole
from src.util.fire_and_forget import fire_and_forget
from src.util.http_status import status
from src.util.serialize import serialize


def _oid(value: Any, label: str = "ID") -> ObjectId:
    try:
        return ObjectId(str(value))
    except Exception as exc:
        raise ApiError(status.BAD_REQUEST, f"Invalid {label} format") from exc


def _server_dates(tz_name: str, now_utc: datetime | None = None) -> tuple[str, str, date]:
    tz = ZoneInfo(tz_name or "Asia/Dhaka")
    local_now = (now_utc or utcnow()).astimezone(tz)
    today = local_now.date()
    yesterday = today - timedelta(days=1)
    return today.isoformat(), yesterday.isoformat(), today


def _reward_for_streak(streak_day: int, cfg: dict[str, Any]) -> int:
    rewards = [int(r) for r in (cfg.get("dayRewards") or [1, 2, 3, 4, 5, 6, 7])]
    max_day = max(1, min(int(cfg.get("maxStreakDay") or len(rewards)), len(rewards)))
    behavior = cfg.get("capBehavior", "stay_at_max")
    if behavior == "cycle":
        idx = (streak_day - 1) % max_day
    else:
        idx = min(streak_day, max_day) - 1
    return int(rewards[idx])


async def get_or_create_daily_bonus_config() -> dict[str, Any]:
    now = utcnow()
    doc = await DailyBonusConfig.get_pymongo_collection().find_one_and_update(
        {"key": "default"},
        {
            "$setOnInsert": {
                "key": "default",
                "isEnabled": True,
                "timezone": "Asia/Dhaka",
                "maxStreakDay": 7,
                "capBehavior": "stay_at_max",
                "dayRewards": [1, 2, 3, 4, 5, 6, 7],
                "globalFreezeDates": [],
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


def _compute_next_streak(
    state: dict[str, Any] | None,
    today_date: date,
    yesterday_str: str,
    global_freeze_dates: set[str],
) -> tuple[int, int]:
    """Computes `(next_streak, freeze_credits_consumed)` handling missed days & freezes."""
    if not state or not state.get("lastClaimDateStr") or int(state.get("currentStreak") or 0) <= 0:
        return 1, 0

    last_str = str(state["lastClaimDateStr"])
    current = int(state.get("currentStreak") or 0)
    if last_str == yesterday_str:
        return current + 1, 0

    try:
        last_date = date.fromisoformat(last_str)
    except ValueError:
        return 1, 0

    gap_days = (today_date - last_date).days - 1
    if gap_days <= 0:
        return current + 1, 0

    uncovered_missed = 0
    for offset in range(1, gap_days + 1):
        d_str = (last_date + timedelta(days=offset)).isoformat()
        if d_str not in global_freeze_dates:
            uncovered_missed += 1

    freeze_credits = int(state.get("freezeCredits") or 0)
    if uncovered_missed <= freeze_credits:
        return current + 1, uncovered_missed
    return 1, 0


async def get_daily_bonus_status(
    user_data: AuthUserPayload, now_utc: datetime | None = None
) -> dict[str, Any]:
    auth_oid = _oid(user_data["authId"], "authId")
    cfg = await get_or_create_daily_bonus_config()
    tz_name = cfg.get("timezone", "Asia/Dhaka")
    today_str, yesterday_str, today_date = _server_dates(tz_name, now_utc)

    state, today_claim, recent_claims, wallet = await asyncio.gather(
        DailyBonusState.get_pymongo_collection().find_one({"authId": auth_oid}),
        DailyBonusClaim.get_pymongo_collection().find_one(
            {"authId": auth_oid, "claimDateStr": today_str}
        ),
        DailyBonusClaim.get_pymongo_collection()
        .find({"authId": auth_oid})
        .sort([("createdAt", -1)])
        .limit(14)
        .to_list(length=14),
        Wallet.get_pymongo_collection().find_one(
            {"authId": auth_oid},
            {
                "coinBalance": 1,
                "sparksBalance": 1,
                "balance": 1,
                "withdrawableBalance": 1,
                "bonusBalance": 1,
            },
        ),
    )
    coin_bal, sparks_bal = resolve_wallet_balances(wallet)

    claimed_today = today_claim is not None
    global_freezes = set(cfg.get("globalFreezeDates") or [])

    if claimed_today:
        effective_streak = int((state or {}).get("currentStreak") or 1)
        next_streak_day = effective_streak
        next_reward = int(today_claim.get("rewardSparks") or 0)
    else:
        next_streak_day, _ = _compute_next_streak(
            state, today_date, yesterday_str, global_freezes
        )
        effective_streak = next_streak_day - 1
        next_reward = _reward_for_streak(next_streak_day, cfg)

    max_day = max(1, int(cfg.get("maxStreakDay") or 7))
    rewards = [int(r) for r in (cfg.get("dayRewards") or [1, 2, 3, 4, 5, 6, 7])][:max_day]

    return {
        "isEnabled": bool(cfg.get("isEnabled", True)),
        "timezone": tz_name,
        "serverDateStr": today_str,
        "claimedToday": claimed_today,
        "canClaimToday": bool(cfg.get("isEnabled", True)) and not claimed_today,
        "currentStreak": effective_streak,
        "longestStreak": int((state or {}).get("longestStreak") or 0),
        "nextStreakDay": next_streak_day,
        "nextRewardSparks": next_reward,
        "maxStreakDay": max_day,
        "capBehavior": cfg.get("capBehavior", "stay_at_max"),
        "dayRewards": rewards,
        "freezeCredits": int((state or {}).get("freezeCredits") or 0),
        "totalClaimedDays": int((state or {}).get("totalClaimedDays") or 0),
        "totalSparksEarned": int((state or {}).get("totalSparksEarned") or 0),
        "coinBalance": coin_bal,
        "sparksBalance": sparks_bal,
        "recentClaims": serialize(recent_claims),
    }


async def claim_daily_bonus(
    user_data: AuthUserPayload,
    device_id: str | None,
    ip_address: str,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    auth_oid = _oid(user_data["authId"], "authId")
    user_oid = _oid(user_data["userId"], "userId")
    cfg = await get_or_create_daily_bonus_config()
    if not cfg.get("isEnabled", True):
        raise ApiError(status.BAD_REQUEST, "Daily bonus is currently paused")

    tz_name = cfg.get("timezone", "Asia/Dhaka")
    today_str, yesterday_str, today_date = _server_dates(tz_name, now_utc)
    global_freezes = set(cfg.get("globalFreezeDates") or [])

    lock_key = f"dailybonus:lock:{auth_oid}:{today_str}"
    async with distributed_lock(lock_key, timeout_seconds=15) as acquired:
        if not acquired:
            raise ApiError(
                status.CONFLICT, "Daily bonus claim already in progress. Please retry."
            )
        async def _tx(session: AsyncClientSession | None) -> dict[str, Any]:
            claim_col = DailyBonusClaim.get_pymongo_collection()
            existing = await claim_col.find_one(
                {"authId": auth_oid, "claimDateStr": today_str}, session=session
            )
            if existing:
                raise ApiError(
                    status.CONFLICT, "Daily bonus already claimed today"
                )

            state_col = DailyBonusState.get_pymongo_collection()
            state = await state_col.find_one({"authId": auth_oid}, session=session)
            next_streak, freeze_used = _compute_next_streak(
                state, today_date, yesterday_str, global_freezes
            )
            reward_sparks = _reward_for_streak(next_streak, cfg)
            now = now_utc or utcnow()

            ledger_id_str: str | None = None
            new_sparks_balance = 0
            if reward_sparks > 0:
                ledger_doc, _ = await apply_wallet_ledger_mutation(
                    auth_oid=auth_oid,
                    user_oid=user_oid,
                    ledger_type="DAILY_BONUS",
                    currency="SPARKS",
                    amount=reward_sparks,
                    reference_id=f"daily_bonus:{today_str}",
                    idempotency_key=f"daily_bonus:{auth_oid}:{today_str}",
                    note=f"Daily bonus Day {next_streak} ({today_str})",
                    device_id=device_id,
                    check_ban=True,
                    require_unfrozen=True,
                    session=session,
                )
                ledger_id_str = str(ledger_doc["_id"])
                new_sparks_balance = int(ledger_doc["balanceAfter"])
            else:
                w = await Wallet.get_pymongo_collection().find_one(
                    {"authId": auth_oid},
                    {
                        "coinBalance": 1,
                        "sparksBalance": 1,
                        "balance": 1,
                        "withdrawableBalance": 1,
                        "bonusBalance": 1,
                    },
                    session=session,
                )
                _, new_sparks_balance = resolve_wallet_balances(w)

            claim_doc: dict[str, Any] = {
                "authId": auth_oid,
                "claimDateStr": today_str,
                "streakDay": next_streak,
                "rewardSparks": reward_sparks,
                "ledgerId": ledger_id_str,
                "isAdminRestored": False,
                "deviceId": device_id,
                "ipAddress": ip_address,
                "isDeleted": False,
                "deletedAt": None,
                "createdAt": now,
                "updatedAt": now,
            }
            try:
                ins = await claim_col.insert_one(claim_doc, session=session)
                claim_doc["_id"] = ins.inserted_id
            except DuplicateKeyError as exc:
                raise ApiError(
                    status.CONFLICT, "Daily bonus already claimed today"
                ) from exc

            prev_longest = int((state or {}).get("longestStreak") or 0)
            prev_freezes = int((state or {}).get("freezeCredits") or 0)
            new_longest = max(prev_longest, next_streak)
            remaining_freezes = max(0, prev_freezes - freeze_used)

            updated_state = await state_col.find_one_and_update(
                {"authId": auth_oid},
                {
                    "$set": {
                        "currentStreak": next_streak,
                        "longestStreak": new_longest,
                        "lastClaimDateStr": today_str,
                        "freezeCredits": remaining_freezes,
                        "updatedAt": now,
                    },
                    "$inc": {
                        "totalClaimedDays": 1,
                        "totalSparksEarned": reward_sparks,
                    },
                    "$setOnInsert": {
                        "authId": auth_oid,
                        "isDeleted": False,
                        "deletedAt": None,
                        "createdAt": now,
                    },
                },
                upsert=True,
                return_document=ReturnDocument.AFTER,
                session=session,
            )

            return {
                "claim": serialize(claim_doc),
                "state": serialize(updated_state),
                "rewardSparks": reward_sparks,
                "streakDay": next_streak,
                "sparksBalance": new_sparks_balance,
            }

        res = await run_in_transaction(_tx)

    fire_and_forget(confirm_referral_if_eligible(auth_oid, "daily_claim"))
    return res


async def admin_get_daily_bonus_config() -> dict[str, Any]:
    return serialize(await get_or_create_daily_bonus_config())


async def admin_update_daily_bonus_config(
    admin: AuthUserPayload, payload: dict[str, Any]
) -> dict[str, Any]:
    await get_or_create_daily_bonus_config()
    admin_oid = _oid(admin["authId"], "admin authId")
    updates = {k: v for k, v in payload.items() if v is not None}
    updates["updatedBy"] = admin_oid
    updates["updatedAt"] = utcnow()

    updated = await DailyBonusConfig.get_pymongo_collection().find_one_and_update(
        {"key": "default"},
        {"$set": updates},
        return_document=ReturnDocument.AFTER,
    )
    await AuditLog.get_pymongo_collection().insert_one(
        {
            "action": EnumAuditAction.DAILY_BONUS_CONFIG_UPDATE,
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


async def admin_restore_user_streak(
    admin: AuthUserPayload, payload: dict[str, Any]
) -> dict[str, Any]:
    target_auth_oid = _oid(payload["targetAuthId"], "targetAuthId")
    admin_oid = _oid(admin["authId"], "admin authId")
    user_doc = await User.get_pymongo_collection().find_one(
        {"authId": target_auth_oid}, {"_id": 1}
    )
    if not user_doc:
        raise ApiError(status.NOT_FOUND, "Target user not found")

    cfg = await get_or_create_daily_bonus_config()
    _, yesterday_str, _ = _server_dates(cfg.get("timezone", "Asia/Dhaka"))
    now = utcnow()

    set_fields: dict[str, Any] = {"updatedAt": now}
    if payload.get("currentStreak") is not None:
        set_fields["currentStreak"] = int(payload["currentStreak"])
        set_fields["lastClaimDateStr"] = yesterday_str

    inc_fields: dict[str, int] = {}
    if int(payload.get("addFreezeCredits") or 0) > 0:
        inc_fields["freezeCredits"] = int(payload["addFreezeCredits"])

    update_ops: dict[str, Any] = {
        "$set": set_fields,
        "$setOnInsert": {
            "authId": target_auth_oid,
            "longestStreak": int(payload.get("currentStreak") or 0),
            "totalClaimedDays": 0,
            "totalSparksEarned": 0,
            "isDeleted": False,
            "deletedAt": None,
            "createdAt": now,
        },
    }
    if inc_fields:
        update_ops["$inc"] = inc_fields

    updated = await DailyBonusState.get_pymongo_collection().find_one_and_update(
        {"authId": target_auth_oid},
        update_ops,
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    await AuditLog.get_pymongo_collection().insert_one(
        {
            "action": EnumAuditAction.DAILY_BONUS_STREAK_RESTORE,
            "performedBy": admin_oid,
            "performedByRole": admin.get("role", EnumUserRole.ADMIN),
            "targetAuthId": target_auth_oid,
            "targetUserId": user_doc["_id"],
            "internalNote": str(payload["note"]),
            "oldStatus": "STREAK",
            "newStatus": "RESTORED",
            "metadata": {
                "currentStreak": payload.get("currentStreak"),
                "addFreezeCredits": payload.get("addFreezeCredits", 0),
            },
            "isDeleted": False,
            "deletedAt": None,
            "createdAt": now,
            "updatedAt": now,
        }
    )
    return serialize(updated)


async def send_daily_streak_reminders(now_utc: datetime | None = None) -> int:
    """Evening reminder for users with streak >= 2 who haven't claimed today (deduped 24h in Redis)."""
    from zoneinfo import ZoneInfo

    from src.connection.connect_redis import get_redis_client
    from src.util.enum import EnumNotificationType
    from src.util.post_notification import (
        post_notification_batch,
        resolve_profile_user_ids,
    )

    cfg = await get_or_create_daily_bonus_config()
    if not cfg.get("isEnabled", True):
        return 0

    tz_name = str(cfg.get("timezone") or "Asia/Dhaka")
    current_utc = now_utc or utcnow()
    today_str, _, _ = _server_dates(tz_name, current_utc)
    if current_utc.astimezone(ZoneInfo(tz_name)).hour < 20:
        return 0

    client = get_redis_client()
    if client is not None:
        try:
            acquired = await client.set(
                f"cache:dailybonus:streak_reminded:{today_str}",
                "1",
                nx=True,
                ex=86400,
            )
            if not acquired:
                return 0
        except Exception:
            pass

    cursor = (
        DailyBonusState.get_pymongo_collection()
        .find(
            {
                "currentStreak": {"$gte": 2},
                "lastClaimDateStr": {"$ne": today_str},
                "isDeleted": {"$ne": True},
            },
            {"authId": 1},
        )
        .batch_size(500)
    )
    sent_total = 0
    batch: list[str] = []
    title = "Keep Your Daily Streak Alive!"
    message = "Claim today's Daily Bonus before midnight to protect your Sparks streak!"
    data = {"type": "daily_bonus", "action": "streak_reminder"}

    async for row in cursor:
        batch.append(str(row["authId"]))
        if len(batch) >= 500:
            user_map = await resolve_profile_user_ids(batch)
            uids = [user_map[aid] for aid in batch if aid in user_map]
            if uids:
                sent_total += await post_notification_batch(
                    recipient_user_ids=uids,
                    title=title,
                    message=message,
                    notification_type=EnumNotificationType.REWARD,
                    data=data,
                )
            batch = []

    if batch:
        user_map = await resolve_profile_user_ids(batch)
        uids = [user_map[aid] for aid in batch if aid in user_map]
        if uids:
            sent_total += await post_notification_batch(
                recipient_user_ids=uids,
                title=title,
                message=message,
                notification_type=EnumNotificationType.REWARD,
                data=data,
            )
    return sent_total
