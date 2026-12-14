from __future__ import annotations

import asyncio
import re
from typing import Any

from bson import ObjectId
from pydantic import ValidationError
from pymongo import ReturnDocument
from pymongo.asynchronous.client_session import AsyncClientSession
from pymongo.errors import DuplicateKeyError

from src.app.module.feedback.feedback_model import Feedback, FeedbackVote
from src.app.module.feedback.feedback_validation import (
    FEEDBACK_FLOW_CONFIG,
    AdminUpdateFeedbackBody,
    CreateFeedbackBody,
)
from src.app.module.user.user_model import User
from src.app.module.wallet.wallet_ledger_service import run_in_transaction
from src.builder.query_builder import QueryParams
from src.connection.connect_redis import get_redis_client
from src.error.api_error import ApiError
from src.types.auth_types import AuthUserPayload
from src.util.base_document import utcnow
from src.util.cloudinary import generate_upload_signature
from src.util.enum import EnumNotificationType, EnumUserRole
from src.util.fire_and_forget import fire_and_forget
from src.util.http_status import status
from src.util.post_notification import post_notification
from src.util.serialize import serialize
from src.util.validate_fields import validate_fields

FEEDBACK_PHOTO_TRANSFORM = "c_limit,w_1280,h_1280,f_auto,q_auto"
FEEDBACK_PHOTO_MAX_BYTES = 10 * 1024 * 1024
REGEX_META = re.compile(r"([.*+?^${}()|\[\]\\])")
VALID_CATEGORIES = {c["id"] for c in FEEDBACK_FLOW_CONFIG["categories"]}


def _oid(val: Any, label: str = "feedbackId") -> ObjectId:
    raw = str(val or "").strip()
    if not ObjectId.is_valid(raw):
        raise ApiError(status.BAD_REQUEST, f"Invalid {label} format")
    return ObjectId(raw)


def _is_admin(user_data: AuthUserPayload) -> bool:
    return user_data.get("role") in (EnumUserRole.ADMIN, EnumUserRole.SUPER_ADMIN)


def get_feedback_flow() -> dict[str, Any]:
    return FEEDBACK_FLOW_CONFIG


async def get_upload_signature() -> dict[str, Any]:
    sig = generate_upload_signature(
        folder="efootball/feedback",
        transformation=FEEDBACK_PHOTO_TRANSFORM,
    )
    sig["maxFileSizeBytes"] = FEEDBACK_PHOTO_MAX_BYTES
    sig["assetType"] = "feedback_screenshot"
    return sig


async def _enforce_submission_rate_limit(auth_id_str: str) -> None:
    """Prevents feedback flooding without failing open requests when Redis is down."""
    client = get_redis_client()
    if client is None:
        return
    try:
        cooldown_key = f"cache:fb_cooldown:{auth_id_str}"
        acquired = await client.set(cooldown_key, "1", nx=True, ex=20)
        if not acquired:
            raise ApiError(
                status.TOO_MANY_REQUESTS,
                "Please wait a few seconds before submitting another feedback.",
            )
        hour_key = f"cache:fb_hourly:{auth_id_str}"
        count = await client.incr(hour_key)
        if count == 1:
            await client.expire(hour_key, 3600)
        if count > 8:
            raise ApiError(
                status.TOO_MANY_REQUESTS,
                "Feedback submission limit reached for this hour. Please try again later.",
            )
    except ApiError:
        raise
    except Exception:
        return


