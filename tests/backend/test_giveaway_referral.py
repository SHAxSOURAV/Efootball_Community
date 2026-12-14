from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
from bson import ObjectId
from pydantic import ValidationError

from src.app.module.auth.auth_validation import Register
from src.app.module.giveaway import (
    giveaway_draw_service,
    giveaway_entry_service,
    giveaway_notification_service,
    giveaway_service,
)
from src.app.module.giveaway.giveaway_validation import GiveawayValidation
from src.app.module.referral import (
    daily_bonus_service,
    email_guard_service,
    referral_service,
)
from src.app.module.user.user_validation import UpdateProfileBody
from src.error.api_error import ApiError
from src.util.text_validators import (
    canonicalize_email,
    contains_emoji,
    reject_emojis,
    strip_emojis,
)


async def _fake_tx(fn):
    return await fn(None)


def test_emoji_restrictions_on_signup_and_profile_edit() -> None:
    assert contains_emoji("Messi 🐐") is True
    assert contains_emoji("Lionel Messi") is False
    assert strip_emojis("Pro 🏆 Player 🔥") == "Pro Player"

    with pytest.raises(ValueError, match="cannot contain emojis"):
        reject_emojis("Player 🔥", "Name")

    # Signup schema blocks emoji in name
    with pytest.raises(ValidationError):
        Register.model_validate(
            {
                "body": {
                    "name": "Player 🏆",
                    "email": "player@example.com",
                    "password": "StrongPassword123",
                    "confirmPassword": "StrongPassword123",
                    "acceptedTerms": True,
                    "acceptedPrivacy": True,
                    "termsVersion": "1.0.0",
                    "privacyVersion": "1.0.0",
                }
            }
        )

    # Profile edit schema blocks emoji in name, favoritePlayer, and address
    for field, val in [
        ("name", "Goal ⚽"),
        ("favoritePlayer", "Neymar 🇧🇷"),
        ("address", "Dhaka 🇧🇩"),
    ]:
        with pytest.raises(ValidationError):
            UpdateProfileBody.model_validate({field: val})


def test_gmail_canonicalization_and_disposable_email_guard() -> None:
    assert canonicalize_email("  A.B+promo@googlemail.com ") == "ab@gmail.com"
    assert canonicalize_email("john.doe+1@gmail.com") == "johndoe@gmail.com"
    assert canonicalize_email("user+tag@yahoo.com") == "user@yahoo.com"


@pytest.mark.asyncio
async def test_disposable_email_blocked_and_mx_checked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        email_guard_service, "get_admin_blocked_domains", AsyncMock(return_value={"customtemp.xyz"})
    )
    monkeypatch.setattr(email_guard_service, "verify_domain_has_mx", AsyncMock(return_value=True))

    with pytest.raises(ApiError, match="Disposable"):
        await email_guard_service.validate_signup_email_guard("spam@yopmail.com")

    with pytest.raises(ApiError, match="Disposable"):
        await email_guard_service.validate_signup_email_guard("x@sub.yopmail.com")

    with pytest.raises(ApiError, match="Disposable"):
        await email_guard_service.validate_signup_email_guard("x@customtemp.xyz")

    monkeypatch.setattr(email_guard_service, "verify_domain_has_mx", AsyncMock(return_value=False))
    with pytest.raises(ApiError, match="cannot receive emails"):
        await email_guard_service.validate_signup_email_guard("x@nomxdomain.invalid")


