"""Dual-Currency Wallet Overview, Spend & Reconciliation Service (COIN & Sparks)."""

import asyncio
from datetime import UTC, datetime
from typing import Any

from bson import ObjectId
from pymongo.asynchronous.client_session import AsyncClientSession

from src.app.module.wallet.wallet_admin_service import (
    admin_adjust_balance,
    admin_create_ban,
    admin_list_bans,
    admin_revoke_ban,
)
from src.app.module.wallet.wallet_config_service import (
    admin_get_config,
    admin_update_config,
    get_or_create_wallet_config,
    is_withdraw_currently_open,
)
from src.app.module.wallet.wallet_ledger_service import (
    apply_wallet_ledger_mutation,
    ensure_wallet,
    get_active_coin_ban_for_auth,
    get_trusted_client_ip,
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
from src.app.module.wallet.wallet_model import (
    CoinLedger,
    TopUpRequest,
    Wallet,
    WithdrawRequest,
)
from src.app.module.wallet.wallet_topup_service import (
    MAX_PENDING_TOPUPS_PER_USER,
    admin_approve_topup,
    admin_list_topups,
    admin_reassign_topup,
    admin_reject_topup,
    admin_reopen_topup,
    admin_reverse_topup,
    expire_stale_topups,
    submit_topup,
)
from src.app.module.wallet.wallet_withdraw_service import (
    MAX_PENDING_WITHDRAWS_PER_USER,
    admin_approve_withdraw,
    admin_list_withdraws,
    admin_reject_withdraw,
    calculate_withdraw_breakdown,
    cancel_withdraw,
    submit_withdraw,
)
from src.config import config
from src.error.api_error import ApiError
from src.types.auth_types import AuthUserPayload
from src.util.base_document import utcnow
from src.util.http_status import status
from src.util.logger import error_logger, logger
from src.util.serialize import serialize

__all__ = [
    "MAX_PENDING_TOPUPS_PER_USER",
    "MAX_PENDING_WITHDRAWS_PER_USER",
    "WalletService",
    "build_sparks_earning_guide",
    "calculate_withdraw_breakdown",
    "expire_stale_topups",
    "get_trusted_client_ip",
    "reconcile_wallets_and_ledgers",
]


def _coin_config_dict(
    bkash_number: str | None = None,
    cfg_doc: dict[str, Any] | None = None,
) -> dict[str, Any]:
    is_open, launch_at = is_withdraw_currently_open(cfg_doc)
    bdt_per_coin = max(1, config.coin.bdt_per_coin)
    min_wd_coins = max(
        1, (config.coin.min_withdraw_bdt + bdt_per_coin - 1) // bdt_per_coin
    )
    max_wd_coins = max(min_wd_coins, config.coin.max_withdraw_bdt // bdt_per_coin)
    return {
        "coinName": config.coin.coin_name,
        "sparksName": config.coin.sparks_name,
        "bdtPerCoin": bdt_per_coin,
        "sparksPerCoin": config.coin.sparks_per_coin,
        "bkashNumber": bkash_number or config.coin.bkash_number,
        "minTopupBdt": config.coin.min_topup_bdt,
        "maxTopupBdt": config.coin.max_topup_bdt,
        "pendingExpiryHours": config.coin.pending_expiry_hours,
        "maxPendingRequests": MAX_PENDING_TOPUPS_PER_USER,
        "withdrawMode": str((cfg_doc or {}).get("withdrawMode") or "auto"),
        "isWithdrawOpen": is_open,
        "withdrawLaunchAt": launch_at,
        "minWithdrawBdt": config.coin.min_withdraw_bdt,
        "maxWithdrawBdt": config.coin.max_withdraw_bdt,
        "minWithdrawCoins": min_wd_coins,
        "maxWithdrawCoins": max_wd_coins,
        "withdrawFeePercent": config.coin.withdraw_fee_percent,
        "maxPendingWithdrawRequests": MAX_PENDING_WITHDRAWS_PER_USER,
    }


def _parse_utc_dt(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    if isinstance(value, str) and value.strip():
        try:
            dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
            return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
        except ValueError:
            return None
    return None


def build_sparks_earning_guide(
    daily_cfg: dict[str, Any] | None,
    ref_cfg: dict[str, Any] | None,
    promo_cfg: dict[str, Any] | None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Builds the active free Sparks earning guide from live admin configs."""
    current = now or datetime.now(UTC)
    methods: list[dict[str, Any]] = []

    if daily_cfg and bool(daily_cfg.get("isEnabled", True)):
        raw_rewards = daily_cfg.get("dayRewards") or []
        rewards = [
            int(x) for x in raw_rewards if isinstance(x, (int, float)) and int(x) > 0
        ]
        if rewards:
            min_r, max_r = min(rewards), max(rewards)
            max_day = int(daily_cfg.get("maxStreakDay") or len(rewards))
            rate_label = (
                f"+{min_r} Sparks/day"
                if min_r == max_r
                else f"+{min_r}-{max_r} Sparks/day"
            )
            methods.append(
                {
                    "id": "daily_bonus",
                    "title": "Daily Check-In",
                    "badge": rate_label,
                    "description": f"Claim once daily to grow up to a {max_day}-day streak.",
                    "route": "/(tabs)/giveaway",
                    "actionLabel": "Claim",
                }
            )

    if ref_cfg and bool(ref_cfg.get("isEnabled", True)):
        start_at = _parse_utc_dt(ref_cfg.get("startAt"))
        end_at = _parse_utc_dt(ref_cfg.get("endAt"))
        within_window = (start_at is None or current >= start_at) and (
            end_at is None or current <= end_at
        )
        ref_sparks = int(ref_cfg.get("referrerRewardSparks") or 0)
        inv_sparks = int(ref_cfg.get("inviteeRewardSparks") or 0)
        if within_window and (ref_sparks > 0 or inv_sparks > 0):
            if ref_sparks > 0 and inv_sparks > 0:
                badge = f"+{ref_sparks} you · +{inv_sparks} friend"
            elif ref_sparks > 0:
                badge = f"+{ref_sparks} Sparks/invite"
            else:
                badge = f"+{inv_sparks} welcome Sparks"
            req = str(ref_cfg.get("requireFirstAction") or "daily_claim")
            desc = (
                "Invite a friend with your code; rewarded after their 1st daily claim."
                if req == "daily_claim"
                else "Invite a friend with your referral code and earn after signup verification."
            )
            title = str(ref_cfg.get("campaignName") or "").strip() or "Invite Friends"
            methods.append(
                {
                    "id": "referral",
                    "title": title,
                    "badge": badge,
                    "description": desc,
                    "route": "/(tabs)/giveaway",
                    "actionLabel": "Invite",
                }
            )

    any_promo_active = False
    daily_promo_cap = 0
    if promo_cfg and bool(promo_cfg.get("isEnabled", True)):
        daily_promo_cap = max(0, int(promo_cfg.get("dailyCapSparks") or 0))
        post_sparks = int(promo_cfg.get("postCreateRewardSparks") or 0)
        max_posts = int(promo_cfg.get("maxPostRewardsPerDay") or 0)
        min_post_chars = max(0, int(promo_cfg.get("minPostChars") or 0))
        if post_sparks > 0 and max_posts > 0:
            any_promo_active = True
            methods.append(
                {
                    "id": "promo_post",
                    "title": "Create Home Posts",
                    "badge": f"+{post_sparks} Sparks/post",
                    "description": f"Share original posts ({min_post_chars}+ chars). Up to {max_posts}/day.",
                    "route": "/(tabs)",
                    "actionLabel": "Post",
                }
            )

        comment_sparks = int(promo_cfg.get("commentAuthorRewardSparks") or 0)
        max_comments = int(promo_cfg.get("maxCommentRewardsPerDay") or 0)
        min_comment_chars = max(0, int(promo_cfg.get("minCommentChars") or 0))
        if comment_sparks > 0 and max_comments > 0:
            any_promo_active = True
            methods.append(
                {
                    "id": "promo_comment",
                    "title": "Comment on Posts",
                    "badge": f"+{comment_sparks} Sparks/comment",
                    "description": f"Write meaningful replies ({min_comment_chars}+ chars). Up to {max_comments}/day.",
                    "route": "/(tabs)",
                    "actionLabel": "Feed",
                }
            )

        comment_recv = int(promo_cfg.get("commentPostOwnerRewardSparks") or 0)
        if comment_recv > 0:
            any_promo_active = True
            methods.append(
                {
                    "id": "promo_comment_received",
                    "title": "Comments on Your Posts",
                    "badge": f"+{comment_recv} Sparks",
                    "description": "Earned when another verified player comments on your post.",
                    "route": "/(tabs)",
                    "actionLabel": "Feed",
                }
            )

        like_recv = int(promo_cfg.get("likePostOwnerRewardSparks") or 0)
        max_likes = int(promo_cfg.get("maxLikeRewardsPerDay") or 0)
        if like_recv > 0 and max_likes > 0:
            any_promo_active = True
            methods.append(
                {
                    "id": "promo_like_received",
                    "title": "Likes on Your Posts",
                    "badge": f"+{like_recv} Sparks/like",
                    "description": f"Earned when verified players like your posts. Up to {max_likes}/day.",
                    "route": "/(tabs)",
                    "actionLabel": "Feed",
                }
            )

    return {
        "dailyPromoCapSparks": daily_promo_cap if any_promo_active else 0,
        "methods": methods,
    }


async def _fetch_sparks_earning_guide() -> dict[str, Any]:
    try:
        from src.app.module.referral.daily_bonus_service import (
            get_or_create_daily_bonus_config,
        )
        from src.app.module.referral.promo_sparks_service import get_promo_config
        from src.app.module.referral.referral_service import (
            get_or_create_referral_config,
        )

        daily_cfg, ref_cfg, promo_cfg = await asyncio.gather(
            get_or_create_daily_bonus_config(),
            get_or_create_referral_config(),
            get_promo_config(),
        )
        return build_sparks_earning_guide(daily_cfg, ref_cfg, promo_cfg)
    except Exception as exc:
        error_logger.error(f"Failed to build sparks earning guide: {exc}")
        return {"dailyPromoCapSparks": 0, "methods": []}


async def get_my_wallet(
    user_data: AuthUserPayload, currency_filter: str | None = None
) -> dict[str, Any]:
    """Returns separate COIN & Sparks balances, active ban, top-up/withdraw timelines, and ledger."""
    auth_oid = _oid(user_data["authId"])
    profile = await _resolve_profile(auth_oid, user_data.get("role"))
    user_oid = ObjectId(str(profile["_id"]))

    await expire_stale_topups(auth_oid)

    ledger_query: dict[str, Any] = {"authId": auth_oid}
    cleaned_filter = (currency_filter or "").strip().upper()
    if cleaned_filter in ("COIN", "SPARKS"):
        ledger_query["currency"] = cleaned_filter

    (wallet, requests, withdraws, ledgers, active_ban, cfg_doc), sparks_guide = await asyncio.gather(
        asyncio.gather(
            ensure_wallet(auth_oid, user_oid),
            TopUpRequest.get_pymongo_collection()
            .find({"authId": auth_oid})
            .sort([("createdAt", -1)])
            .limit(30)
            .to_list(length=30),
            WithdrawRequest.get_pymongo_collection()
            .find({"authId": auth_oid})
            .sort([("createdAt", -1)])
            .limit(30)
            .to_list(length=30),
            CoinLedger.get_pymongo_collection()
            .find(ledger_query)
            .sort([("createdAt", -1)])
            .limit(50)
            .to_list(length=50),
            get_active_coin_ban_for_auth(auth_oid),
            get_or_create_wallet_config(),
        ),
        _fetch_sparks_earning_guide(),
    )

    coin_bal, sparks_bal = resolve_wallet_balances(wallet)

    return serialize(
        {
            "wallet": {
                "_id": wallet["_id"],
                "coinBalance": coin_bal,
                "sparksBalance": sparks_bal,
                "isFrozen": bool(wallet.get("isFrozen", False)),
                "freezeReason": wallet.get("freezeReason"),
                "updatedAt": wallet.get("updatedAt"),
            },
            "config": _coin_config_dict(
                str(cfg_doc.get("bkashNumber") or config.coin.bkash_number),
                cfg_doc,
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
            "withdrawRequests": withdraws,
            "ledger": ledgers,
            "sparksEarningGuide": sparks_guide,
        }
    )


async def spend_coins(
    user_data: AuthUserPayload,
    amount: int,
    reference_id: str,
    idempotency_key: str,
    note: str | None = None,
) -> dict[str, Any]:
    """Atomic negative-balance-safe COIN debit via CoinLedger (never touches Sparks)."""
    if amount <= 0:
        raise ApiError(status.BAD_REQUEST, "Spend amount must be positive")
    auth_oid = _oid(user_data["authId"])
    profile = await _resolve_profile(auth_oid, user_data.get("role"))
    user_oid = ObjectId(str(profile["_id"]))

    async def _tx(session: AsyncClientSession | None) -> dict[str, Any]:
        ledger_doc, _ = await apply_wallet_ledger_mutation(
            auth_oid=auth_oid,
            user_oid=user_oid,
            ledger_type="SPEND",
            currency="COIN",
            amount=-amount,
            reference_id=reference_id,
            idempotency_key=idempotency_key,
            note=note,
            check_ban=True,
            require_unfrozen=True,
            allow_negative=False,
            session=session,
        )
        return serialize(ledger_doc)

    return await _run_in_transaction(_tx)


async def reconcile_wallets_and_ledgers() -> dict[str, Any]:
    """Verifies SUM(CoinLedger.amount) per currency matches Wallet.coinBalance & Wallet.sparksBalance."""
    ledger_totals_cursor = await CoinLedger.get_pymongo_collection().aggregate(
        [
            {"$match": {"currency": {"$in": ["COIN", "SPARKS"]}}},
            {
                "$group": {
                    "_id": {"authId": "$authId", "currency": "$currency"},
                    "ledgerSum": {"$sum": "$amount"},
                }
            },
        ]
    )
    ledger_rows = await ledger_totals_cursor.to_list(length=20000)
    coin_sum_by_auth: dict[str, int] = {}
    sparks_sum_by_auth: dict[str, int] = {}
    for r in ledger_rows:
        aid = str(r["_id"]["authId"])
        cur = str(r["_id"]["currency"])
        val = int(r["ledgerSum"])
        if cur == "COIN":
            coin_sum_by_auth[aid] = val
        elif cur == "SPARKS":
            sparks_sum_by_auth[aid] = val

    wallets = (
        await Wallet.get_pymongo_collection()
        .find(
            {},
            {
                "_id": 1,
                "authId": 1,
                "userId": 1,
                "coinBalance": 1,
                "sparksBalance": 1,
                "balance": 1,
                "withdrawableBalance": 1,
                "bonusBalance": 1,
                "isFrozen": 1,
            },
        )
        .to_list(length=10000)
    )

    mismatches: list[dict[str, Any]] = []
    for w in wallets:
        aid = str(w["authId"])
        c_bal, s_bal = resolve_wallet_balances(w)
        c_sum = coin_sum_by_auth.get(aid, 0)
        s_sum = sparks_sum_by_auth.get(aid, 0)
        unfrozen_negative = (not bool(w.get("isFrozen"))) and (c_bal < 0 or s_bal < 0)
        if c_bal != c_sum or s_bal != s_sum or unfrozen_negative:
            mismatches.append(
                {
                    "walletId": str(w["_id"]),
                    "authId": aid,
                    "coinBalance": c_bal,
                    "coinLedgerSum": c_sum,
                    "sparksBalance": s_bal,
                    "sparksLedgerSum": s_sum,
                    "coinDelta": c_bal - c_sum,
                    "sparksDelta": s_bal - s_sum,
                    "unfrozenNegative": unfrozen_negative,
                }
            )

    if mismatches:
        error_logger.error(
            f"COIN RECONCILIATION MISMATCH: {len(mismatches)} wallet(s) out of sync: {mismatches[:5]}"
        )
    else:
        logger.info(
            f"Dual-currency reconciliation OK ({len(wallets)} wallets verified)"
        )

    return {
        "checkedAt": utcnow(),
        "walletsChecked": len(wallets),
        "mismatchCount": len(mismatches),
        "mismatches": mismatches[:25],
    }


class WalletService:
    get_my_wallet = staticmethod(get_my_wallet)
    submit_topup = staticmethod(submit_topup)
    submit_withdraw = staticmethod(submit_withdraw)
    cancel_withdraw = staticmethod(cancel_withdraw)
    spend_coins = staticmethod(spend_coins)
    admin_list_topups = staticmethod(admin_list_topups)
    admin_approve_topup = staticmethod(admin_approve_topup)
    admin_reject_topup = staticmethod(admin_reject_topup)
    admin_reopen_topup = staticmethod(admin_reopen_topup)
    admin_reverse_topup = staticmethod(admin_reverse_topup)
    admin_reassign_topup = staticmethod(admin_reassign_topup)
    admin_list_withdraws = staticmethod(admin_list_withdraws)
    admin_approve_withdraw = staticmethod(admin_approve_withdraw)
    admin_reject_withdraw = staticmethod(admin_reject_withdraw)
    admin_adjust_balance = staticmethod(admin_adjust_balance)
    admin_create_ban = staticmethod(admin_create_ban)
    admin_revoke_ban = staticmethod(admin_revoke_ban)
    admin_list_bans = staticmethod(admin_list_bans)
    admin_get_config = staticmethod(admin_get_config)
    admin_update_config = staticmethod(admin_update_config)
    reconcile_wallets_and_ledgers = staticmethod(reconcile_wallets_and_ledgers)