async def _hydrate_feedback_docs(
    docs: list[dict[str, Any]],
    viewer_auth_oid: ObjectId | None,
    *,
    viewer_user_oid: ObjectId | None = None,
    is_admin: bool = False,
) -> list[dict[str, Any]]:
    if not docs:
        return []

    auth_oids = list({d["authId"] for d in docs if d.get("authId")})
    fb_oids = [d["_id"] for d in docs if d.get("_id")]

    user_task = (
        User.get_pymongo_collection()
        .find({"authId": {"$in": auth_oids}}, {"_id": 1, "authId": 1, "name": 1, "profile_image": 1})
        .to_list(length=len(auth_oids))
        if auth_oids
        else asyncio.sleep(0, result=[])
    )
    votes_task = (
        FeedbackVote.get_pymongo_collection()
        .find(
            {"authId": viewer_auth_oid, "feedbackId": {"$in": fb_oids}},
            {"feedbackId": 1},
        )
        .to_list(length=len(fb_oids))
        if viewer_auth_oid and fb_oids
        else asyncio.sleep(0, result=[])
    )

    user_rows, vote_rows = await asyncio.gather(user_task, votes_task)
    user_map = {str(u["authId"]): u for u in user_rows}
    voted_ids = {str(v["feedbackId"]) for v in vote_rows}

    out: list[dict[str, Any]] = []
    for raw in docs:
        item = serialize(raw)
        fb_auth_id = str(raw.get("authId") or "")
        is_mine = bool(
            (viewer_auth_oid and fb_auth_id == str(viewer_auth_oid))
            or (viewer_user_oid and str(raw.get("user") or "") == str(viewer_user_oid))
        )
        author = user_map.get(fb_auth_id)
        item["authorName"] = (author or {}).get("name") or raw.get("name") or "Player"
        item["authorAvatar"] = (author or {}).get("profile_image")
        item["hasVoted"] = str(raw["_id"]) in voted_ids
        item["isMine"] = is_mine
        item["voteCount"] = max(0, int(raw.get("voteCount") or 0))
        if not is_admin and not is_mine:
            item.pop("email", None)
        out.append(item)
    return out


async def post_feedback(
    user_data: AuthUserPayload | None, payload: dict[str, Any]
) -> dict[str, Any]:
    try:
        validated = CreateFeedbackBody(**payload)
    except ValidationError as exc:
        msg = exc.errors()[0].get("msg", "Invalid feedback payload") if exc.errors() else "Invalid feedback"
        raise ApiError(status.BAD_REQUEST, msg) from exc

    user_doc: dict[str, Any] | None = None
    auth_oid: ObjectId | None = None
    user_oid: ObjectId | None = None

    if user_data:
        auth_oid = _oid(user_data["authId"], "authId")
        user_oid = _oid(user_data["userId"], "userId")
        await _enforce_submission_rate_limit(str(auth_oid))
        user_doc = await User.get_pymongo_collection().find_one(
            {"_id": user_oid},
            {"_id": 1, "authId": 1, "name": 1, "email": 1},
        )
        if not user_doc:
            raise ApiError(status.NOT_FOUND, "User profile not found")
        visibility = validated.visibility
        image_url = validated.imageUrl
        name = str(user_doc.get("name") or "Player")
        email = str(user_doc.get("email") or user_data.get("email") or "")
    else:
        if not validated.name or not validated.email:
            raise ApiError(status.BAD_REQUEST, "name and email are required")
        visibility = "private"
        image_url = None
        name = validated.name.strip()
        email = validated.email.strip()

    subject = validated.subject or validated.feedback[:80].strip()
    follow_ups = [item.model_dump() for item in validated.followUpAnswers]

    feedback = Feedback(
        user=user_oid,
        authId=auth_oid,
        name=name,
        email=email,
        category=validated.category,
        subject=subject,
        feedback=validated.feedback,
        followUpAnswers=follow_ups,
        visibility=visibility,
        imageUrl=image_url,
        voteCount=0,
        status="PENDING",
        appVersion=validated.appVersion,
        platform=validated.platform,
    )
    await feedback.insert()

    fb_id = str(feedback.id)
    if user_data and user_oid:
        fire_and_forget(
            post_notification(
                title="Feedback Received",
                message="Thank you! Your feedback has been recorded for review.",
                to_id=str(user_oid),
                notification_type=EnumNotificationType.SYSTEM,
                data={"type": "feedback", "feedbackId": fb_id},
            )
        )

    fire_and_forget(
        post_notification(
            title=f"New {visibility.title()} Feedback",
            message=f"{name}: {subject[:90]}",
            to_id=None,
            notification_type=EnumNotificationType.SYSTEM,
            data={
                "type": "feedback",
                "feedbackId": fb_id,
                "visibility": visibility,
                "category": validated.category,
            },
        )
    )

    result = serialize(feedback.model_dump(by_alias=True))
    result["authorName"] = name
    result["hasVoted"] = False
    result["isMine"] = True
    return result


