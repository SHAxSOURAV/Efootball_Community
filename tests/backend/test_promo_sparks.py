"""Unit tests for Home Promotional Sparks anti-cheat, clawback, and referral hardening."""

from __future__ import annotations

from datetime import timedelta
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from bson import ObjectId

from src.app.module.referral import promo_sparks_service, referral_service
from src.util.base_document import utcnow


def _default_cfg(**overrides: Any) -> dict[str, Any]:
    cfg: dict[str, Any] = {
        "key": "default",
        "isEnabled": True,
        "timezone": "Asia/Dhaka",
        "postCreateRewardSparks": 2,
        "maxPostRewardsPerDay": 2,
        "commentAuthorRewardSparks": 1,
        "commentPostOwnerRewardSparks": 1,
        "maxCommentRewardsPerDay": 3,
        "likePostOwnerRewardSparks": 1,
        "maxLikeRewardsPerDay": 5,
        "dailyCapSparks": 10,
        "maxRewardsPerPostLifetime": 10,
        "minPostChars": 25,
        "minCommentChars": 8,
        "commentCooldownSeconds": 30,
        "maxPairInteractionsDaily": 1,
        "blockSameDeviceOrIp": True,
        "clawbackWindowHours": 24,
    }
    cfg.update(overrides)
    return cfg


class _NoopLock:
    def __init__(self, acquired: bool = True) -> None:
        self._acquired = acquired

    async def __aenter__(self) -> bool:
        return self._acquired

    async def __aexit__(self, *_args: object) -> None:
        return None


def _make_cursor(rows: list[dict[str, Any]]) -> MagicMock:
    cur = MagicMock()
    cur.to_list = AsyncMock(return_value=rows)
    return cur


@pytest.mark.asyncio
async def test_promo_kill_switch_pays_zero() -> None:
    mutate = AsyncMock()
    with (
        patch(
            "src.app.module.referral.promo_sparks_service.get_promo_config",
            new=AsyncMock(return_value=_default_cfg(isEnabled=False)),
        ),
        patch(
            "src.app.module.referral.promo_sparks_service.apply_wallet_ledger_mutation",
            new=mutate,
        ),
    ):
        earned_post = await promo_sparks_service.award_post_create_sparks(
            author_auth_id=str(ObjectId()),
            post_id=str(ObjectId()),
            headline="Valid headline for promo post",
            body="Detailed tactical breakdown with more than twenty five chars.",
            photos=[],
        )
        earned_comment = await promo_sparks_service.award_post_comment_sparks(
            commenter_auth_id=str(ObjectId()),
            post_author_auth_id=str(ObjectId()),
            post_id=str(ObjectId()),
            comment_id=str(ObjectId()),
            text="Great formation guide here!",
        )
        earned_like = await promo_sparks_service.award_post_like_sparks(
            liker_auth_id=str(ObjectId()),
            post_author_auth_id=str(ObjectId()),
            post_id=str(ObjectId()),
        )

    assert earned_post == 0
    assert earned_comment == 0
    assert earned_like == 0
    mutate.assert_not_called()


@pytest.mark.asyncio
async def test_self_like_and_self_comment_blocked() -> None:
    same_id = str(ObjectId())
    mutate = AsyncMock()
    with (
        patch(
            "src.app.module.referral.promo_sparks_service.get_promo_config",
            new=AsyncMock(return_value=_default_cfg()),
        ),
        patch(
            "src.app.module.referral.promo_sparks_service.apply_wallet_ledger_mutation",
            new=mutate,
        ),
    ):
        c = await promo_sparks_service.award_post_comment_sparks(
            commenter_auth_id=same_id,
            post_author_auth_id=same_id,
            post_id=str(ObjectId()),
            comment_id=str(ObjectId()),
            text="Commenting on my own post for sparks",
        )
        lk = await promo_sparks_service.award_post_like_sparks(
            liker_auth_id=same_id,
            post_author_auth_id=same_id,
            post_id=str(ObjectId()),
        )

    assert c == 0
    assert lk == 0
    mutate.assert_not_called()


