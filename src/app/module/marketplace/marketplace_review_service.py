"""Lifetime Editable Mutual Reviews for Completed Marketplace Trades."""

from __future__ import annotations

from typing import Any

from bson import ObjectId
from pymongo import ReturnDocument

from src.app.module.marketplace.marketplace_model import (
    MarketplaceOrder,
    MarketplaceReview,
)
from src.app.module.marketplace.marketplace_service import (
    refresh_seller_trust_scores,
)
from src.app.module.user.user_model import User
from src.error.api_error import ApiError
from src.types.auth_types import AuthUserPayload
from src.util.base_document import utcnow
from src.util.enum import EnumNotificationType
from src.util.fire_and_forget import fire_and_forget
from src.util.http_status import status
from src.util.logger import logger
from src.util.post_notification import post_notification, resolve_profile_user_ids
from src.util.serialize import serialize

COMPLETED_ORDER_STATUSES = ("COMPLETED", "AUTO_RELEASED", "SPLIT_RESOLVED")


def _oid(val: Any, label: str = "ID") -> ObjectId:
    try:
        return ObjectId(str(val))
    except Exception as exc:
        raise ApiError(status.BAD_REQUEST, f"Invalid {label} format") from exc


async def _notify_review_received(
    *,
    reviewer_auth_oid: ObjectId,
    reviewer_user_id: str,
    target_auth_oid: ObjectId,
    order_id: ObjectId,
    rating: int,
    was_edited: bool,
) -> None:
    try:
        reviewer_doc = await User.get_pymongo_collection().find_one(
            {"authId": reviewer_auth_oid}, {"name": 1}
        )
        reviewer_name = (reviewer_doc or {}).get("name") or "A trader"
        profile_map = await resolve_profile_user_ids([str(target_auth_oid)])
        target_user_id = profile_map.get(str(target_auth_oid))
        if not target_user_id:
            return
        await post_notification(
            title="Trade Review Updated" if was_edited else "New Trade Review",
            message=f"{reviewer_name} rated your Buy & Sell trade {rating}/5 stars.",
            to_id=target_user_id,
            sender_id=reviewer_user_id,
            notification_type=EnumNotificationType.MARKETPLACE,
            data={
                "type": "marketplace_review",
                "targetAuthId": str(target_auth_oid),
                "orderId": str(order_id),
                "rating": str(rating),
            },
        )
    except Exception as exc:
        logger.warning(f"Non-critical marketplace review notification skipped: {exc}")


async def upsert_lifetime_review(
    user_data: AuthUserPayload, target_auth_id: str, payload: dict[str, Any]
) -> dict[str, Any]:
    reviewer_auth_oid = _oid(user_data["authId"], "authId")
    target_auth_oid = _oid(target_auth_id, "targetAuthId")

    if reviewer_auth_oid == target_auth_oid:
        raise ApiError(status.BAD_REQUEST, "You cannot review yourself")

    # Verify at least one completed trade between reviewer and target
    completed_order = await MarketplaceOrder.get_pymongo_collection().find_one(
        {
            "status": {"$in": list(COMPLETED_ORDER_STATUSES)},
            "$or": [
                {"buyerAuthId": reviewer_auth_oid, "sellerAuthId": target_auth_oid},
                {"sellerAuthId": reviewer_auth_oid, "buyerAuthId": target_auth_oid},
            ],
        },
        sort=[("createdAt", -1)],
    )
    if not completed_order:
        raise ApiError(
            status.FORBIDDEN,
            "You can leave or edit a review only after completing a Buy & Sell deal with this user.",
        )

    role_context = (
        "BUYER_TO_SELLER"
        if completed_order["buyerAuthId"] == reviewer_auth_oid
        else "SELLER_TO_BUYER"
    )
    rating = int(payload["rating"])
    comment = str(payload["comment"]).strip()
    now = utcnow()

    existing = await MarketplaceReview.get_pymongo_collection().find_one(
        {"reviewerAuthId": reviewer_auth_oid, "targetAuthId": target_auth_oid}
    )

    if existing:
        doc = await MarketplaceReview.get_pymongo_collection().find_one_and_update(
            {"_id": existing["_id"]},
            {
                "$set": {
                    "lastOrderId": completed_order["_id"],
                    "roleContext": role_context,
                    "rating": rating,
                    "comment": comment,
                    "updatedAt": now,
                },
                "$inc": {"editCount": 1},
            },
            return_document=ReturnDocument.AFTER,
        )
    else:
        review = MarketplaceReview(
            reviewerAuthId=reviewer_auth_oid,
            targetAuthId=target_auth_oid,
            lastOrderId=completed_order["_id"],
            roleContext=role_context,
            rating=rating,
            comment=comment,
            editCount=0,
        )
        await review.insert()
        doc = review.model_dump(by_alias=True)

    await refresh_seller_trust_scores(target_auth_oid)

    fire_and_forget(
        _notify_review_received(
            reviewer_auth_oid=reviewer_auth_oid,
            reviewer_user_id=str(user_data.get("userId") or ""),
            target_auth_oid=target_auth_oid,
            order_id=completed_order["_id"],
            rating=rating,
            was_edited=bool(existing is not None),
        )
    )

    out = serialize(doc)
    out["wasEdited"] = bool(existing is not None)
    return out


