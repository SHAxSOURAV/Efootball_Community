"""Priority 1, 2 & 3 Notification Coverage Tests (Backend Triggers & Service Validation)."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from bson import ObjectId

from src.app.module.announcement.announcement_service import publish_announcement
from src.app.module.giveaway.giveaway_draw_service import (
    dispatch_participant_results_notifications,
    expire_overdue_winner_claims,
    send_winner_claim_reminders,
)
from src.app.module.marketplace.marketplace_escrow_service import edit_offer
from src.app.module.marketplace.marketplace_resolution_service import (
    dispute_order,
    send_escrow_deadline_reminders,
)
from src.app.module.marketplace.marketplace_review_service import upsert_lifetime_review
from src.app.module.notification.notification_service import (
    delete_notification,
    get_all_notifications,
    get_notification,
    get_unread_count,
)
from src.app.module.post.post_moderation_service import report_post
from src.app.module.referral.daily_bonus_service import send_daily_streak_reminders
from src.app.module.referral.promo_sparks_service import _clawback_events
from src.app.module.referral.referral_service import register_referral_on_signup
from src.app.module.release.release_service import (
    admin_update_release,
    create_release,
)
from src.app.module.wallet.wallet_admin_service import (
    admin_adjust_balance,
    admin_revoke_ban,
)
from src.app.module.wallet.wallet_topup_service import admin_reverse_topup
from src.error.api_error import ApiError
from src.util.base_document import utcnow


def _user_payload(role: str = "USER") -> dict[str, str]:
    return {
        "authId": str(ObjectId()),
        "userId": str(ObjectId()),
        "email": "player@example.com",
        "role": role,
        "name": "Player One",
    }


def _schedule_sink(captured: list) -> object:
    def _capture(coro):
        captured.append(coro)
        coro.close()

    return _capture


@pytest.mark.asyncio
async def test_notification_service_rejects_invalid_id_and_preserves_bool_is_read() -> None:
    user = _user_payload()
    with pytest.raises(ApiError, match="Invalid notification ID"):
        await get_notification(user, {"notificationId": "not-an-objectid"})
    with pytest.raises(ApiError, match="Invalid notification ID"):
        await delete_notification(user, {"notificationId": "bad-id"})

    mock_col = MagicMock()
    mock_col.count_documents = AsyncMock(side_effect=[1, 4])
    mock_col.distinct = AsyncMock(return_value=["payment", "marketplace", "payment"])
    captured_queries: list[dict] = []

    class FakeQB:
        def __init__(self, _model, base_filter, query):
            captured_queries.append({"base": dict(base_filter), "query": dict(query)})

        def search(self, _fields):
            return self

        def filter(self):
            return self

        def sort(self):
            return self

        def paginate(self):
            return self

        def fields(self):
            return self

        async def execute(self):
            return []

        async def count_total(self):
            return {"page": 1, "limit": 20, "total": 0, "totalPage": 1}

    with (
        patch("src.app.module.notification.notification_service.QueryBuilder", FakeQB),
        patch(
            "src.app.module.notification.notification_service.Notification.get_pymongo_collection",
            return_value=mock_col,
        ),
    ):
        feed_res = await get_all_notifications(user, {"isRead": "false", "type": "wallet", "page": "1"})

    assert captured_queries[0]["base"]["isRead"] is False
    assert "isRead" not in captured_queries[0]["query"]
    assert "type" not in captured_queries[0]["query"]
    assert feed_res["meta"]["availableTypes"] == ["marketplace", "payment"]
    assert feed_res["meta"]["total"] == 0
    assert feed_res["meta"]["unreadCount"] == 1

    count_col = MagicMock()
    count_col.count_documents = AsyncMock(side_effect=[0, 3])
    with patch(
        "src.app.module.notification.notification_service.Notification.get_pymongo_collection",
        return_value=count_col,
    ):
        counts = await get_unread_count(user)
    assert counts == {"unreadCount": 0, "totalCount": 3}


@pytest.mark.asyncio
async def test_release_create_and_activate_schedule_broadcast() -> None:
    admin = _user_payload("SUPER_ADMIN")
    fake_col = MagicMock()
    fake_col.find_one = AsyncMock(
        side_effect=[
            {"_id": ObjectId(), "platform": "android", "versionName": "2.0.0", "versionCode": 20, "isActive": False},
            {"_id": ObjectId(), "platform": "android", "versionName": "2.0.0", "versionCode": 20, "isActive": True},
        ]
    )
    fake_col.update_one = AsyncMock()

    class FakeRelease:
        get_pymongo_collection = staticmethod(lambda: fake_col)

        def __init__(self, **_kwargs):
            self.id = ObjectId()

        async def insert(self):
            return self

        def model_dump(self, by_alias: bool = True):
            return {"_id": self.id, "platform": "android", "isActive": True}

    with (
        patch("src.app.module.release.release_service.AppRelease", FakeRelease),
        patch("src.app.module.release.release_service.is_s3_configured", return_value=False),
        patch("src.app.module.release.release_service.build_public_object_url", return_value="https://cdn.example.com/app.apk"),
        patch("src.app.module.release.release_service.invalidate_release_cache", new=AsyncMock()),
        patch("src.app.module.release.release_service._write_release_audit", new=AsyncMock()),
        patch("src.app.module.release.release_service._schedule_release_broadcast") as mock_bcast,
        patch("src.app.module.release.release_service.fire_and_forget", side_effect=_schedule_sink([])),
    ):
        await create_release(
            admin,
            {
                "platform": "android",
                "versionName": "2.0.0",
                "versionCode": 20,
                "objectKey": "releases/android/app-v2.0.0.apk",
                "sha256": "a" * 64,
                "fileSize": 1024000,
                "changelog": "Fast fixes",
                "forceUpdate": True,
                "isActive": True,
            },
        )
        assert mock_bcast.call_count == 1

        await admin_update_release(admin, str(ObjectId()), {"isActive": True})
        assert mock_bcast.call_count == 2


@pytest.mark.asyncio
async def test_announcement_publish_schedules_push_broadcast() -> None:
    admin = _user_payload("SUPER_ADMIN")
    ann_id = ObjectId()
    fake_ann = SimpleNamespace(
        id=ann_id,
        title="Maintenance Window",
        content="Short server maintenance tonight.",
        content_hash="abc",
        version=1,
        published_at=None,
        publish_at=utcnow() - timedelta(minutes=1),
        audience=SimpleNamespace(value="all"),
        priority=SimpleNamespace(value="high"),
        status=SimpleNamespace(value="draft"),
        isDeleted=False,
    )
    ann_col = MagicMock()
    ann_col.update_one = AsyncMock()

    with (
        patch("src.app.module.announcement.announcement_service.Announcement.get", new=AsyncMock(return_value=fake_ann)),
        patch("src.app.module.announcement.announcement_service.Announcement.get_pymongo_collection", return_value=ann_col),
        patch("src.app.module.announcement.announcement_service.load_targets_map", new=AsyncMock(return_value={})),
        patch("src.app.module.announcement.announcement_service.estimate_audience_count", new=AsyncMock(return_value=12)),
        patch("src.app.module.announcement.announcement_service._ensure_version_snapshot", new=AsyncMock()),
        patch("src.app.module.announcement.announcement_service.bump_announcement_cache_epoch", new=AsyncMock()),
        patch("src.app.module.announcement.announcement_service._emit_live_announcement_update", return_value=AsyncMock()()),
        patch("src.app.module.announcement.announcement_service._schedule_announcement_broadcast") as mock_ann_bcast,
        patch("src.app.module.announcement.announcement_service._write_audit", new=AsyncMock()),
        patch("src.app.module.announcement.announcement_service.get_admin_announcement_detail", new=AsyncMock(return_value={"_id": str(ann_id)})),
        patch("src.app.module.announcement.announcement_service.fire_and_forget", side_effect=_schedule_sink([])),
    ):
        await publish_announcement(admin, str(ann_id))
        mock_ann_bcast.assert_called_once()
        assert mock_ann_bcast.call_args.kwargs["announcement_id"] == str(ann_id)


@pytest.mark.asyncio
async def test_wallet_admin_topup_reversal_and_promo_clawback_notify() -> None:
    admin = _user_payload("SUPER_ADMIN")
    target_auth = ObjectId()
    target_user = ObjectId()
    fired: list = []

    async def fake_tx(fn):
        return await fn(None)

    with (
        patch("src.app.module.wallet.wallet_admin_service._resolve_profile", new=AsyncMock(return_value={"_id": target_user, "email": "u@e.com"})),
        patch(
            "src.app.module.wallet.wallet_admin_service.apply_wallet_ledger_mutation",
            new=AsyncMock(return_value=({"_id": ObjectId(), "balanceAfter": 150}, True)),
        ),
        patch("src.app.module.wallet.wallet_admin_service._write_coin_audit", new=AsyncMock()),
        patch("src.app.module.wallet.wallet_admin_service._run_in_transaction", side_effect=fake_tx),
        patch("src.app.module.wallet.wallet_admin_service.post_notification", return_value=AsyncMock()()) as mock_notif,
        patch("src.app.module.wallet.wallet_admin_service.fire_and_forget", side_effect=_schedule_sink(fired)),
    ):
        await admin_adjust_balance(
            admin,
            {
                "targetAuthId": str(target_auth),
                "currency": "COIN",
                "amount": 50,
                "note": "Bonus",
                "idempotencyKey": "idem-adj-1",
                "unfreezeWallet": False,
            },
        )
        mock_notif.assert_called_once()
        assert mock_notif.call_args.kwargs["data"]["action"] == "admin_adjustment"

    ban_col = MagicMock()
    ban_col.find_one_and_update = AsyncMock(return_value={"_id": ObjectId(), "authId": target_auth, "userId": target_user})
    with (
        patch("src.app.module.wallet.wallet_admin_service.CoinBan.get_pymongo_collection", return_value=ban_col),
        patch("src.app.module.wallet.wallet_admin_service._write_coin_audit", new=AsyncMock()),
        patch("src.app.module.wallet.wallet_admin_service.post_notification", return_value=AsyncMock()()) as mock_unban_notif,
        patch("src.app.module.wallet.wallet_admin_service.fire_and_forget", side_effect=_schedule_sink(fired)),
    ):
        await admin_revoke_ban(admin, str(ObjectId()), {"revokeNote": "Cleared"})
        mock_unban_notif.assert_called_once()
        assert mock_unban_notif.call_args.kwargs["data"]["action"] == "coin_unban"

    req_col = MagicMock()
    req_col.find_one_and_update = AsyncMock(
        return_value={"_id": ObjectId(), "authId": target_auth, "userId": target_user, "approvedCoins": 100}
    )
    with (
        patch("src.app.module.wallet.wallet_topup_service.TopUpRequest.get_pymongo_collection", return_value=req_col),
        patch(
            "src.app.module.wallet.wallet_topup_service.apply_wallet_ledger_mutation",
            new=AsyncMock(return_value=({"_id": ObjectId(), "balanceAfter": -40}, True)),
        ),
        patch("src.app.module.wallet.wallet_topup_service._write_coin_audit", new=AsyncMock()),
        patch("src.app.module.wallet.wallet_topup_service._run_in_transaction", side_effect=fake_tx),
        patch("src.app.module.wallet.wallet_topup_service.post_notification", return_value=AsyncMock()()) as mock_rev_notif,
        patch("src.app.module.wallet.wallet_topup_service.fire_and_forget", side_effect=_schedule_sink(fired)),
    ):
        await admin_reverse_topup(admin, str(ObjectId()), {"adminNote": "Chargeback", "freezeWalletOnShortfall": True})
        mock_rev_notif.assert_called_once()
        assert mock_rev_notif.call_args.kwargs["data"]["walletFrozen"] == "true"

    ev_col = MagicMock()
    ev_col.find_one_and_update = AsyncMock(return_value={"_id": ObjectId(), "status": "clawed_back"})
    ev = {
        "_id": ObjectId(),
        "postId": ObjectId(),
        "actorAuthId": target_auth,
        "targetAuthorAuthId": ObjectId(),
        "actorUserId": target_user,
        "authorUserId": ObjectId(),
        "actorRewardSparks": 10,
        "authorRewardSparks": 0,
    }
    with (
        patch("src.app.module.referral.promo_sparks_service.PromoRewardEvent.get_pymongo_collection", return_value=ev_col),
        patch("src.app.module.referral.promo_sparks_service.User.get_pymongo_collection", return_value=MagicMock()),
        patch(
            "src.app.module.referral.promo_sparks_service.apply_wallet_ledger_mutation",
            new=AsyncMock(return_value=({"_id": ObjectId(), "balanceAfter": -5}, True)),
        ),
        patch("src.app.module.referral.promo_sparks_service.run_in_transaction", side_effect=fake_tx),
        patch("src.app.module.referral.promo_sparks_service.post_notification", return_value=AsyncMock()()) as mock_promo_notif,
        patch("src.app.module.referral.promo_sparks_service.fire_and_forget", side_effect=_schedule_sink(fired)),
    ):
        await _clawback_events([ev], "Post deleted")
        mock_promo_notif.assert_called_once()
        assert mock_promo_notif.call_args.kwargs["data"]["walletFrozen"] == "true"


@pytest.mark.asyncio
async def test_marketplace_offer_edit_dispute_warning_and_review_notifications() -> None:
    seller = _user_payload()
    buyer_auth = ObjectId()
    seller_auth = ObjectId(seller["authId"])
    thread_id = ObjectId()
    listing_id = ObjectId()
    offer_id = ObjectId()
    order_id = ObjectId()

    offer_col = MagicMock()
    offer_col.find_one_and_update = AsyncMock(
        return_value={"_id": offer_id, "threadId": thread_id, "amountCoins": 250, "version": 2}
    )
    thread_col = MagicMock()
    thread_col.find_one = AsyncMock(
        return_value={"_id": thread_id, "buyerAuthId": buyer_auth, "sellerAuthId": seller_auth, "listingTitle": "Neymar 10"}
    )
    user_col = MagicMock()
    user_col.find_one = AsyncMock(return_value={"name": "SellerPro"})

    with (
        patch("src.app.module.marketplace.marketplace_escrow_service.MarketplaceOffer.get_pymongo_collection", return_value=offer_col),
        patch("src.app.module.marketplace.marketplace_escrow_service.MarketplaceThread.get_pymongo_collection", return_value=thread_col),
        patch("src.app.module.marketplace.marketplace_escrow_service.User.get_pymongo_collection", return_value=user_col),
        patch("src.app.module.marketplace.marketplace_escrow_service.append_system_message", new=AsyncMock()),
        patch("src.app.module.marketplace.marketplace_escrow_service.notify_marketplace_users", return_value=AsyncMock()()) as mock_mkt,
        patch("src.app.module.marketplace.marketplace_escrow_service.fire_and_forget", side_effect=_schedule_sink([])),
    ):
        await edit_offer(seller, str(offer_id), {"amountCoins": 250})
        mock_mkt.assert_called_once()
        assert mock_mkt.call_args.args[0] == [str(buyer_auth)]

    order_col = MagicMock()
    order_col.find_one_and_update = AsyncMock(
        return_value={
            "_id": order_id,
            "threadId": thread_id,
            "listingId": listing_id,
            "buyerAuthId": buyer_auth,
            "sellerAuthId": seller_auth,
            "status": "DISPUTED",
            "amountCoins": 250,
        }
    )
    buyer = {**seller, "authId": str(buyer_auth)}
    with (
        patch("src.app.module.marketplace.marketplace_resolution_service.MarketplaceOrder.get_pymongo_collection", return_value=order_col),
        patch("src.app.module.marketplace.marketplace_resolution_service.MarketplaceThread.get_pymongo_collection", return_value=thread_col),
        patch("src.app.module.marketplace.marketplace_resolution_service.User.get_pymongo_collection", return_value=user_col),
        patch("src.app.module.marketplace.marketplace_resolution_service.escalate_thread_to_admin", new=AsyncMock(side_effect=lambda t, *_a, **_kw: t)),
        patch("src.app.module.marketplace.marketplace_resolution_service.append_system_message", new=AsyncMock()),
        patch("src.app.module.marketplace.marketplace_resolution_service.emit_order_update", new=AsyncMock()),
        patch("src.app.module.marketplace.marketplace_resolution_service.notify_marketplace_users", return_value=AsyncMock()()) as mock_dispute_mkt,
        patch("src.app.module.marketplace.marketplace_resolution_service.post_notification", return_value=AsyncMock()()) as mock_admin_alert,
        patch("src.app.module.marketplace.marketplace_resolution_service.fire_and_forget", side_effect=_schedule_sink([])),
    ):
        await dispute_order(buyer, str(order_id), "Wrong credentials provided")
        mock_dispute_mkt.assert_called_once()
        assert mock_dispute_mkt.call_args.args[0] == [str(seller_auth)]
        mock_admin_alert.assert_called_once()
        assert mock_admin_alert.call_args.kwargs["to_id"] is None
        assert mock_admin_alert.call_args.kwargs["data"]["type"] == "marketplace_dispute"

    warn_cursor = MagicMock()
    warn_cursor.limit = MagicMock(return_value=warn_cursor)
    warn_cursor.to_list = AsyncMock(return_value=[{"_id": order_id}])
    warn_col = MagicMock()
    warn_col.find = MagicMock(return_value=warn_cursor)
    warn_col.find_one_and_update = AsyncMock(
        return_value={"_id": order_id, "threadId": thread_id, "buyerAuthId": buyer_auth, "amountCoins": 250}
    )
    with (
        patch("src.app.module.marketplace.marketplace_resolution_service.MarketplaceOrder.get_pymongo_collection", return_value=warn_col),
        patch("src.app.module.marketplace.marketplace_resolution_service.MarketplaceThread.get_pymongo_collection", return_value=thread_col),
        patch("src.app.module.marketplace.marketplace_resolution_service.notify_marketplace_users", return_value=AsyncMock()()) as mock_warn,
        patch("src.app.module.marketplace.marketplace_resolution_service.fire_and_forget", side_effect=_schedule_sink([])),
    ):
        assert await send_escrow_deadline_reminders() == 1
        mock_warn.assert_called_once()

    rev_order_col = MagicMock()
    rev_order_col.find_one = AsyncMock(
        return_value={"_id": ObjectId(), "buyerAuthId": buyer_auth, "sellerAuthId": seller_auth}
    )
    rev_col = MagicMock()
    rev_col.find_one = AsyncMock(return_value=None)

    class FakeReview:
        get_pymongo_collection = staticmethod(lambda: rev_col)

        def __init__(self, **kw):
            self._kw = kw

        async def insert(self):
            return self

        def model_dump(self, by_alias: bool = True):
            return {"_id": ObjectId(), **self._kw}

    with (
        patch("src.app.module.marketplace.marketplace_review_service.MarketplaceOrder.get_pymongo_collection", return_value=rev_order_col),
        patch("src.app.module.marketplace.marketplace_review_service.MarketplaceReview", FakeReview),
        patch("src.app.module.marketplace.marketplace_review_service.refresh_seller_trust_scores", new=AsyncMock()),
        patch("src.app.module.marketplace.marketplace_review_service._notify_review_received", return_value=AsyncMock()()) as mock_rev_notif,
        patch("src.app.module.marketplace.marketplace_review_service.fire_and_forget", side_effect=_schedule_sink([])),
    ):
        await upsert_lifetime_review(buyer, str(seller_auth), {"rating": 5, "comment": "Smooth trade"})
        mock_rev_notif.assert_called_once()
        assert mock_rev_notif.call_args.kwargs["rating"] == 5


@pytest.mark.asyncio
async def test_giveaway_results_reminders_forfeits_and_daily_streak_reminders() -> None:
    gid = ObjectId()
    wid = ObjectId()
    uid = ObjectId()

    async def fake_entries_iter():
        yield {"userId": uid}

    entry_cursor = MagicMock()
    entry_cursor.batch_size = MagicMock(return_value=fake_entries_iter())
    entry_col = MagicMock()
    entry_col.find = MagicMock(return_value=entry_cursor)

    g_col = MagicMock()
    g_col.find_one = AsyncMock(return_value={"title": "Iconic Cup"})

    w_cursor = MagicMock()
    w_cursor.limit = MagicMock(return_value=w_cursor)
    w_cursor.to_list = AsyncMock(return_value=[{"_id": wid}])
    w_col = MagicMock()
    w_col.find = MagicMock(side_effect=[SimpleNamespace(to_list=AsyncMock(return_value=[])), w_cursor, w_cursor])
    w_col.find_one_and_update = AsyncMock(
        return_value={"_id": wid, "giveawayId": gid, "winnerUserId": uid}
    )

    with (
        patch("src.app.module.giveaway.giveaway_draw_service.Giveaway.get_pymongo_collection", return_value=g_col),
        patch("src.app.module.giveaway.giveaway_draw_service.GiveawayWinner.get_pymongo_collection", return_value=w_col),
        patch("src.app.module.giveaway.giveaway_draw_service.GiveawayEntry.get_pymongo_collection", return_value=entry_col),
        patch("src.app.module.giveaway.giveaway_draw_service.post_notification_batch", new=AsyncMock(return_value=1)) as mock_batch,
        patch("src.app.module.giveaway.giveaway_draw_service.post_notification", return_value=AsyncMock()()) as mock_single,
        patch("src.app.module.giveaway.giveaway_draw_service.fire_and_forget", side_effect=_schedule_sink([])),
    ):
        assert await dispatch_participant_results_notifications(gid) == 1
        mock_batch.assert_awaited_once()
        assert await send_winner_claim_reminders() == 1
        assert await expire_overdue_winner_claims() == 1
        assert mock_single.call_count == 2

    # Daily streak reminder at 21:00 Asia/Dhaka (= 15:00 UTC)
    evening_utc = datetime(2026, 12, 14, 15, 0, tzinfo=UTC)
    morning_utc = datetime(2026, 12, 14, 4, 0, tzinfo=UTC)

    with patch(
        "src.app.module.referral.daily_bonus_service.get_or_create_daily_bonus_config",
        new=AsyncMock(return_value={"isEnabled": True, "timezone": "Asia/Dhaka"}),
    ):
        assert await send_daily_streak_reminders(morning_utc) == 0

    auth_id = ObjectId()
    profile_id = str(ObjectId())

    async def fake_state_iter():
        yield {"authId": auth_id}

    state_cursor = MagicMock()
    state_cursor.batch_size = MagicMock(return_value=fake_state_iter())
    state_col = MagicMock()
    state_col.find = MagicMock(return_value=state_cursor)
    fake_redis = MagicMock()
    fake_redis.set = AsyncMock(return_value=True)

    with (
        patch(
            "src.app.module.referral.daily_bonus_service.get_or_create_daily_bonus_config",
            new=AsyncMock(return_value={"isEnabled": True, "timezone": "Asia/Dhaka"}),
        ),
        patch("src.connection.connect_redis.get_redis_client", return_value=fake_redis),
        patch("src.app.module.referral.daily_bonus_service.DailyBonusState.get_pymongo_collection", return_value=state_col),
        patch("src.util.post_notification.resolve_profile_user_ids", new=AsyncMock(return_value={str(auth_id): profile_id})),
        patch("src.util.post_notification.post_notification_batch", new=AsyncMock(return_value=1)) as mock_streak_batch,
    ):
        assert await send_daily_streak_reminders(evening_utc) == 1
        mock_streak_batch.assert_awaited_once()


@pytest.mark.asyncio
async def test_priority3_admin_alerts_post_report_and_referral_fraud() -> None:
    reporter = _user_payload()
    post_oid = ObjectId()
    author_oid = ObjectId()
    post_col = MagicMock()
    post_col.find_one = AsyncMock(return_value={"_id": post_oid, "authorId": author_oid, "title": "Spammy Offer"})
    post_col.find_one_and_update = AsyncMock(return_value={"_id": post_oid, "reportCount": 3})

    class FakeReport:
        def __init__(self, **_kw):
            self.id = ObjectId()
            self.reason = "scam"

        async def insert(self):
            return self

    with (
        patch("src.app.module.post.post_moderation_service.Post.get_pymongo_collection", return_value=post_col),
        patch("src.app.module.post.post_moderation_service._resolve_author_summary", new=AsyncMock(return_value=SimpleNamespace(name="Reporter"))),
        patch("src.app.module.post.post_moderation_service.PostReport", FakeReport),
        patch("src.app.module.post.post_moderation_service.should_send_dedup_notification", new=AsyncMock(return_value=True)),
        patch("src.app.module.post.post_moderation_service.post_notification", return_value=AsyncMock()()) as mock_report_admin,
        patch("src.app.module.post.post_moderation_service.fire_and_forget", side_effect=_schedule_sink([])),
    ):
        await report_post(reporter, str(post_oid), {"reason": "scam"})
        mock_report_admin.assert_called_once()
        assert mock_report_admin.call_args.kwargs["to_id"] is None
        assert mock_report_admin.call_args.kwargs["data"]["type"] == "post_report_threshold"

    referrer_auth = ObjectId()
    invitee_auth = ObjectId()
    auth_col = MagicMock()
    auth_col.find_one = AsyncMock(side_effect=[{"_id": referrer_auth, "signupDeviceId": "dev-1"}, None])
    auth_col.update_one = AsyncMock()
    ref_col = MagicMock()
    ref_col.find_one = AsyncMock(return_value=None)
    ref_col.count_documents = AsyncMock(return_value=0)
    ref_col.insert_one = AsyncMock(return_value=SimpleNamespace(inserted_id=ObjectId()))

    with (
        patch("src.app.module.referral.referral_service.get_or_create_referral_config", new=AsyncMock(return_value={"isEnabled": True, "maxSignupsPerDevice": 2, "maxSignupsPerIpHourly": 5})),
        patch("src.app.module.referral.referral_service.Auth.get_pymongo_collection", return_value=auth_col),
        patch("src.app.module.referral.referral_service.Referral.get_pymongo_collection", return_value=ref_col),
        patch("src.app.module.referral.referral_service.utcnow", return_value=utcnow()),
        patch("src.app.module.referral.referral_service.post_notification", return_value=AsyncMock()()) as mock_fraud_admin,
        patch("src.app.module.referral.referral_service.fire_and_forget", side_effect=_schedule_sink([])),
    ):
        await register_referral_on_signup(
            invitee_auth_oid=invitee_auth,
            referral_code="REF123",
            canonical_email="dup@gmail.com",
            device_id="dev-1",
            ip_address="1.2.3.4",
            user_agent="ExpoTest",
        )
        mock_fraud_admin.assert_called_once()
        assert mock_fraud_admin.call_args.kwargs["to_id"] is None
        assert mock_fraud_admin.call_args.kwargs["data"]["type"] == "referral_fraud"
