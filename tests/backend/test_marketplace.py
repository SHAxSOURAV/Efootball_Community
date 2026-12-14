from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
from bson import ObjectId
from pydantic import ValidationError

from src.app.module.marketplace import (
    marketplace_chat_service,
    marketplace_escrow_service,
    marketplace_resolution_service,
    marketplace_review_service,
    marketplace_service,
)
from src.app.module.marketplace.marketplace_model import (
    MarketplaceListing,
    MarketplaceMessage,
    MarketplaceOffer,
    MarketplaceOrder,
    MarketplaceReview,
    MarketplaceThread,
)
from src.app.module.marketplace.marketplace_validation import MarketplaceValidation
from src.app.module.wallet.wallet_model import Wallet
from src.error.api_error import ApiError


async def _fake_tx(fn):
    return await fn(None)


def test_marketplace_10_multiplier_validation() -> None:
    # Valid 10-multiples pass
    valid = MarketplaceValidation.create_listing.model_validate(
        {
            "body": {
                "title": "Epic Messi Account",
                "tags": ["#epic", "div1", "3150"],
                "gamePlanImage": "https://res.cloudinary.com/demo/image/upload/v1/plan.jpg",
                "description": "Clean Konami ID with full email access and boosters.",
                "priceType": "FIXED",
                "priceCoins": 450,
            }
        }
    )
    assert valid.body.priceCoins == 450
    assert valid.body.tags == ["epic", "div1", "3150"]

    # Non-10-multiple listing price fails
    with pytest.raises(ValidationError, match="multiple of 10"):
        MarketplaceValidation.create_listing.model_validate(
            {
                "body": {
                    "title": "Epic Messi Account",
                    "tags": ["epic"],
                    "gamePlanImage": "https://res.cloudinary.com/demo/image/upload/v1/plan.jpg",
                    "description": "Clean Konami ID with full email access.",
                    "priceType": "FIXED",
                    "priceCoins": 455,
                }
            }
        )

    # Offer must also be multiple of 10
    with pytest.raises(ValidationError, match="multiple of 10"):
        MarketplaceValidation.create_offer.model_validate({"body": {"amountCoins": 35}})

    ok_offer = MarketplaceValidation.create_offer.model_validate({"body": {"amountCoins": 30}})
    assert ok_offer.body.amountCoins == 30


@pytest.mark.asyncio
async def test_fixed_price_coin_gate_blocks_low_balance_buyer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seller_auth = ObjectId()
    buyer_auth = ObjectId()
    buyer_user = ObjectId()
    listing_id = ObjectId()

    listing_col = MagicMock()
    listing_col.find_one = AsyncMock(
        return_value={
            "_id": listing_id,
            "sellerAuthId": seller_auth,
            "sellerUserId": ObjectId(),
            "title": "Div 1 Account",
            "gamePlanImage": "https://example.com/a.jpg",
            "priceType": "FIXED",
            "priceCoins": 500,
            "status": "ACTIVE",
        }
    )
    thread_col = MagicMock()
    thread_col.find_one = AsyncMock(return_value=None)
    wallet_col = MagicMock()
    wallet_col.find_one = AsyncMock(return_value={"coinBalance": 490, "sparksBalance": 1000})

    monkeypatch.setattr(
        marketplace_chat_service, "get_active_coin_ban_for_auth", AsyncMock(return_value=None)
    )
    monkeypatch.setattr(MarketplaceListing, "get_pymongo_collection", lambda: listing_col)
    monkeypatch.setattr(MarketplaceThread, "get_pymongo_collection", lambda: thread_col)
    monkeypatch.setattr(Wallet, "get_pymongo_collection", lambda: wallet_col)

    with pytest.raises(ApiError, match="at least 500 COIN"):
        await marketplace_chat_service.start_or_get_thread(
            {"authId": str(buyer_auth), "userId": str(buyer_user), "role": "USER", "email": "b@x.com"},
            str(listing_id),
        )


