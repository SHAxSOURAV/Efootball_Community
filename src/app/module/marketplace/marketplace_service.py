"""Marketplace Listing CRUD, Upload Signatures, Protection Rules & Ban Sync."""

from __future__ import annotations

from typing import Any

from bson import ObjectId

from src.app.module.auth.auth_model import Auth
from src.app.module.marketplace.marketplace_model import (
    MarketplaceListing,
    MarketplaceOrder,
    MarketplaceReview,
)
from src.app.module.marketplace.marketplace_search_service import (
    index_listing_in_typesense,
    remove_listing_from_typesense,
    search_listings,
)
from src.app.module.user.user_model import User
from src.app.module.wallet.wallet_ledger_service import get_active_coin_ban_for_auth
from src.error.api_error import ApiError
from src.types.auth_types import AuthUserPayload
from src.util.base_document import utcnow
from src.util.cloudinary import generate_upload_signature
from src.util.fire_and_forget import fire_and_forget
from src.util.http_status import status
from src.util.serialize import serialize

MARKETPLACE_PHOTO_TRANSFORM = "c_limit,w_1280,h_1280,f_auto,q_auto"
MARKETPLACE_PHOTO_MAX_BYTES = 10 * 1024 * 1024

PROTECTION_RULES_CONTENT: dict[str, Any] = {
    "title": "Buy & Sell Protection Rules",
    "autoReleaseHours": 10,
    "offerMultiplier": 10,
    "rules": [
        {
            "heading": "Escrow Protection",
            "detail": "Buyer coins are held safely by the platform when an offer is accepted, never sent directly before delivery.",
        },
        {
            "heading": "Offer & Coin Standard",
            "detail": "All seller offers must be in multiples of 10 COIN. Fixed-price chats require buyer balance to meet the listing price.",
        },
        {
            "heading": "Buyer Confirmation & 10-Hour Auto-Release",
            "detail": "After the seller marks the ID as delivered, coins release when the buyer confirms everything is OK. If the buyer does not respond or report an issue within 10 hours, coins release automatically to the seller.",
        },
        {
            "heading": "Immutable Chat & @admin Support",
            "detail": "Trade messages cannot be deleted. Mention @admin or tap Call Admin anytime so admins can inspect the full message history.",
        },
        {
            "heading": "Optional Proof for Faster Support",
            "detail": "Recording a quick screen video when receiving and logging into the account is optional, and helps admins verify any scam claim faster if an issue happens.",
        },
        {
            "heading": "Disputes, Ratio Split & Fraud Bans",
            "detail": "Raising an issue pauses the 10-hour timer immediately. Admins may refund, release, split escrowed coins by ratio, issue compensation, and permanently ban fraud accounts.",
        },
    ],
}


def _oid(val: Any, label: str = "ID") -> ObjectId:
    try:
        return ObjectId(str(val))
    except Exception as exc:
        raise ApiError(status.BAD_REQUEST, f"Invalid {label} format") from exc


async def get_upload_signature() -> dict[str, Any]:
    sig = generate_upload_signature(
        folder="efootball/marketplace",
        transformation=MARKETPLACE_PHOTO_TRANSFORM,
    )
    sig["maxFileSizeBytes"] = MARKETPLACE_PHOTO_MAX_BYTES
    sig["assetType"] = "marketplace_gameplan"
    return sig


def get_protection_rules() -> dict[str, Any]:
    return PROTECTION_RULES_CONTENT


async def compute_seller_trust_profile(
    seller_auth_oid: ObjectId,
) -> dict[str, Any]:
    """Computes Bayesian rating + clean completed sales - dispute/ban penalties."""
    rev_cursor = await MarketplaceReview.get_pymongo_collection().aggregate(
        [
            {"$match": {"targetAuthId": seller_auth_oid}},
            {
                "$group": {
                    "_id": "$targetAuthId",
                    "avg": {"$avg": "$rating"},
                    "count": {"$sum": 1},
                }
            },
        ]
    )
    rev_rows = await rev_cursor.to_list(length=1)
    rating_avg = round(float(rev_rows[0]["avg"]), 2) if rev_rows else 0.0
    rating_count = int(rev_rows[0]["count"]) if rev_rows else 0

    order_col = MarketplaceOrder.get_pymongo_collection()
    completed_trades = await order_col.count_documents(
        {
            "sellerAuthId": seller_auth_oid,
            "status": {"$in": ["COMPLETED", "AUTO_RELEASED"]},
        }
    )
    lost_disputes = await order_col.count_documents(
        {
            "sellerAuthId": seller_auth_oid,
            "$or": [
                {"status": "REFUNDED"},
                {
                    "status": "SPLIT_RESOLVED",
                    "$expr": {"$gt": ["$buyerPayoutCoins", "$sellerPayoutCoins"]},
                },
            ],
        }
    )

    auth_doc = await Auth.get_pymongo_collection().find_one(
        {"_id": seller_auth_oid}, {"isBlocked": 1, "status": 1}
    )
    is_restricted = bool(
        auth_doc
        and (auth_doc.get("isBlocked") or auth_doc.get("status") in ("BANNED", "SUSPENDED"))
    )

    # Bayesian smoothing (prior=3.5, weight=3) prevents 1 lucky 5-star from beating proven sellers
    bayesian_rating = ((rating_count * rating_avg) + (3.0 * 3.5)) / (rating_count + 3.0)
    clean_bonus = 1.0 if lost_disputes == 0 and not is_restricted else 0.0
    volume_bonus = min(1.5, completed_trades * 0.2)
    penalty = (lost_disputes * 1.5) + (5.0 if is_restricted else 0.0)
    trust_score = round(max(0.0, bayesian_rating + clean_bonus + volume_bonus - penalty), 3)

    return {
        "ratingAvg": rating_avg,
        "ratingCount": rating_count,
        "completedTrades": int(completed_trades),
        "trustScore": trust_score,
    }