async def get_reviews_for_user(
    target_auth_id: str,
    viewer_auth_id: str | None = None,
    page: int = 1,
    limit: int = 20,
) -> dict[str, Any]:
    target_auth_oid = _oid(target_auth_id, "targetAuthId")
    page = max(1, page)
    limit = max(1, min(50, limit))
    skip = (page - 1) * limit

    col = MarketplaceReview.get_pymongo_collection()
    rows = (
        await col.find({"targetAuthId": target_auth_oid})
        .sort([("updatedAt", -1), ("_id", -1)])
        .skip(skip)
        .limit(limit)
        .to_list(length=limit)
    )
    total = await col.count_documents({"targetAuthId": target_auth_oid})

    reviewer_ids = [r["reviewerAuthId"] for r in rows]
    reviewer_map: dict[str, dict[str, Any]] = {}
    if reviewer_ids:
        users = (
            await User.get_pymongo_collection()
            .find({"authId": {"$in": reviewer_ids}}, {"authId": 1, "name": 1, "profile_image": 1})
            .to_list(length=len(reviewer_ids))
        )
        reviewer_map = {str(u["authId"]): u for u in users}

    agg = await col.aggregate(
        [
            {"$match": {"targetAuthId": target_auth_oid}},
            {"$group": {"_id": "$targetAuthId", "avg": {"$avg": "$rating"}, "count": {"$sum": 1}}},
        ]
    )
    agg_rows = await agg.to_list(length=1)
    rating_avg = round(float(agg_rows[0]["avg"]), 2) if agg_rows else 0.0
    rating_count = int(agg_rows[0]["count"]) if agg_rows else 0

    my_review = None
    can_review = False
    if viewer_auth_id and ObjectId.is_valid(viewer_auth_id) and viewer_auth_id != str(target_auth_oid):
        viewer_oid = ObjectId(viewer_auth_id)
        mine = await col.find_one(
            {"reviewerAuthId": viewer_oid, "targetAuthId": target_auth_oid}
        )
        if mine:
            my_review = serialize(mine)
        eligible = await MarketplaceOrder.get_pymongo_collection().find_one(
            {
                "status": {"$in": list(COMPLETED_ORDER_STATUSES)},
                "$or": [
                    {"buyerAuthId": viewer_oid, "sellerAuthId": target_auth_oid},
                    {"sellerAuthId": viewer_oid, "buyerAuthId": target_auth_oid},
                ],
            },
            {"_id": 1},
        )
        can_review = bool(eligible)

    data = []
    for r in rows:
        item = serialize(r)
        prof = reviewer_map.get(str(r["reviewerAuthId"])) or {}
        item["reviewerName"] = prof.get("name") or "Player"
        item["reviewerImage"] = prof.get("profile_image")
        data.append(item)

    return {
        "summary": {
            "ratingAvg": rating_avg,
            "ratingCount": rating_count,
            "canReview": can_review,
            "myReview": my_review,
        },
        "data": data,
        "meta": {
            "page": page,
            "limit": limit,
            "total": total,
            "totalPage": max(1, (total + limit - 1) // limit),
        },
    }