@pytest.mark.asyncio
async def test_unlike_relike_dedup_and_daily_cap_enforced() -> None:
    actor_oid = ObjectId()
    author_oid = ObjectId()
    post_oid = ObjectId()

    event_col = MagicMock()
    # 1) Existing dedupKey blocks unlike+like replay.
    event_col.find_one = AsyncMock(return_value={"_id": ObjectId()})
    mutate = AsyncMock()

    with (
        patch(
            "src.app.module.referral.promo_sparks_service.get_promo_config",
            new=AsyncMock(return_value=_default_cfg()),
        ),
        patch(
            "src.app.module.referral.promo_sparks_service._shares_device_or_ip",
            new=AsyncMock(return_value=False),
        ),
        patch(
            "src.app.module.referral.promo_sparks_service.distributed_lock",
            return_value=_NoopLock(True),
        ),
        patch(
            "src.app.module.referral.promo_sparks_service.PromoRewardEvent.get_pymongo_collection",
            return_value=event_col,
        ),
        patch(
            "src.app.module.referral.promo_sparks_service.apply_wallet_ledger_mutation",
            new=mutate,
        ),
    ):
        res_dup = await promo_sparks_service.award_post_like_sparks(
            liker_auth_id=str(actor_oid),
            post_author_auth_id=str(author_oid),
            post_id=str(post_oid),
        )
    assert res_dup == 0
    mutate.assert_not_called()

    # 2) Daily cap blocks once user already reached 10 Sparks today.
    event_col.find_one = AsyncMock(return_value=None)
    event_col.count_documents = AsyncMock(return_value=0)
    with (
        patch(
            "src.app.module.referral.promo_sparks_service.get_promo_config",
            new=AsyncMock(return_value=_default_cfg(dailyCapSparks=10)),
        ),
        patch(
            "src.app.module.referral.promo_sparks_service.distributed_lock",
            return_value=_NoopLock(True),
        ),
        patch(
            "src.app.module.referral.promo_sparks_service.PromoRewardEvent.get_pymongo_collection",
            return_value=event_col,
        ),
        patch(
            "src.app.module.referral.promo_sparks_service._get_user_today_usage",
            new=AsyncMock(
                return_value={
                    "totalSparks": 10,
                    "postCount": 1,
                    "commentCount": 0,
                    "likeReceivedCount": 0,
                }
            ),
        ),
        patch(
            "src.app.module.referral.promo_sparks_service.apply_wallet_ledger_mutation",
            new=mutate,
        ),
    ):
        res_cap = await promo_sparks_service.award_post_create_sparks(
            author_auth_id=str(actor_oid),
            post_id=str(post_oid),
            headline="Cap reached post title",
            body="Enough valid content to trigger post reward if not capped.",
            photos=[],
        )
    assert res_cap == 0
    mutate.assert_not_called()


@pytest.mark.asyncio
async def test_same_device_or_ip_collusion_blocked() -> None:
    actor_oid = ObjectId()
    author_oid = ObjectId()
    auth_col = MagicMock()
    auth_col.find_one = AsyncMock(
        side_effect=[
            {
                "_id": actor_oid,
                "signupDeviceId": "shared-dev-1",
                "signupIp": "1.1.1.1",
                "isBlocked": False,
                "isDeleted": False,
            },
            {
                "_id": author_oid,
                "signupDeviceId": "shared-dev-1",
                "signupIp": "2.2.2.2",
                "isBlocked": False,
                "isDeleted": False,
            },
        ]
    )
    mutate = AsyncMock()
    with (
        patch(
            "src.app.module.referral.promo_sparks_service.get_promo_config",
            new=AsyncMock(return_value=_default_cfg(blockSameDeviceOrIp=True)),
        ),
        patch(
            "src.app.module.referral.promo_sparks_service.Auth.get_pymongo_collection",
            return_value=auth_col,
        ),
        patch(
            "src.app.module.referral.promo_sparks_service._acquire_comment_guards",
            new=AsyncMock(return_value=True),
        ),
        patch(
            "src.app.module.referral.promo_sparks_service.apply_wallet_ledger_mutation",
            new=mutate,
        ),
    ):
        earned = await promo_sparks_service.award_post_comment_sparks(
            commenter_auth_id=str(actor_oid),
            post_author_auth_id=str(author_oid),
            post_id=str(ObjectId()),
            comment_id=str(ObjectId()),
            text="Valid comment text from alt device",
            ip_address="3.3.3.3",
        )
    assert earned == 0
    mutate.assert_not_called()