async def list_public_feedbacks(
    user_data: AuthUserPayload, query: QueryParams
) -> dict[str, Any]:
    viewer_auth_oid = _oid(user_data["authId"], "authId")
    viewer_user_oid = _oid(user_data["userId"], "userId")
    page = max(1, int(query.get("page") or 1))
    limit = max(1, min(30, int(query.get("limit") or 15)))
    sort_mode = str(query.get("sort") or "top").lower()
    category = str(query.get("category") or "").strip()

    public_scope: dict[str, Any] = {"visibility": "public", "isDeleted": {"$ne": True}}
    flt: dict[str, Any] = dict(public_scope)
    if category in VALID_CATEGORIES:
        flt["category"] = category

    sort_spec = (
        [("createdAt", -1), ("_id", -1)]
        if sort_mode == "newest"
        else [("voteCount", -1), ("createdAt", -1), ("_id", -1)]
    )

    col = Feedback.get_pymongo_collection()
    skip = (page - 1) * limit
    public_total_task = (
        col.count_documents(public_scope)
        if "category" in flt
        else asyncio.sleep(0, result=None)
    )
    docs, total, raw_categories, extra_public_total = await asyncio.gather(
        col.find(flt).sort(sort_spec).skip(skip).limit(limit).to_list(length=limit),
        col.count_documents(flt),
        col.distinct("category", public_scope),
        public_total_task,
    )

    available_categories = sorted(
        {str(c).strip() for c in (raw_categories or []) if c in VALID_CATEGORIES}
    )
    public_total = extra_public_total if extra_public_total is not None else total

    hydrated = await _hydrate_feedback_docs(
        docs,
        viewer_auth_oid,
        viewer_user_oid=viewer_user_oid,
        is_admin=_is_admin(user_data),
    )
    total_page = max(1, (total + limit - 1) // limit)
    return {
        "feedback": hydrated,
        "meta": {
            "page": page,
            "limit": limit,
            "total": total,
            "totalPage": total_page,
            "publicTotal": public_total,
            "availableCategories": available_categories,
        },
    }


async def get_my_feedback(
    user_data: AuthUserPayload, query: QueryParams | None = None
) -> dict[str, Any]:
    q = query or {}
    auth_oid = _oid(user_data["authId"], "authId")
    user_oid = _oid(user_data["userId"], "userId")
    page = max(1, int(q.get("page") or 1))
    limit = max(1, min(50, int(q.get("limit") or 20)))

    flt: dict[str, Any] = {
        "$or": [{"authId": auth_oid}, {"user": user_oid}],
        "isDeleted": {"$ne": True},
    }
    col = Feedback.get_pymongo_collection()
    skip = (page - 1) * limit
    docs, total = await asyncio.gather(
        col.find(flt).sort([("createdAt", -1), ("_id", -1)]).skip(skip).limit(limit).to_list(length=limit),
        col.count_documents(flt),
    )
    hydrated = await _hydrate_feedback_docs(
        docs, auth_oid, viewer_user_oid=user_oid, is_admin=_is_admin(user_data)
    )
    total_page = max(1, (total + limit - 1) // limit)
    return {
        "count": total,
        "feedback": hydrated,
        "meta": {
            "page": page,
            "limit": limit,
            "total": total,
            "totalPage": total_page,
        },
    }


async def get_feedback(
    user_data: AuthUserPayload, query: dict[str, Any]
) -> dict[str, Any]:
    validate_fields(query, ["feedbackId"])
    fb_oid = _oid(query["feedbackId"], "feedbackId")
    viewer_auth_oid = _oid(user_data["authId"], "authId")
    viewer_user_oid = _oid(user_data["userId"], "userId")
    is_admin = _is_admin(user_data)

    doc = await Feedback.get_pymongo_collection().find_one(
        {"_id": fb_oid, "isDeleted": {"$ne": True}}
    )
    if not doc:
        raise ApiError(status.NOT_FOUND, "Feedback not found")

    is_owner = (
        doc.get("authId") == viewer_auth_oid or doc.get("user") == viewer_user_oid
    )
    if doc.get("visibility", "private") != "public" and not is_owner and not is_admin:
        raise ApiError(status.FORBIDDEN, "You do not have access to this private feedback")

    hydrated = await _hydrate_feedback_docs(
        [doc], viewer_auth_oid, viewer_user_oid=viewer_user_oid, is_admin=is_admin
    )
    return hydrated[0]


async def toggle_feedback_vote(
    user_data: AuthUserPayload, feedback_id: str
) -> dict[str, Any]:
    """Atomically toggles an authenticated user's upvote on a public feedback entry."""
    fb_oid = _oid(feedback_id, "feedbackId")
    auth_oid = _oid(user_data["authId"], "authId")
    user_oid = _oid(user_data["userId"], "userId")

    fb_col = Feedback.get_pymongo_collection()
    vote_col = FeedbackVote.get_pymongo_collection()

    target = await fb_col.find_one(
        {"_id": fb_oid, "isDeleted": {"$ne": True}},
        {"_id": 1, "visibility": 1, "voteCount": 1},
    )
    if not target:
        raise ApiError(status.NOT_FOUND, "Feedback not found")
    if target.get("visibility") != "public":
        raise ApiError(status.FORBIDDEN, "Voting is only allowed on public feedback")

    async def _tx(session: AsyncClientSession | None) -> dict[str, Any]:
        now = utcnow()
        deleted_vote = await vote_col.find_one_and_delete(
            {"feedbackId": fb_oid, "authId": auth_oid},
            session=session,
        )
        if deleted_vote:
            updated_fb = await fb_col.find_one_and_update(
                {"_id": fb_oid, "voteCount": {"$gt": 0}},
                {"$inc": {"voteCount": -1}, "$set": {"updatedAt": now}},
                return_document=ReturnDocument.AFTER,
                session=session,
            )
            if not updated_fb:
                updated_fb = await fb_col.find_one({"_id": fb_oid}, {"voteCount": 1}, session=session)
            return {
                "feedbackId": str(fb_oid),
                "hasVoted": False,
                "voteCount": max(0, int((updated_fb or {}).get("voteCount") or 0)),
            }

        try:
            await vote_col.insert_one(
                {
                    "feedbackId": fb_oid,
                    "authId": auth_oid,
                    "userId": user_oid,
                    "isDeleted": False,
                    "deletedAt": None,
                    "createdAt": now,
                    "updatedAt": now,
                },
                session=session,
            )
        except DuplicateKeyError:
            cur = await fb_col.find_one({"_id": fb_oid}, {"voteCount": 1}, session=session)
            return {
                "feedbackId": str(fb_oid),
                "hasVoted": True,
                "voteCount": max(0, int((cur or {}).get("voteCount") or 0)),
            }

        updated_fb = await fb_col.find_one_and_update(
            {"_id": fb_oid},
            {"$inc": {"voteCount": 1}, "$set": {"updatedAt": now}},
            return_document=ReturnDocument.AFTER,
            session=session,
        )
        return {
            "feedbackId": str(fb_oid),
            "hasVoted": True,
            "voteCount": max(0, int((updated_fb or {}).get("voteCount") or 1)),
        }

    return await run_in_transaction(_tx)


async def get_all_feedbacks(
    user_data: AuthUserPayload, query: QueryParams
) -> dict[str, Any]:
    is_admin = _is_admin(user_data)
    viewer_auth_oid = _oid(user_data["authId"], "authId")
    viewer_user_oid = _oid(user_data["userId"], "userId")

    page = max(1, int(query.get("page") or 1))
    limit = max(1, min(50, int(query.get("limit") or 25)))
    sort_mode = str(query.get("sort") or "newest").lower()

    flt: dict[str, Any] = {"isDeleted": {"$ne": True}}
    if not is_admin:
        flt["$or"] = [{"authId": viewer_auth_oid}, {"user": viewer_user_oid}]

    visibility = str(query.get("visibility") or "").strip().lower()
    if visibility in ("public", "private"):
        flt["visibility"] = visibility
    category = str(query.get("category") or "").strip()
    if category in VALID_CATEGORIES:
        flt["category"] = category
    fb_status = str(query.get("status") or "").strip().upper()
    if fb_status in ("PENDING", "PLANNED", "IN_PROGRESS", "RESOLVED", "CLOSED"):
        flt["status"] = fb_status

    search_term = str(query.get("searchTerm") or "").strip()
    if search_term:
        escaped = REGEX_META.sub(r"\\\1", search_term)
        flt["$and"] = [
            {
                "$or": [
                    {"subject": {"$regex": escaped, "$options": "i"}},
                    {"feedback": {"$regex": escaped, "$options": "i"}},
                    {"name": {"$regex": escaped, "$options": "i"}},
                ]
            }
        ]

    sort_spec = (
        [("voteCount", -1), ("createdAt", -1), ("_id", -1)]
        if sort_mode == "top"
        else [("createdAt", -1), ("_id", -1)]
    )

    col = Feedback.get_pymongo_collection()
    skip = (page - 1) * limit
    docs, total = await asyncio.gather(
        col.find(flt).sort(sort_spec).skip(skip).limit(limit).to_list(length=limit),
        col.count_documents(flt),
    )
    hydrated = await _hydrate_feedback_docs(
        docs, viewer_auth_oid, viewer_user_oid=viewer_user_oid, is_admin=is_admin
    )
    total_page = max(1, (total + limit - 1) // limit)
    return {
        "meta": {
            "page": page,
            "limit": limit,
            "total": total,
            "totalPage": total_page,
        },
        "feedback": hydrated,
    }


async def update_feedback_with_reply(
    user_data: AuthUserPayload, payload: dict[str, Any]
) -> dict[str, Any]:
    try:
        validated = AdminUpdateFeedbackBody(**payload)
    except ValidationError as exc:
        msg = exc.errors()[0].get("msg", "Invalid update payload") if exc.errors() else "Invalid update"
        raise ApiError(status.BAD_REQUEST, msg) from exc

    fb_oid = _oid(validated.feedbackId, "feedbackId")
    admin_auth_oid = _oid(user_data["authId"], "admin authId")
    now = utcnow()

    existing = await Feedback.get_pymongo_collection().find_one(
        {"_id": fb_oid, "isDeleted": {"$ne": True}}
    )
    if not existing:
        raise ApiError(status.NOT_FOUND, "Feedback not found")

    updates: dict[str, Any] = {"updatedAt": now}
    if validated.reply is not None:
        updates["reply"] = validated.reply
        updates["repliedBy"] = admin_auth_oid
        updates["repliedAt"] = now
    if validated.status is not None:
        updates["status"] = validated.status
    elif validated.reply is not None and existing.get("status") == "PENDING":
        updates["status"] = "RESOLVED"
    if validated.visibility is not None:
        updates["visibility"] = validated.visibility

    updated = await Feedback.get_pymongo_collection().find_one_and_update(
        {"_id": fb_oid},
        {"$set": updates},
        return_document=ReturnDocument.AFTER,
    )
    if not updated:
        raise ApiError(status.NOT_FOUND, "Feedback not found")

    if updated.get("user") and (validated.reply is not None or validated.status is not None):
        status_label = str(updated.get("status") or "UPDATED").replace("_", " ").title()
        msg = (
            f"Admin replied to your feedback: {validated.reply[:100]}"
            if validated.reply is not None
            else f"Your feedback status was updated to {status_label}."
        )
        fire_and_forget(
            post_notification(
                title="Feedback Updated",
                message=msg,
                to_id=str(updated["user"]),
                sender_id=str(user_data.get("userId") or ""),
                notification_type=EnumNotificationType.SYSTEM,
                data={"type": "feedback", "feedbackId": str(fb_oid)},
            )
        )

    hydrated = await _hydrate_feedback_docs([updated], admin_auth_oid, is_admin=True)
    return hydrated[0]


async def delete_feedback(
    user_data: AuthUserPayload, payload: dict[str, Any]
) -> dict[str, Any]:
    validate_fields(payload, ["feedbackId"])
    fb_oid = _oid(payload["feedbackId"], "feedbackId")
    viewer_auth_oid = _oid(user_data["authId"], "authId")
    viewer_user_oid = _oid(user_data["userId"], "userId")
    is_admin = _is_admin(user_data)

    query: dict[str, Any] = {"_id": fb_oid, "isDeleted": {"$ne": True}}
    if not is_admin:
        query["$or"] = [{"authId": viewer_auth_oid}, {"user": viewer_user_oid}]

    now = utcnow()
    deleted = await Feedback.get_pymongo_collection().find_one_and_update(
        query,
        {"$set": {"isDeleted": True, "deletedAt": now, "updatedAt": now}},
        return_document=ReturnDocument.AFTER,
    )
    if not deleted:
        raise ApiError(status.NOT_FOUND, "Feedback not found or access denied")

    return {"acknowledged": True, "deletedCount": 1}


class FeedbackService:
    get_feedback_flow = staticmethod(get_feedback_flow)
    get_upload_signature = staticmethod(get_upload_signature)
    post_feedback = staticmethod(post_feedback)
    list_public_feedbacks = staticmethod(list_public_feedbacks)
    get_feedback = staticmethod(get_feedback)
    get_my_feedback = staticmethod(get_my_feedback)
    toggle_feedback_vote = staticmethod(toggle_feedback_vote)
    get_all_feedbacks = staticmethod(get_all_feedbacks)
    update_feedback_with_reply = staticmethod(update_feedback_with_reply)
    delete_feedback = staticmethod(delete_feedback)