def test_daily_bonus_streak_math_and_cap_behavior() -> None:
    cfg_stay = {"dayRewards": [1, 2, 3, 4, 5], "maxStreakDay": 5, "capBehavior": "stay_at_max"}
    assert daily_bonus_service._reward_for_streak(1, cfg_stay) == 1
    assert daily_bonus_service._reward_for_streak(5, cfg_stay) == 5
    assert daily_bonus_service._reward_for_streak(9, cfg_stay) == 5

    cfg_cycle = {"dayRewards": [1, 2, 3], "maxStreakDay": 3, "capBehavior": "cycle"}
    assert daily_bonus_service._reward_for_streak(4, cfg_cycle) == 1
    assert daily_bonus_service._reward_for_streak(5, cfg_cycle) == 2

    # Missed day resets to 1 unless covered by globalFreezeDates or freezeCredits
    today = datetime(2026, 12, 10, tzinfo=UTC).date()
    yesterday_str = "2026-12-09"
    assert daily_bonus_service._compute_next_streak(
        {"currentStreak": 4, "lastClaimDateStr": "2026-12-09", "freezeCredits": 0},
        today,
        yesterday_str,
        set(),
    ) == (5, 0)
    assert daily_bonus_service._compute_next_streak(
        {"currentStreak": 4, "lastClaimDateStr": "2026-12-07", "freezeCredits": 0},
        today,
        yesterday_str,
        set(),
    ) == (1, 0)
    assert daily_bonus_service._compute_next_streak(
        {"currentStreak": 4, "lastClaimDateStr": "2026-12-07", "freezeCredits": 0},
        today,
        yesterday_str,
        {"2026-12-08", "2026-12-09"},
    ) == (5, 0)
    assert daily_bonus_service._compute_next_streak(
        {"currentStreak": 4, "lastClaimDateStr": "2026-12-08", "freezeCredits": 2},
        today,
        yesterday_str,
        set(),
    ) == (5, 1)


@pytest.mark.asyncio
async def test_daily_bonus_double_claim_blocked(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        daily_bonus_service,
        "get_or_create_daily_bonus_config",
        AsyncMock(
            return_value={
                "isEnabled": True,
                "timezone": "Asia/Dhaka",
                "maxStreakDay": 7,
                "capBehavior": "stay_at_max",
                "dayRewards": [1, 2, 3, 4, 5, 6, 7],
                "globalFreezeDates": [],
            }
        ),
    )

    fake_claim_col = MagicMock()
    fake_claim_col.find_one = AsyncMock(return_value={"_id": ObjectId(), "claimDateStr": "2026-12-10"})
    monkeypatch.setattr(
        daily_bonus_service.DailyBonusClaim,
        "get_pymongo_collection",
        staticmethod(lambda: fake_claim_col),
    )
    monkeypatch.setattr(
        daily_bonus_service,
        "run_in_transaction",
        AsyncMock(side_effect=_fake_tx),
    )

    with pytest.raises(ApiError, match="already claimed today"):
        await daily_bonus_service.claim_daily_bonus(
            {"authId": str(ObjectId()), "userId": str(ObjectId()), "role": "USER"},
            "dev-1234",
            "1.2.3.4",
            now_utc=datetime(2026, 12, 10, 10, 0, tzinfo=UTC),
        )


def test_giveaway_validation_single_entry_and_dates() -> None:
    now = datetime.now(UTC)
    parsed = GiveawayValidation.create_giveaway.model_validate(
        {
            "body": {
                "title": "Single Entry Epic Pack",
                "prizeSummary": "1000 Coins",
                "entryPriceSparks": 10,
                "maxEntriesPerUser": 1,
                "maxEntriesPerRequest": 50,
                "startAt": now.isoformat(),
                "endAt": (now + timedelta(days=2)).isoformat(),
            }
        }
    )
    assert parsed.body.maxEntriesPerUser == 1
    assert parsed.body.maxEntriesPerRequest == 1
    assert parsed.body.entryPriceCoins == 1

    # Non-multiple of 10 Sparks in sparks_and_coin mode is rejected
    with pytest.raises(ValidationError):
        GiveawayValidation.create_giveaway.model_validate(
            {
                "body": {
                    "title": "Bad Sparks Price",
                    "prizeSummary": "Prize",
                    "entryPriceSparks": 5,
                    "startAt": now.isoformat(),
                    "endAt": (now + timedelta(days=2)).isoformat(),
                }
            }
        )

    # COIN-only giveaway zeroes Sparks price and requires entryPriceCoins >= 1
    coin_only = GiveawayValidation.create_giveaway.model_validate(
        {
            "body": {
                "title": "VIP COIN Giveaway",
                "prizeSummary": "5000 Coins",
                "currencyMode": "coin_only",
                "entryPriceCoins": 2,
                "startAt": now.isoformat(),
                "endAt": (now + timedelta(days=2)).isoformat(),
            }
        }
    )
    assert coin_only.body.currencyMode == "coin_only"
    assert coin_only.body.entryPriceCoins == 2
    assert coin_only.body.entryPriceSparks == 0

    with pytest.raises(ValidationError):
        GiveawayValidation.create_giveaway.model_validate(
            {
                "body": {
                    "title": "Bad Window",
                    "prizeSummary": "Prize",
                    "startAt": now.isoformat(),
                    "endAt": (now - timedelta(hours=1)).isoformat(),
                }
            }
        )