@pytest.mark.asyncio
async def test_quality_min_chars_and_comment_cooldown_blocked() -> None:
    redis_client = MagicMock()
    redis_client.get = AsyncMock(return_value=None)
    redis_client.set = AsyncMock(return_value=False)  # Cooldown lock already held.
    mutate = AsyncMock()

    with (
        patch(
            "src.app.module.referral.promo_sparks_service.get_promo_config",
            new=AsyncMock(return_value=_default_cfg(minPostChars=25, minCommentChars=8)),
        ),
        patch(
            "src.app.module.referral.promo_sparks_service.get_redis_client",
            return_value=redis_client,
        ),
        patch(
            "src.app.module.referral.promo_sparks_service.apply_wallet_ledger_mutation",
            new=mutate,
        ),
    ):
        short_post = await promo_sparks_service.award_post_create_sparks(
            author_auth_id=str(ObjectId()),
            post_id=str(ObjectId()),
            headline=None,
            body="too short",
            photos=[],
        )
        short_comment = await promo_sparks_service.award_post_comment_sparks(
            commenter_auth_id=str(ObjectId()),
            post_author_auth_id=str(ObjectId()),
            post_id=str(ObjectId()),
            comment_id=str(ObjectId()),
            text="ok!!!",
        )
        cooldown_comment = await promo_sparks_service.award_post_comment_sparks(
            commenter_auth_id=str(ObjectId()),
            post_author_auth_id=str(ObjectId()),
            post_id=str(ObjectId()),
            comment_id=str(ObjectId()),
            text="Valid length comment during cooldown",
        )

    assert short_post == 0
    assert short_comment == 0
    assert cooldown_comment == 0
    mutate.assert_not_called()


@pytest.mark.asyncio
async def test_post_and_comment_delete_clawback_with_freeze_on_shortfall() -> None:
    post_oid = ObjectId()
    comment_oid = ObjectId()
    actor_oid = ObjectId()
    author_oid = ObjectId()
    actor_uid = ObjectId()
    author_uid = ObjectId()

    ev_post = {
        "_id": ObjectId(),
        "postId": post_oid,
        "actorAuthId": actor_oid,
        "targetAuthorAuthId": actor_oid,
        "actorUserId": actor_uid,
        "authorUserId": actor_uid,
        "actorRewardSparks": 2,
        "authorRewardSparks": 0,
        "status": "credited",
        "createdAt": utcnow() - timedelta(hours=1),
    }
    ev_comment = {
        "_id": ObjectId(),
        "postId": post_oid,
        "commentId": comment_oid,
        "actorAuthId": actor_oid,
        "targetAuthorAuthId": author_oid,
        "actorUserId": actor_uid,
        "authorUserId": author_uid,
        "actorRewardSparks": 1,
        "authorRewardSparks": 1,
        "status": "credited",
        "createdAt": utcnow() - timedelta(minutes=10),
    }

    event_col = MagicMock()
    event_col.find = MagicMock(
        side_effect=[_make_cursor([ev_post]), _make_cursor([ev_comment])]
    )
    event_col.find_one_and_update = AsyncMock(
        side_effect=[{**ev_post, "status": "clawed_back"}, {**ev_comment, "status": "clawed_back"}]
    )
    mutate = AsyncMock(return_value=({"_id": ObjectId()}, {}))

    async def _run_tx(fn: Any) -> Any:
        return await fn(None)

    with (
        patch(
            "src.app.module.referral.promo_sparks_service.get_promo_config",
            new=AsyncMock(return_value=_default_cfg(clawbackWindowHours=24)),
        ),
        patch(
            "src.app.module.referral.promo_sparks_service.PromoRewardEvent.get_pymongo_collection",
            return_value=event_col,
        ),
        patch(
            "src.app.module.referral.promo_sparks_service.User.get_pymongo_collection",
            return_value=MagicMock(),
        ),
        patch(
            "src.app.module.referral.promo_sparks_service.run_in_transaction",
            side_effect=_run_tx,
        ),
        patch(
            "src.app.module.referral.promo_sparks_service.apply_wallet_ledger_mutation",
            new=mutate,
        ),
    ):
        reclaimed_post = await promo_sparks_service.clawback_promo_rewards_for_post(
            str(post_oid), by_admin=False, reason="Post deleted"
        )
        reclaimed_comment = await promo_sparks_service.clawback_promo_rewards_for_comment(
            str(comment_oid), by_admin=False, reason="Comment deleted"
        )

    assert reclaimed_post == 2
    assert reclaimed_comment == 2
    assert mutate.await_count == 3
    for call in mutate.await_args_list:
        assert call.kwargs["ledger_type"] == "PROMO_REWARD_CLAWBACK"
        assert call.kwargs["freeze_on_shortfall"] is True
        assert call.kwargs["allow_negative"] is True
        assert call.kwargs["amount"] < 0