async def refresh_seller_trust_scores(seller_auth_oid: ObjectId) -> None:
    profile = await compute_seller_trust_profile(seller_auth_oid)
    col = MarketplaceListing.get_pymongo_collection()
    await col.update_many(
        {"sellerAuthId": seller_auth_oid, "isDeleted": {"$ne": True}},
        {
            "$set": {
                "sellerRatingAvg": profile["ratingAvg"],
                "sellerRatingCount": profile["ratingCount"],
                "sellerCompletedTrades": profile["completedTrades"],
                "trustScore": profile["trustScore"],
            }
        },
    )
    active_rows = await col.find(
        {"sellerAuthId": seller_auth_oid, "status": "ACTIVE", "isDeleted": {"$ne": True}}
    ).to_list(length=50)
    for doc in active_rows:
        fire_and_forget(index_listing_in_typesense(doc))


async def create_listing(
    user_data: AuthUserPayload, payload: dict[str, Any]
) -> dict[str, Any]:
    auth_oid = _oid(user_data["authId"], "authId")
    user_oid = _oid(user_data["userId"], "userId")

    active_ban = await get_active_coin_ban_for_auth(auth_oid)
    if active_ban:
        raise ApiError(
            status.FORBIDDEN,
            f"Marketplace restricted: {active_ban.get('reason', 'Policy violation')}",
        )

    user_doc = await User.get_pymongo_collection().find_one(
        {"authId": auth_oid, "isDeleted": {"$ne": True}},
        {"_id": 1, "name": 1, "profile_image": 1},
    )
    seller_name = (user_doc or {}).get("name") or "Player"
    seller_image = (user_doc or {}).get("profile_image")
    trust = await compute_seller_trust_profile(auth_oid)
    login_types = list(payload.get("loginTypes") or [])
    login_type_str = payload.get("loginType") or (
        ", ".join(login_types) if login_types else None
    )

    listing = MarketplaceListing(
        sellerAuthId=auth_oid,
        sellerUserId=user_oid,
        sellerName=seller_name,
        sellerImage=seller_image,
        sellerRatingAvg=trust["ratingAvg"],
        sellerRatingCount=trust["ratingCount"],
        sellerCompletedTrades=trust["completedTrades"],
        trustScore=trust["trustScore"],
        title=payload["title"],
        tags=payload["tags"],
        gamePlanImage=payload["gamePlanImage"],
        extraImages=payload.get("extraImages") or [],
        description=payload["description"],
        priceType=payload["priceType"],
        priceCoins=int(payload["priceCoins"]),
        teamStrength=payload.get("teamStrength"),
        division=payload.get("division"),
        loginTypes=login_types,
        loginType=login_type_str,
        status="ACTIVE",
    )
    await listing.insert()
    raw_doc = listing.model_dump(by_alias=True)
    fire_and_forget(index_listing_in_typesense(raw_doc))
    return serialize(raw_doc)


async def list_marketplace(query_params: dict[str, Any]) -> dict[str, Any]:
    q = str(query_params.get("q") or query_params.get("search") or "").strip()
    price_type = str(query_params.get("priceType") or "").strip().upper() or None
    tag = str(query_params.get("tag") or "").strip() or None
    sort = str(query_params.get("sort") or "recommended").strip()
    status_filter = str(query_params.get("status") or "ACTIVE").strip().upper()
    if status_filter not in ("ACTIVE", "SOLD", "IN_ESCROW"):
        status_filter = "ACTIVE"

    min_price = int(query_params["minPrice"]) if query_params.get("minPrice") else None
    max_price = int(query_params["maxPrice"]) if query_params.get("maxPrice") else None
    page = max(1, int(query_params.get("page") or 1))
    limit = max(1, min(50, int(query_params.get("limit") or 20)))

    return await search_listings(
        q=q,
        price_type=price_type,
        min_price=min_price,
        max_price=max_price,
        tag=tag,
        sort=sort,
        page=page,
        limit=limit,
        status_filter=status_filter,
    )