@pytest.mark.asyncio
async def test_giveaway_cutoff_and_single_entry_enforcement(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    auth_oid = ObjectId()
    user_oid = ObjectId()
    gid = ObjectId()
    now = datetime.now(UTC)

    entry_col = MagicMock()
    entry_col.find_one = AsyncMock(return_value=None)
    monkeypatch.setattr(
        giveaway_entry_service.GiveawayEntry,
        "get_pymongo_collection",
        staticmethod(lambda: entry_col),
    )
    monkeypatch.setattr(
        giveaway_entry_service,
        "run_in_transaction",
        AsyncMock(side_effect=_fake_tx),
    )

    # 1. Server cutoff test: endAt passed 1 second ago -> rejected
    g_col = MagicMock()
    g_col.find_one = AsyncMock(
        return_value={
            "_id": gid,
            "status": "active",
            "startAt": now - timedelta(days=1),
            "endAt": now - timedelta(seconds=1),
        }
    )
    monkeypatch.setattr(
        giveaway_entry_service.Giveaway,
        "get_pymongo_collection",
        staticmethod(lambda: g_col),
    )
    with pytest.raises(ApiError, match="closed"):
        await giveaway_entry_service.enter_giveaway(
            {"authId": str(auth_oid), "userId": str(user_oid), "role": "USER"},
            str(gid),
            {"entryCount": 1, "idempotencyKey": "idem-12345678"},
            "1.1.1.1",
            "ua",
        )

    # 2. Single-entry cap test: user already has 1 entry -> rejected
    g_col.find_one = AsyncMock(
        return_value={
            "_id": gid,
            "status": "active",
            "startAt": now - timedelta(hours=1),
            "endAt": now + timedelta(hours=1),
            "maxEntriesPerUser": 1,
            "maxEntriesPerRequest": 1,
            "entryPriceSparks": 1,
        }
    )
    auth_col = MagicMock()
    auth_col.find_one = AsyncMock(
        return_value={"_id": auth_oid, "isActive": True, "isBlocked": False, "isDeleted": False}
    )
    monkeypatch.setattr(
        giveaway_entry_service.Auth,
        "get_pymongo_collection",
        staticmethod(lambda: auth_col),
    )
    cursor = MagicMock()
    cursor.to_list = AsyncMock(return_value=[{"entryCount": 1}])
    entry_col.find = MagicMock(return_value=cursor)

    with pytest.raises(ApiError, match="1 entry per user"):
        await giveaway_entry_service.enter_giveaway(
            {"authId": str(auth_oid), "userId": str(user_oid), "role": "USER"},
            str(gid),
            {"entryCount": 1, "idempotencyKey": "idem-87654321"},
            "1.1.1.1",
            "ua",
        )


def test_weighted_csprng_ticket_selection() -> None:
    pool = [
        {"_id": ObjectId(), "authId": ObjectId(), "userId": ObjectId(), "ticketStart": 1, "ticketEnd": 3, "entryCount": 3},
        {"_id": ObjectId(), "authId": ObjectId(), "userId": ObjectId(), "ticketStart": 4, "ticketEnd": 5, "entryCount": 2},
    ]
    for _ in range(25):
        chosen, ticket = giveaway_draw_service._pick_weighted_entry(pool)
        assert int(chosen["ticketStart"]) <= ticket <= int(chosen["ticketEnd"])


@pytest.mark.asyncio
async def test_draw_zero_entries_fails_gracefully(monkeypatch: pytest.MonkeyPatch) -> None:
    gid = ObjectId()
    g_col = MagicMock()
    g_col.find_one = AsyncMock(
        return_value={"_id": gid, "status": "ended", "endAt": datetime.now(UTC) - timedelta(minutes=1)}
    )
    w_col = MagicMock()
    w_cursor = MagicMock()
    w_cursor.to_list = AsyncMock(return_value=[])
    w_col.find = MagicMock(return_value=w_cursor)

    monkeypatch.setattr(
        giveaway_draw_service.Giveaway, "get_pymongo_collection", staticmethod(lambda: g_col)
    )
    monkeypatch.setattr(
        giveaway_draw_service.GiveawayWinner, "get_pymongo_collection", staticmethod(lambda: w_col)
    )
    monkeypatch.setattr(
        giveaway_draw_service, "_load_eligible_tickets", AsyncMock(return_value=([], 0, 0, ""))
    )
    monkeypatch.setattr(
        giveaway_draw_service, "run_in_transaction", AsyncMock(side_effect=_fake_tx)
    )

    with pytest.raises(ApiError, match="No eligible entries"):
        await giveaway_draw_service.draw_giveaway_winners(
            {"authId": str(ObjectId()), "userId": str(ObjectId()), "role": "ADMIN"},
            str(gid),
        )


@pytest.mark.asyncio
async def test_referral_blocks_self_and_ring(monkeypatch: pytest.MonkeyPatch) -> None:
    user_a = ObjectId()
    user_b = ObjectId()
    monkeypatch.setattr(
        referral_service,
        "get_or_create_referral_config",
        AsyncMock(return_value={"isEnabled": True, "referrerRewardSparks": 5, "inviteeRewardSparks": 2}),
    )

    auth_col = MagicMock()
    auth_col.find_one = AsyncMock(return_value={"_id": user_a, "referredByAuthId": None})
    monkeypatch.setattr(
        referral_service.Auth, "get_pymongo_collection", staticmethod(lambda: auth_col)
    )

    with pytest.raises(ApiError, match="own referral code"):
        await referral_service.register_referral_on_signup(
            invitee_auth_oid=user_a,
            referral_code="CODEAAAA",
            canonical_email="a@gmail.com",
            device_id="dev-a",
            ip_address="1.1.1.1",
            user_agent="ua",
        )

    auth_col.find_one = AsyncMock(return_value={"_id": user_b, "referredByAuthId": user_a})
    with pytest.raises(ApiError, match="Mutual referral loops"):
        await referral_service.register_referral_on_signup(
            invitee_auth_oid=user_a,
            referral_code="CODEBBBB",
            canonical_email="a@gmail.com",
            device_id="dev-a",
            ip_address="1.1.1.1",
            user_agent="ua",
        )


@pytest.mark.asyncio
async def test_giveaway_idempotency_replay_returns_existing_without_recharging(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    auth_oid = ObjectId()
    user_oid = ObjectId()
    gid = ObjectId()
    existing_entry = {
        "_id": ObjectId(),
        "giveawayId": gid,
        "authId": auth_oid,
        "entryCount": 2,
        "pricePerEntrySnapshot": 5,
        "totalCostSparks": 10,
        "idempotencyKey": "idem-replay-1234",
    }

    entry_col = MagicMock()
    entry_col.find_one = AsyncMock(return_value=existing_entry)
    wallet_col = MagicMock()
    wallet_col.find_one = AsyncMock(return_value={"coinBalance": 3, "sparksBalance": 40})

    monkeypatch.setattr(
        giveaway_entry_service.GiveawayEntry,
        "get_pymongo_collection",
        staticmethod(lambda: entry_col),
    )
    monkeypatch.setattr(
        giveaway_entry_service.Wallet,
        "get_pymongo_collection",
        staticmethod(lambda: wallet_col),
    )
    ledger_mock = AsyncMock()
    monkeypatch.setattr(
        giveaway_entry_service, "apply_wallet_ledger_mutation", ledger_mock
    )
    monkeypatch.setattr(
        giveaway_entry_service, "run_in_transaction", AsyncMock(side_effect=_fake_tx)
    )

    res = await giveaway_entry_service.enter_giveaway(
        {"authId": str(auth_oid), "userId": str(user_oid), "role": "USER"},
        str(gid),
        {"entryCount": 2, "idempotencyKey": "idem-replay-1234"},
        "1.1.1.1",
        "ua",
    )
    assert res["replayed"] is True
    assert res["coinBalance"] == 3
    assert res["sparksBalance"] == 40
    assert ledger_mock.await_count == 0


@pytest.mark.asyncio
async def test_cancel_giveaway_issues_refund_per_entry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    gid = ObjectId()
    admin_oid = ObjectId()
    entry_a = {
        "_id": ObjectId(),
        "authId": ObjectId(),
        "userId": ObjectId(),
        "totalCostSparks": 15,
    }
    entry_b = {
        "_id": ObjectId(),
        "authId": ObjectId(),
        "userId": ObjectId(),
        "totalCostSparks": 0,
    }

    g_col = MagicMock()
    g_col.find_one = AsyncMock(
        return_value={"_id": gid, "title": "Epic Squad", "status": "active"}
    )
    g_col.find_one_and_update = AsyncMock(
        return_value={"_id": gid, "title": "Epic Squad", "status": "cancelled"}
    )
    entry_col = MagicMock()
    entry_cursor = MagicMock()
    entry_cursor.to_list = AsyncMock(return_value=[entry_a, entry_b])
    entry_col.find = MagicMock(return_value=entry_cursor)
    entry_col.update_one = AsyncMock()

    ledger_calls: list[dict[str, object]] = []

    async def _fake_ledger(**kwargs: object) -> tuple[dict[str, object], dict[str, object]]:
        ledger_calls.append(kwargs)
        return ({"_id": ObjectId(), "balanceAfter": 15}, {})

    monkeypatch.setattr(
        giveaway_service.Giveaway, "get_pymongo_collection", staticmethod(lambda: g_col)
    )
    monkeypatch.setattr(
        giveaway_service.GiveawayEntry,
        "get_pymongo_collection",
        staticmethod(lambda: entry_col),
    )
    monkeypatch.setattr(
        giveaway_service, "apply_wallet_ledger_mutation", _fake_ledger
    )
    monkeypatch.setattr(
        giveaway_service, "_write_giveaway_audit", AsyncMock()
    )
    monkeypatch.setattr(
        giveaway_service, "run_in_transaction", AsyncMock(side_effect=_fake_tx)
    )
    monkeypatch.setattr(
        giveaway_service, "fire_and_forget", lambda coro: coro.close()
    )

    res = await giveaway_service.cancel_giveaway_and_refund(
        {"authId": str(admin_oid), "userId": str(ObjectId()), "role": "ADMIN"},
        str(gid),
        {"reason": "Cancelled due to schedule change"},
    )
    assert res["refundedEntries"] == 1
    assert res["totalRefundedSparks"] == 15
    assert len(ledger_calls) == 1
    assert ledger_calls[0]["ledger_type"] == "GIVEAWAY_REFUND"
    assert ledger_calls[0]["amount"] == 15


@pytest.mark.asyncio
async def test_sync_user_winner_badge_sets_trophy_emoji_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    auth_oid = ObjectId()
    gid = ObjectId()

    w_col = MagicMock()
    w_cursor = MagicMock()
    w_cursor.to_list = AsyncMock(
        return_value=[{"giveawayId": gid, "createdAt": datetime.now(UTC)}]
    )
    w_col.find = MagicMock(return_value=w_cursor)

    captured_update: dict[str, object] = {}

    async def _fake_update(filt: object, upd: dict[str, object], **kwargs: object) -> dict[str, object]:
        captured_update.update(upd)
        return {"_id": ObjectId(), "authId": auth_oid, "winnerBadge": "🏆"}

    u_col = MagicMock()
    u_col.find_one_and_update = AsyncMock(side_effect=_fake_update)

    sync_mock = AsyncMock()
    monkeypatch.setattr(
        giveaway_draw_service.GiveawayWinner,
        "get_pymongo_collection",
        staticmethod(lambda: w_col),
    )
    monkeypatch.setattr(
        giveaway_draw_service.User,
        "get_pymongo_collection",
        staticmethod(lambda: u_col),
    )
    monkeypatch.setattr(giveaway_draw_service, "sync_author_profile_change", sync_mock)

    await giveaway_draw_service.sync_user_winner_badge(auth_oid)
    assert captured_update["$set"]["winnerBadge"] == "🏆"
    assert sync_mock.await_count == 1


@pytest.mark.asyncio
async def test_broadcast_giveaway_launch_is_idempotent_and_batched(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    gid = ObjectId()
    auth_a = ObjectId()
    auth_b = ObjectId()
    user_a = ObjectId()
    user_b = ObjectId()

    g_col = MagicMock()
    g_col.find_one_and_update = AsyncMock(
        side_effect=[
            {
                "_id": gid,
                "title": "Epic Messi Pack",
                "prizeSummary": "1000 Coins",
                "entryPriceSparks": 2,
                "status": "active",
            },
            None,
        ]
    )
    monkeypatch.setattr(
        giveaway_notification_service.Giveaway,
        "get_pymongo_collection",
        staticmethod(lambda: g_col),
    )

    class _AsyncCursor:
        def __init__(self, docs: list[dict[str, object]]) -> None:
            self._docs = iter(docs)

        def __aiter__(self) -> "_AsyncCursor":
            return self

        async def __anext__(self) -> dict[str, object]:
            try:
                return next(self._docs)
            except StopIteration as exc:
                raise StopAsyncIteration from exc

    auth_col = MagicMock()
    auth_col.find = MagicMock(
        return_value=_AsyncCursor([{"_id": auth_a}, {"_id": auth_b}])
    )
    monkeypatch.setattr(
        giveaway_notification_service.Auth,
        "get_pymongo_collection",
        staticmethod(lambda: auth_col),
    )
    monkeypatch.setattr(
        giveaway_notification_service,
        "resolve_profile_user_ids",
        AsyncMock(return_value={str(auth_a): str(user_a), str(auth_b): str(user_b)}),
    )
    batch_mock = AsyncMock(return_value=2)
    monkeypatch.setattr(
        giveaway_notification_service, "post_notification_batch", batch_mock
    )
    sio_mock = AsyncMock()
    monkeypatch.setattr(giveaway_notification_service.sio, "emit", sio_mock)

    sent_first = await giveaway_notification_service.broadcast_giveaway_launch(gid)
    sent_duplicate = await giveaway_notification_service.broadcast_giveaway_launch(gid)

    assert sent_first == 2
    assert sent_duplicate == 0
    assert sio_mock.await_count == 1
    assert batch_mock.await_count == 1
    kwargs = batch_mock.await_args.kwargs
    assert kwargs["recipient_user_ids"] == [str(user_a), str(user_b)]
    assert "Epic Messi Pack" in kwargs["title"]
    assert kwargs["data"]["action"] == "giveaway_live"
    assert kwargs["data"]["giveawayId"] == str(gid)


@pytest.mark.asyncio
async def test_giveaway_publish_and_lifecycle_trigger_launch_broadcast(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    gid = ObjectId()
    admin_oid = ObjectId()
    now = datetime.now(UTC)

    g_col = MagicMock()
    g_col.insert_one = AsyncMock(return_value=MagicMock(inserted_id=gid))
    g_col.find_one = AsyncMock(
        return_value={
            "_id": gid,
            "title": "Weekend Cup",
            "status": "draft",
            "startAt": now - timedelta(minutes=5),
            "endAt": now + timedelta(days=1),
        }
    )
    g_col.find_one_and_update = AsyncMock(
        return_value={"_id": gid, "title": "Weekend Cup", "status": "active"}
    )
    monkeypatch.setattr(
        giveaway_service.Giveaway, "get_pymongo_collection", staticmethod(lambda: g_col)
    )
    monkeypatch.setattr(giveaway_service, "_write_giveaway_audit", AsyncMock())

    scheduled_coros: list[object] = []

    def _capture_fire(coro: object) -> None:
        scheduled_coros.append(coro)
        if hasattr(coro, "close"):
            coro.close()  # type: ignore[attr-defined]

    monkeypatch.setattr(giveaway_service, "fire_and_forget", _capture_fire)
    launch_mock = AsyncMock(return_value=5)
    monkeypatch.setattr(giveaway_service, "broadcast_giveaway_launch", launch_mock)

    admin_payload = {"authId": str(admin_oid), "userId": str(ObjectId()), "role": "ADMIN"}

    # Draft creation must NOT broadcast
    await giveaway_service.create_giveaway(
        admin_payload,
        {
            "title": "Draft Cup",
            "prizeSummary": "500 Coins",
            "startAt": now - timedelta(minutes=5),
            "endAt": now + timedelta(days=1),
            "publishNow": False,
        },
    )
    assert launch_mock.call_count == 0

    # Immediate active creation MUST broadcast
    await giveaway_service.create_giveaway(
        admin_payload,
        {
            "title": "Live Cup",
            "prizeSummary": "500 Coins",
            "startAt": now - timedelta(minutes=5),
            "endAt": now + timedelta(days=1),
            "publishNow": True,
        },
    )
    assert launch_mock.call_count == 1

    # Publishing a draft whose startAt <= now MUST broadcast
    await giveaway_service.publish_giveaway(admin_payload, str(gid))
    assert launch_mock.call_count == 2

    # Scheduled -> active transition via sync_giveaway_lifecycle_statuses MUST dispatch pending
    entry_g_col = MagicMock()
    entry_g_col.update_many = AsyncMock(
        side_effect=[MagicMock(modified_count=1), MagicMock(modified_count=0)]
    )
    monkeypatch.setattr(
        giveaway_entry_service.Giveaway,
        "get_pymongo_collection",
        staticmethod(lambda: entry_g_col),
    )
    pending_mock = AsyncMock(return_value=3)
    monkeypatch.setattr(
        giveaway_entry_service,
        "dispatch_pending_giveaway_launch_notifications",
        pending_mock,
    )
    monkeypatch.setattr(giveaway_entry_service, "fire_and_forget", _capture_fire)

    await giveaway_entry_service.sync_giveaway_lifecycle_statuses()
    assert pending_mock.call_count == 1


@pytest.mark.asyncio
async def test_coin_only_giveaway_blocks_sparks_and_debits_coin(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    auth_oid = ObjectId()
    user_oid = ObjectId()
    gid = ObjectId()
    now = datetime.now(UTC)

    g_doc = {
        "_id": gid,
        "title": "COIN Exclusive",
        "status": "active",
        "currencyMode": "coin_only",
        "entryPriceSparks": 0,
        "entryPriceCoins": 2,
        "maxEntriesPerUser": 5,
        "maxEntriesPerRequest": 5,
        "requireVerifiedEmail": True,
        "minAccountAgeHours": 0,
        "startAt": now - timedelta(hours=1),
        "endAt": now + timedelta(hours=2),
    }

    g_col = MagicMock()
    g_col.find_one = AsyncMock(return_value=g_doc)
    g_col.find_one_and_update = AsyncMock(return_value={"nextTicketSeq": 1})

    entry_col = MagicMock()
    entry_col.find_one = AsyncMock(return_value=None)
    entry_cursor = MagicMock()
    entry_cursor.to_list = AsyncMock(return_value=[])
    entry_col.find = MagicMock(return_value=entry_cursor)
    entry_col.insert_one = AsyncMock(return_value=MagicMock(inserted_id=ObjectId()))

    auth_col = MagicMock()
    auth_col.find_one = AsyncMock(
        return_value={"_id": auth_oid, "isActive": True, "isBlocked": False, "isDeleted": False}
    )
    wallet_col = MagicMock()
    wallet_col.find_one = AsyncMock(return_value={"coinBalance": 6, "sparksBalance": 50})

    ledger_calls: list[dict[str, object]] = []

    async def _fake_ledger(**kwargs: object) -> tuple[dict[str, object], bool]:
        ledger_calls.append(kwargs)
        return ({"_id": ObjectId(), "balanceAfter": 6}, True)

    monkeypatch.setattr(
        giveaway_entry_service.Giveaway, "get_pymongo_collection", staticmethod(lambda: g_col)
    )
    monkeypatch.setattr(
        giveaway_entry_service.GiveawayEntry,
        "get_pymongo_collection",
        staticmethod(lambda: entry_col),
    )
    monkeypatch.setattr(
        giveaway_entry_service.Auth, "get_pymongo_collection", staticmethod(lambda: auth_col)
    )
    monkeypatch.setattr(
        giveaway_entry_service.Wallet, "get_pymongo_collection", staticmethod(lambda: wallet_col)
    )
    monkeypatch.setattr(
        giveaway_entry_service, "apply_wallet_ledger_mutation", _fake_ledger
    )
    monkeypatch.setattr(
        giveaway_entry_service, "run_in_transaction", AsyncMock(side_effect=_fake_tx)
    )

    with pytest.raises(ApiError, match="only accepts"):
        await giveaway_entry_service.enter_giveaway(
            {"authId": str(auth_oid), "userId": str(user_oid), "role": "USER"},
            str(gid),
            {"entryCount": 2, "payWith": "SPARKS", "idempotencyKey": "idem-coin-only-1"},
            "1.1.1.1",
            "ua",
        )

    res = await giveaway_entry_service.enter_giveaway(
        {"authId": str(auth_oid), "userId": str(user_oid), "role": "USER"},
        str(gid),
        {"entryCount": 2, "payWith": "COIN", "idempotencyKey": "idem-coin-only-2"},
        "1.1.1.1",
        "ua",
    )
    assert res["coinBalance"] == 6
    assert res["sparksBalance"] == 50
    assert len(ledger_calls) == 1
    assert ledger_calls[0]["currency"] == "COIN"
    assert ledger_calls[0]["amount"] == -4