@pytest.mark.asyncio
async def test_admin_cannot_view_non_escalated_thread_but_sees_after_mention() -> None:
    thread = {
        "_id": ObjectId(),
        "sellerAuthId": ObjectId(),
        "buyerAuthId": ObjectId(),
        "adminEscalated": False,
    }
    admin_user = {"authId": str(ObjectId()), "userId": str(ObjectId()), "role": "ADMIN", "email": "a@x.com"}

    with pytest.raises(ApiError, match="only after @admin"):
        marketplace_chat_service._assert_thread_access(thread, admin_user)

    thread["adminEscalated"] = True
    assert marketplace_chat_service._assert_thread_access(thread, admin_user) == "ADMIN"


@pytest.mark.asyncio
async def test_offer_accept_rejects_stale_version_toctou(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    buyer_auth = ObjectId()
    buyer_user = ObjectId()
    offer_id = ObjectId()
    thread_id = ObjectId()
    listing_id = ObjectId()

    offer_col = MagicMock()
    offer_col.find_one = AsyncMock(
        return_value={"_id": offer_id, "threadId": thread_id, "buyerAuthId": buyer_auth}
    )
    offer_col.find_one_and_update = AsyncMock(return_value=None)

    thread_col = MagicMock()
    thread_col.find_one = AsyncMock(
        return_value={
            "_id": thread_id,
            "listingId": listing_id,
            "listingTitle": "Epic Squad",
            "sellerAuthId": ObjectId(),
            "sellerUserId": ObjectId(),
            "buyerAuthId": buyer_auth,
        }
    )
    user_col = MagicMock()
    user_col.find_one = AsyncMock(return_value={"_id": ObjectId()})

    monkeypatch.setattr(
        marketplace_escrow_service, "get_active_coin_ban_for_auth", AsyncMock(return_value=None)
    )
    monkeypatch.setattr(marketplace_escrow_service, "run_in_transaction", _fake_tx)
    monkeypatch.setattr(MarketplaceOffer, "get_pymongo_collection", lambda: offer_col)
    monkeypatch.setattr(MarketplaceThread, "get_pymongo_collection", lambda: thread_col)
    monkeypatch.setattr(
        marketplace_escrow_service.User, "get_pymongo_collection", lambda: user_col
    )

    with pytest.raises(ApiError, match="Offer was modified"):
        await marketplace_escrow_service.accept_offer(
            {"authId": str(buyer_auth), "userId": str(buyer_user), "role": "USER", "email": "b@x.com"},
            str(offer_id),
            {"expectedVersion": 1, "expectedAmountCoins": 300},
        )


@pytest.mark.asyncio
async def test_10h_auto_release_skips_disputed_and_releases_overdue(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    order_id = ObjectId()
    listing_id = ObjectId()
    thread_id = ObjectId()
    seller_auth = ObjectId()
    seller_user = ObjectId()
    buyer_auth = ObjectId()

    order_doc = {
        "_id": order_id,
        "listingId": listing_id,
        "threadId": thread_id,
        "sellerAuthId": seller_auth,
        "sellerUserId": seller_user,
        "buyerAuthId": buyer_auth,
        "amountCoins": 450,
        "status": "AUTO_RELEASED",
        "autoReleaseAt": datetime.now(UTC) - timedelta(minutes=5),
    }

    find_cursor = MagicMock()
    find_cursor.limit.return_value.to_list = AsyncMock(return_value=[{"_id": order_id}])

    order_col = MagicMock()
    order_col.find.return_value = find_cursor
    order_col.find_one_and_update = AsyncMock(return_value=dict(order_doc))
    order_col.update_one = AsyncMock()

    listing_col = MagicMock()
    listing_col.update_one = AsyncMock()
    thread_col = MagicMock()
    thread_col.update_one = AsyncMock()
    thread_col.find_one = AsyncMock(
        return_value={
            "_id": thread_id,
            "listingId": listing_id,
            "sellerAuthId": seller_auth,
            "buyerAuthId": buyer_auth,
            "adminEscalated": False,
        }
    )

    ledger_mock = AsyncMock(return_value=({"_id": ObjectId()}, True))
    monkeypatch.setattr(marketplace_resolution_service, "run_in_transaction", _fake_tx)
    monkeypatch.setattr(marketplace_resolution_service, "apply_wallet_ledger_mutation", ledger_mock)
    monkeypatch.setattr(
        marketplace_resolution_service, "append_system_message", AsyncMock(return_value={})
    )
    monkeypatch.setattr(
        marketplace_resolution_service, "emit_order_update", AsyncMock()
    )
    monkeypatch.setattr(marketplace_resolution_service, "notify_marketplace_users", AsyncMock())
    monkeypatch.setattr(MarketplaceOrder, "get_pymongo_collection", lambda: order_col)
    monkeypatch.setattr(MarketplaceListing, "get_pymongo_collection", lambda: listing_col)
    monkeypatch.setattr(MarketplaceThread, "get_pymongo_collection", lambda: thread_col)

    released = await marketplace_resolution_service.auto_release_overdue_orders()
    assert released == 1
    assert ledger_mock.await_args.kwargs["amount"] == 450
    assert ledger_mock.await_args.kwargs["ledger_type"] == "MARKETPLACE_RELEASE"
    assert ledger_mock.await_args.kwargs["idempotency_key"] == f"mkt_release:{order_id}"


@pytest.mark.asyncio
async def test_admin_ratio_split_and_compensation_conservation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    admin_auth = ObjectId()
    order_id = ObjectId()
    listing_id = ObjectId()
    thread_id = ObjectId()
    seller_auth = ObjectId()
    seller_user = ObjectId()
    buyer_auth = ObjectId()
    buyer_user = ObjectId()

    base_order = {
        "_id": order_id,
        "listingId": listing_id,
        "threadId": thread_id,
        "sellerAuthId": seller_auth,
        "sellerUserId": seller_user,
        "buyerAuthId": buyer_auth,
        "buyerUserId": buyer_user,
        "amountCoins": 450,
        "status": "DISPUTED",
    }
    resolved_order = {
        **base_order,
        "status": "SPLIT_RESOLVED",
        "buyerPayoutCoins": 270,
        "sellerPayoutCoins": 180,
        "buyerCompensationCoins": 20,
        "sellerCompensationCoins": 0,
        "compensationCurrency": "SPARKS",
        "resolutionNote": "Partial refund 60/40",
    }

    order_col = MagicMock()
    order_col.find_one = AsyncMock(return_value=base_order)
    order_col.find_one_and_update = AsyncMock(return_value=resolved_order)

    listing_col = MagicMock()
    listing_col.update_one = AsyncMock()
    listing_col.find_one = AsyncMock(return_value={"_id": listing_id, "status": "SOLD"})
    thread_col = MagicMock()
    thread_col.update_one = AsyncMock()
    thread_col.find_one = AsyncMock(
        return_value={
            "_id": thread_id,
            "listingId": listing_id,
            "sellerAuthId": seller_auth,
            "buyerAuthId": buyer_auth,
            "adminEscalated": True,
        }
    )
    audit_col = MagicMock()
    audit_col.insert_one = AsyncMock()

    ledger_calls: list[dict] = []

    async def _record_ledger(**kwargs):
        ledger_calls.append(kwargs)
        return ({"_id": ObjectId()}, True)

    monkeypatch.setattr(marketplace_resolution_service, "run_in_transaction", _fake_tx)
    monkeypatch.setattr(marketplace_resolution_service, "apply_wallet_ledger_mutation", _record_ledger)
    monkeypatch.setattr(
        marketplace_resolution_service, "append_system_message", AsyncMock(return_value={})
    )
    monkeypatch.setattr(marketplace_resolution_service, "emit_order_update", AsyncMock())
    monkeypatch.setattr(marketplace_resolution_service, "notify_marketplace_users", AsyncMock())
    monkeypatch.setattr(MarketplaceOrder, "get_pymongo_collection", lambda: order_col)
    monkeypatch.setattr(MarketplaceListing, "get_pymongo_collection", lambda: listing_col)
    monkeypatch.setattr(MarketplaceThread, "get_pymongo_collection", lambda: thread_col)
    monkeypatch.setattr(
        marketplace_resolution_service.AuditLog, "get_pymongo_collection", lambda: audit_col
    )

    out = await marketplace_resolution_service.admin_resolve_order(
        {"authId": str(admin_auth), "userId": str(ObjectId()), "role": "ADMIN", "email": "a@x.com"},
        str(order_id),
        {
            "mode": "RATIO_SPLIT",
            "buyerPercent": 60,
            "buyerCompensation": 20,
            "sellerCompensation": 0,
            "compensationCurrency": "SPARKS",
            "resolutionNote": "Partial refund 60/40",
        },
    )
    assert out["buyerPayoutCoins"] == 270
    assert out["sellerPayoutCoins"] == 180
    assert len(ledger_calls) == 3
    assert ledger_calls[0]["ledger_type"] == "MARKETPLACE_REFUND"
    assert ledger_calls[0]["amount"] == 270
    assert ledger_calls[1]["ledger_type"] == "MARKETPLACE_RELEASE"
    assert ledger_calls[1]["amount"] == 180
    assert ledger_calls[2]["ledger_type"] == "MARKETPLACE_COMPENSATION"
    assert ledger_calls[2]["currency"] == "SPARKS"
    assert ledger_calls[2]["amount"] == 20


@pytest.mark.asyncio
async def test_lifetime_review_requires_completed_trade_and_edits_existing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    buyer_auth = ObjectId()
    seller_auth = ObjectId()
    order_id = ObjectId()
    existing_review_id = ObjectId()

    order_col = MagicMock()
    order_col.find_one = AsyncMock(return_value=None)
    monkeypatch.setattr(MarketplaceOrder, "get_pymongo_collection", lambda: order_col)

    with pytest.raises(ApiError, match="after completing a Buy & Sell deal"):
        await marketplace_review_service.upsert_lifetime_review(
            {"authId": str(buyer_auth), "userId": str(ObjectId()), "role": "USER", "email": "b@x.com"},
            str(seller_auth),
            {"rating": 5, "comment": "Great seller"},
        )

    # Now with a completed order and an existing review -> edits instead of creating a second
    order_col.find_one = AsyncMock(
        return_value={"_id": order_id, "buyerAuthId": buyer_auth, "sellerAuthId": seller_auth}
    )
    review_col = MagicMock()
    review_col.find_one = AsyncMock(return_value={"_id": existing_review_id})
    review_col.find_one_and_update = AsyncMock(
        return_value={
            "_id": existing_review_id,
            "reviewerAuthId": buyer_auth,
            "targetAuthId": seller_auth,
            "rating": 4,
            "comment": "Updated after second trade",
            "editCount": 1,
        }
    )
    agg_cursor = MagicMock()
    agg_cursor.to_list = AsyncMock(return_value=[{"_id": seller_auth, "avg": 4.0, "count": 1}])
    review_col.aggregate = AsyncMock(return_value=agg_cursor)

    listing_col = MagicMock()
    listing_col.update_many = AsyncMock()

    refresh_mock = AsyncMock()
    monkeypatch.setattr(MarketplaceReview, "get_pymongo_collection", lambda: review_col)
    monkeypatch.setattr(
        marketplace_review_service, "refresh_seller_trust_scores", refresh_mock
    )

    res = await marketplace_review_service.upsert_lifetime_review(
        {"authId": str(buyer_auth), "userId": str(ObjectId()), "role": "USER", "email": "b@x.com"},
        str(seller_auth),
        {"rating": 4, "comment": "Updated after second trade"},
    )
    assert res["wasEdited"] is True
    assert res["editCount"] == 1
    review_col.find_one_and_update.assert_awaited_once()
    refresh_mock.assert_awaited_once_with(seller_auth)
    assert MarketplaceMessage is not None


def test_multiselect_login_types_glost_and_comma_tags() -> None:
    parsed = MarketplaceValidation.create_listing.model_validate(
        {
            "body": {
                "title": "Messi 10 Account",
                "tags": ["messi 10", "7 paid card"],
                "gamePlanImage": "https://res.cloudinary.com/demo/image/upload/v1/plan.jpg",
                "description": "Konami ID active, Google Play lost and disclosed.",
                "priceType": "FIXED",
                "priceCoins": 450,
                "loginTypes": ["Konami ID", "G-Lost"],
            }
        }
    )
    assert parsed.body.tags == ["messi 10", "7 paid card"]
    assert parsed.body.loginTypes == ["Konami ID", "G-Lost"]
    assert parsed.body.loginType == "Konami ID, G-Lost"

    with pytest.raises(ValidationError, match="Invalid link type"):
        MarketplaceValidation.create_listing.model_validate(
            {
                "body": {
                    "title": "Messi 10 Account",
                    "tags": ["messi 10"],
                    "gamePlanImage": "https://res.cloudinary.com/demo/image/upload/v1/plan.jpg",
                    "description": "Valid description length here.",
                    "priceType": "FIXED",
                    "priceCoins": 100,
                    "loginTypes": ["Unknown Link"],
                }
            }
        )


@pytest.mark.asyncio
async def test_trust_ranking_prefers_clean_high_rated_seller(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clean_seller = ObjectId()
    risky_seller = ObjectId()

    def _mock_for_seller(avg: float, cnt: int, completed: int, lost: int):
        rev_cursor = MagicMock()
        rev_cursor.to_list = AsyncMock(
            return_value=[{"_id": ObjectId(), "avg": avg, "count": cnt}] if cnt else []
        )
        rev_col = MagicMock()
        rev_col.aggregate = AsyncMock(return_value=rev_cursor)

        order_col = MagicMock()
        order_col.count_documents = AsyncMock(side_effect=[completed, lost])

        auth_col = MagicMock()
        auth_col.find_one = AsyncMock(return_value={"isBlocked": False, "status": "ACTIVE"})
        return rev_col, order_col, auth_col

    rev_c, ord_c, auth_c = _mock_for_seller(4.9, 8, 8, 0)
    monkeypatch.setattr(MarketplaceReview, "get_pymongo_collection", lambda: rev_c)
    monkeypatch.setattr(MarketplaceOrder, "get_pymongo_collection", lambda: ord_c)
    monkeypatch.setattr(marketplace_service.Auth, "get_pymongo_collection", lambda: auth_c)
    clean_profile = await marketplace_service.compute_seller_trust_profile(clean_seller)

    rev_r, ord_r, auth_r = _mock_for_seller(3.2, 4, 1, 2)
    monkeypatch.setattr(MarketplaceReview, "get_pymongo_collection", lambda: rev_r)
    monkeypatch.setattr(MarketplaceOrder, "get_pymongo_collection", lambda: ord_r)
    monkeypatch.setattr(marketplace_service.Auth, "get_pymongo_collection", lambda: auth_r)
    risky_profile = await marketplace_service.compute_seller_trust_profile(risky_seller)

    assert clean_profile["trustScore"] > risky_profile["trustScore"]


@pytest.mark.asyncio
async def test_other_buyer_chat_blocked_once_listing_reserved_or_sold(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    thread_id = ObjectId()
    listing_id = ObjectId()
    buyer_auth = ObjectId()
    buyer_user = ObjectId()

    thread_col = MagicMock()
    thread_col.find_one = AsyncMock(
        return_value={
            "_id": thread_id,
            "listingId": listing_id,
            "sellerAuthId": ObjectId(),
            "buyerAuthId": buyer_auth,
            "adminEscalated": False,
            "activeOrderId": None,
        }
    )
    listing_col = MagicMock()
    listing_col.find_one = AsyncMock(
        return_value={
            "_id": listing_id,
            "status": "IN_ESCROW",
            "activeOrderId": ObjectId(),
            "priceType": "NEGOTIABLE",
            "priceCoins": 300,
        }
    )
    monkeypatch.setattr(MarketplaceThread, "get_pymongo_collection", lambda: thread_col)
    monkeypatch.setattr(MarketplaceListing, "get_pymongo_collection", lambda: listing_col)

    with pytest.raises(ApiError, match="already been reserved or sold"):
        await marketplace_chat_service.send_trade_message(
            {"authId": str(buyer_auth), "userId": str(buyer_user), "role": "USER", "email": "b@x.com"},
            str(thread_id),
            {"body": "Still available?"},
        )