async def get_my_listings(
    user_data: AuthUserPayload, query_params: dict[str, Any]
) -> dict[str, Any]:
    auth_oid = _oid(user_data["authId"], "authId")
    page = max(1, int(query_params.get("page") or 1))
    limit = max(1, min(50, int(query_params.get("limit") or 20)))
    skip = (page - 1) * limit

    filt: dict[str, Any] = {"sellerAuthId": auth_oid, "isDeleted": {"$ne": True}}
    if query_params.get("status"):
        filt["status"] = str(query_params["status"]).strip().upper()

    col = MarketplaceListing.get_pymongo_collection()
    rows = (
        await col.find(filt)
        .sort([("createdAt", -1), ("_id", -1)])
        .skip(skip)
        .limit(limit)
        .to_list(length=limit)
    )
    total = await col.count_documents(filt)
    total_page = max(1, (total + limit - 1) // limit) if total > 0 else 1
    user_doc = await User.get_pymongo_collection().find_one(
        {"authId": auth_oid}, {"name": 1, "profile_image": 1}
    )
    items = [serialize(r) for r in rows]
    if user_doc:
        for item in items:
            if user_doc.get("name"):
                item["sellerName"] = user_doc["name"]
            item["sellerImage"] = user_doc.get("profile_image")
    return {
        "data": items,
        "meta": {"page": page, "limit": limit, "total": total, "totalPage": total_page},
    }


async def get_listing_detail(listing_id: str) -> dict[str, Any]:
    oid = _oid(listing_id, "listingId")
    doc = await MarketplaceListing.get_pymongo_collection().find_one(
        {"_id": oid, "isDeleted": {"$ne": True}}
    )
    if not doc:
        raise ApiError(status.NOT_FOUND, "Listing not found")

    seller_profile = await User.get_pymongo_collection().find_one(
        {"authId": doc["sellerAuthId"]},
        {"name": 1, "profile_image": 1, "isOnline": 1},
    )
    trust = await compute_seller_trust_profile(doc["sellerAuthId"])
    out = serialize(doc)
    if seller_profile:
        out["sellerName"] = seller_profile.get("name") or out.get("sellerName")
        out["sellerImage"] = seller_profile.get("profile_image")
        out["sellerIsOnline"] = bool(seller_profile.get("isOnline", False))
    out["sellerRatingAvg"] = trust["ratingAvg"]
    out["sellerRatingCount"] = trust["ratingCount"]
    out["sellerCompletedTrades"] = trust["completedTrades"]
    out["trustScore"] = trust["trustScore"]
    out["isSoldOrReserved"] = doc.get("status") in ("IN_ESCROW", "SOLD")
    return out


async def update_listing(
    user_data: AuthUserPayload, listing_id: str, payload: dict[str, Any]
) -> dict[str, Any]:
    oid = _oid(listing_id, "listingId")
    auth_oid = _oid(user_data["authId"], "authId")

    existing = await MarketplaceListing.get_pymongo_collection().find_one(
        {"_id": oid, "isDeleted": {"$ne": True}}
    )
    if not existing:
        raise ApiError(status.NOT_FOUND, "Listing not found")
    if existing["sellerAuthId"] != auth_oid:
        raise ApiError(status.FORBIDDEN, "Only the seller can update this listing")
    if existing["status"] in ("IN_ESCROW", "SOLD", "SUSPENDED_BY_BAN"):
        raise ApiError(
            status.CONFLICT,
            f"Cannot modify listing while status is {existing['status']}",
        )

    updates = {k: v for k, v in payload.items() if v is not None}
    if not updates:
        return serialize(existing)
    updates["updatedAt"] = utcnow()

    updated = await MarketplaceListing.get_pymongo_collection().find_one_and_update(
        {"_id": oid, "sellerAuthId": auth_oid, "status": existing["status"]},
        {"$set": updates},
        return_document=True,
    )
    if not updated:
        raise ApiError(status.CONFLICT, "Listing state changed concurrently")

    if updated["status"] == "ACTIVE":
        fire_and_forget(index_listing_in_typesense(updated))
    else:
        fire_and_forget(remove_listing_from_typesense(str(oid)))
    return serialize(updated)


async def suspend_listings_for_banned_user(target_auth_oid: ObjectId) -> list[str]:
    """Hides active listings immediately when an admin bans or suspends a user."""
    col = MarketplaceListing.get_pymongo_collection()
    rows = await col.find(
        {
            "sellerAuthId": target_auth_oid,
            "status": "ACTIVE",
            "isDeleted": {"$ne": True},
        },
        {"_id": 1},
    ).to_list(length=500)
    if not rows:
        return []
    ids = [r["_id"] for r in rows]
    await col.update_many(
        {"_id": {"$in": ids}},
        {"$set": {"status": "SUSPENDED_BY_BAN", "updatedAt": utcnow()}},
    )
    for oid in ids:
        fire_and_forget(remove_listing_from_typesense(str(oid)))
    return [str(oid) for oid in ids]