@pytest.mark.asyncio
async def test_referral_signup_hardened_fraud_flags() -> None:
    referrer_oid = ObjectId()
    invitee_oid = ObjectId()

    inserted_docs: list[dict[str, Any]] = []
    ref_col = MagicMock()
    ref_find_calls = 0

    async def _ref_find_one(query: dict[str, Any], *_args: Any, **_kwargs: Any) -> dict[str, Any] | None:
        nonlocal ref_find_calls
        ref_find_calls += 1
        if "canonicalEmail" in query:
            # 1st call sees a prior referral on the same canonicalEmail (deleted account reuse)
            return {"_id": ObjectId()} if query["canonicalEmail"] == "sybil@gmail.com" else None
        return None

    def _insert_one(doc: dict[str, Any]) -> MagicMock:
        inserted_docs.append(doc)
        return MagicMock(inserted_id=ObjectId())

    ref_col.find_one = AsyncMock(side_effect=_ref_find_one)
    ref_col.count_documents = AsyncMock(return_value=0)
    ref_col.insert_one = AsyncMock(side_effect=_insert_one)

    async def _auth_find_one(query: dict[str, Any], *_args: Any, **_kwargs: Any) -> dict[str, Any] | None:
        if "referralCode" in query:
            return {
                "_id": referrer_oid,
                "signupDeviceId": "dev-same",
                "signupIp": "10.0.0.5",
            }
        return None

    auth_col = MagicMock()
    auth_col.find_one = AsyncMock(side_effect=_auth_find_one)
    auth_col.update_one = AsyncMock()

    with (
        patch(
            "src.app.module.referral.referral_service.get_or_create_referral_config",
            new=AsyncMock(
                return_value={
                    "isEnabled": True,
                    "referrerRewardSparks": 15,
                    "inviteeRewardSparks": 10,
                    "maxSignupsPerDevice": 2,
                    "maxSignupsPerIpHourly": 5,
                }
            ),
        ),
        patch(
            "src.app.module.referral.referral_service.Referral.get_pymongo_collection",
            return_value=ref_col,
        ),
        patch(
            "src.app.module.referral.referral_service.Auth.get_pymongo_collection",
            return_value=auth_col,
        ),
    ):
        # Case 1: Same device + same IP as referrer + deleted-account email history.
        await referral_service.register_referral_on_signup(
            invitee_auth_oid=invitee_oid,
            referral_code="REF123",
            canonical_email="sybil@gmail.com",
            device_id="dev-same",
            ip_address="10.0.0.5",
            user_agent="pytest",
        )
        # Case 2: Missing device ID.
        await referral_service.register_referral_on_signup(
            invitee_auth_oid=ObjectId(),
            referral_code="REF123",
            canonical_email="missingdev@gmail.com",
            device_id=None,
            ip_address="9.9.9.9",
            user_agent="pytest",
        )

    assert len(inserted_docs) == 2
    flags_1 = set(inserted_docs[0]["fraudFlags"])
    assert {"SAME_DEVICE_AS_REFERRER", "SAME_IP_AS_REFERRER", "REFERRED_ON_DELETED_ACCOUNT"} <= flags_1
    flags_2 = set(inserted_docs[1]["fraudFlags"])
    assert "MISSING_DEVICE_ID" in flags_2
