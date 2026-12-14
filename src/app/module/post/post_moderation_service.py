"""Post Moderation, Reporting, and Post Like Service."""

import re
from typing import Any

from beanie import PydanticObjectId
from bson import ObjectId
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from src.app.module.post.post_interaction_model import PostLike
from src.app.module.post.post_model import Post
from src.app.module.post.post_rank_service import record_user_affinity
from src.app.module.post.post_report_model import PostReport
from src.app.module.post.post_utils import (
    _oid,
    _resolve_author_summary,
    _serialize_post,
)
from src.app.module.referral.promo_sparks_service import (
    award_post_like_sparks,
    clawback_promo_rewards_for_post,
)
from src.app.module.user.author_sync_service import hydrate_posts_authors
from src.app.module.user.user_model import User
from src.app.module.user.user_social_service import invalidate_activity_summary
from src.error.api_error import ApiError
from src.types.auth_types import AuthUserPayload
from src.util.base_document import utcnow
from src.util.enum import EnumNotificationType
from src.util.fire_and_forget import fire_and_forget
from src.util.http_status import status
from src.util.media_storage import delete_media
from src.util.post_notification import (
    post_notification,
    resolve_profile_user_ids,
    should_send_dedup_notification,
)


async def get_admin_posts(query_params: dict[str, Any]) -> dict[str, Any]:
    """Admin paginated post explorer with active/reported/deleted/all status."""
    status_filter = str(query_params.get("status", "active")).strip().lower()
    filter_query: dict[str, Any] = {}
    sort_spec: list[tuple[str, int]] = [("_id", -1)]
    if status_filter == "active":
        filter_query["isDeleted"] = {"$ne": True}
    elif status_filter == "reported":
        filter_query["isDeleted"] = {"$ne": True}
        filter_query["reportCount"] = {"$gt": 0}
        sort_spec = [("reportCount", -1), ("_id", -1)]
    elif status_filter == "deleted":
        filter_query["isDeleted"] = True

    tag = str(query_params.get("tag", "")).strip().lstrip("#").lower()
    if tag:
        filter_query["tags"] = tag

    author_id = str(query_params.get("authorId", "")).strip()
    if author_id:
        filter_query["authorId"] = _oid(author_id)

    search = str(query_params.get("search", "")).strip()
    if search:
        regex = {"$regex": re.escape(search), "$options": "i"}
        filter_query["$or"] = [
            {"headline": regex},
            {"body": regex},
            {"tags": regex},
            {"author.name": regex},
        ]

    page = max(1, int(query_params.get("page", 1)))
    limit = max(1, min(50, int(query_params.get("limit", 12))))
    skip = (page - 1) * limit

    col = Post.get_pymongo_collection()
    cursor = col.find(filter_query).sort(sort_spec).skip(skip).limit(limit)
    docs = await cursor.to_list(length=limit)
    total = await col.count_documents(filter_query)
    total_page = (total + limit - 1) // limit if total > 0 else 1

    reported_post_ids = [d["_id"] for d in docs if int(d.get("reportCount") or 0) > 0]
    reports_by_post: dict[ObjectId, list[dict[str, Any]]] = {}
    if reported_post_ids:
        rep_cursor = (
            PostReport.get_pymongo_collection()
            .find({"postId": {"$in": reported_post_ids}, "status": "PENDING"})
            .sort([("_id", -1)])
        )
        for rep in await rep_cursor.to_list(length=len(reported_post_ids) * 10):
            pid = rep["postId"]
            reports_by_post.setdefault(pid, []).append(
                {
                    "_id": str(rep["_id"]),
                    "reason": rep.get("reason"),
                    "details": rep.get("details"),
                    "reporterName": rep.get("reporterName"),
                    "createdAt": rep.get("createdAt"),
                }
            )

    serialized = []
    for d in docs:
        item = _serialize_post(d, include_moderation=True)
        item["reports"] = reports_by_post.get(d["_id"], [])
        serialized.append(item)
    await hydrate_posts_authors(serialized)

    return {
        "data": serialized,
        "meta": {
            "page": page,
            "limit": limit,
            "total": total,
            "totalPage": total_page,
        },
    }


async def report_post(
    user_data: AuthUserPayload, post_id: str, payload: dict[str, Any]
) -> dict[str, Any]:
    oid = _oid(post_id)
    post_col = Post.get_pymongo_collection()
    existing = await post_col.find_one({"_id": oid, "isDeleted": {"$ne": True}})
    if not existing:
        raise ApiError(status.NOT_FOUND, "Post not found")

    reporter_auth_oid = _oid(user_data["authId"])
    if str(existing["authorId"]) == str(reporter_auth_oid):
        raise ApiError(status.BAD_REQUEST, "You cannot report your own post")

    reporter = await _resolve_author_summary(user_data)
    report_doc = PostReport(
        postId=PydanticObjectId(oid),
        reporterAuthId=PydanticObjectId(reporter_auth_oid),
        reporterName=reporter.name,
        reason=payload["reason"],
        details=payload.get("details"),
    )
    try:
        await report_doc.insert()
    except DuplicateKeyError as exc:
        raise ApiError(status.CONFLICT, "You have already reported this post") from exc

    now = utcnow()
    updated_post = await post_col.find_one_and_update(
        {"_id": oid},
        {"$inc": {"reportCount": 1}, "$set": {"lastReportedAt": now}},
        return_document=ReturnDocument.AFTER,
    )
    report_count = int((updated_post or {}).get("reportCount") or 1)
    if report_count >= 3 and await should_send_dedup_notification(
        f"admin_post_report_alert:{oid}", ttl_seconds=86400
    ):
        snippet = str(existing.get("title") or existing.get("content") or "Post")[:60]
        fire_and_forget(
            post_notification(
                title="Post Flagged by Multiple Users",
                message=f"'{snippet}' reached {report_count} reports ({payload['reason']}).",
                to_id=None,
                notification_type=EnumNotificationType.POST,
                data={
                    "type": "post_report_threshold",
                    "postId": str(oid),
                    "reportCount": str(report_count),
                },
            )
        )
    return {"_id": str(report_doc.id), "reason": report_doc.reason}


async def dismiss_post_reports(
    admin_user: AuthUserPayload, post_id: str
) -> dict[str, Any]:
    oid = _oid(post_id)
    post_col = Post.get_pymongo_collection()
    existing = await post_col.find_one({"_id": oid})
    if not existing:
        raise ApiError(status.NOT_FOUND, "Post not found")

    now = utcnow()
    reviewer_oid = _oid(admin_user["authId"])
    await PostReport.get_pymongo_collection().update_many(
        {"postId": oid, "status": "PENDING"},
        {
            "$set": {
                "status": "DISMISSED",
                "reviewedBy": reviewer_oid,
                "reviewedAt": now,
                "updatedAt": now,
            }
        },
    )
    await post_col.update_one(
        {"_id": oid},
        {"$set": {"reportCount": 0, "updatedAt": now}},
    )
    return {"_id": str(oid), "reportCount": 0}


async def _notify_post_like(
    liker_auth_id: str,
    author_auth_id: str,
    post_id: str,
    post_doc: dict[str, Any],
) -> None:
    if liker_auth_id == author_auth_id:
        return
    if not await should_send_dedup_notification(
        f"post_like:{post_id}:{liker_auth_id}", ttl_seconds=300
    ):
        return
    id_map = await resolve_profile_user_ids([author_auth_id, liker_auth_id])
    target_user_id = id_map.get(author_auth_id)
    if not target_user_id:
        return
    liker_doc = await User.get_pymongo_collection().find_one(
        {"authId": _oid(liker_auth_id)}, {"name": 1}
    )
    liker_name = (liker_doc or {}).get("name") or "A player"
    snippet = str(
        post_doc.get("headline") or post_doc.get("body") or "your post"
    ).strip()
    if len(snippet) > 80:
        snippet = snippet[:77] + "..."
    await post_notification(
        title=f"{liker_name} liked your post",
        message=snippet,
        to_id=target_user_id,
        sender_id=id_map.get(liker_auth_id),
        notification_type=EnumNotificationType.POST,
        data={"type": "post", "action": "like", "postId": post_id},
    )


async def _notify_post_moderation(
    author_auth_id: str, post_id: str, *, removed: bool
) -> None:
    id_map = await resolve_profile_user_ids([author_auth_id])
    target_user_id = id_map.get(author_auth_id)
    if not target_user_id:
        return
    await post_notification(
        title="Post removed by moderator" if removed else "Post restored",
        message=(
            "One of your posts was removed after moderation review."
            if removed
            else "Your post has been restored by moderation."
        ),
        to_id=target_user_id,
        notification_type=EnumNotificationType.SYSTEM,
        data={
            "type": "moderation",
            "action": "post_removed" if removed else "post_restored",
            "postId": post_id,
        },
    )


async def admin_delete_post(post_id: str, permanent: bool = False) -> None:
    oid = _oid(post_id)
    col = Post.get_pymongo_collection()
    existing = await col.find_one({"_id": oid})
    if not existing:
        raise ApiError(status.NOT_FOUND, "Post not found")

    if permanent:
        await col.delete_one({"_id": oid})
        for url in existing.get("photos") or []:
            fire_and_forget(delete_media(url))
    else:
        await col.update_one(
            {"_id": oid},
            {"$set": {"isDeleted": True, "deletedAt": utcnow(), "updatedAt": utcnow()}},
        )
    fire_and_forget(
        clawback_promo_rewards_for_post(
            str(oid), by_admin=True, reason="Post removed by admin"
        )
    )
    fire_and_forget(invalidate_activity_summary(str(existing["authorId"])))
    fire_and_forget(
        _notify_post_moderation(str(existing["authorId"]), str(oid), removed=True)
    )


async def admin_restore_post(post_id: str) -> dict[str, Any]:
    oid = _oid(post_id)
    col = Post.get_pymongo_collection()
    existing = await col.find_one({"_id": oid})
    if not existing:
        raise ApiError(status.NOT_FOUND, "Post not found")

    await col.update_one(
        {"_id": oid},
        {"$set": {"isDeleted": False, "deletedAt": None, "updatedAt": utcnow()}},
    )
    restored = await col.find_one({"_id": oid})
    if not restored:
        raise ApiError(status.NOT_FOUND, "Post not found")
    fire_and_forget(invalidate_activity_summary(str(existing["authorId"])))
    fire_and_forget(
        _notify_post_moderation(str(existing["authorId"]), str(oid), removed=False)
    )
    return _serialize_post(restored, include_moderation=True)


async def toggle_like(
    user_data: AuthUserPayload, post_id: str, ip_address: str = "unknown"
) -> dict[str, Any]:
    oid = _oid(post_id)
    post_col = Post.get_pymongo_collection()
    existing = await post_col.find_one({"_id": oid, "isDeleted": {"$ne": True}})
    if not existing:
        raise ApiError(status.NOT_FOUND, "Post not found")

    user_oid = _oid(user_data["authId"])
    like_col = PostLike.get_pymongo_collection()
    deleted = await like_col.find_one_and_delete(
        {"postId": oid, "userAuthId": user_oid}
    )
    if deleted:
        updated = await post_col.find_one_and_update(
            {"_id": oid, "likeCount": {"$gt": 0}},
            {"$inc": {"likeCount": -1}},
            return_document=True,
        )
        count = int((updated or existing).get("likeCount") or 0)
        fire_and_forget(invalidate_activity_summary(str(user_oid)))
        return {"liked": False, "likeCount": max(0, count)}

    like_doc = PostLike(
        postId=PydanticObjectId(oid),
        userAuthId=PydanticObjectId(user_oid),
    )
    try:
        await like_doc.insert()
        updated = await post_col.find_one_and_update(
            {"_id": oid},
            {"$inc": {"likeCount": 1}},
            return_document=True,
        )
        fire_and_forget(
            record_user_affinity(
                str(user_oid),
                str(existing["authorId"]),
                list(existing.get("tags") or []),
            )
        )
        fire_and_forget(invalidate_activity_summary(str(user_oid)))
        if str(existing["authorId"]) != str(user_oid):
            fire_and_forget(
                _notify_post_like(
                    str(user_oid), str(existing["authorId"]), str(oid), existing
                )
            )
            fire_and_forget(
                award_post_like_sparks(
                    liker_auth_id=str(user_oid),
                    post_author_auth_id=str(existing["authorId"]),
                    post_id=str(oid),
                    ip_address=ip_address,
                )
            )
        count = int((updated or existing).get("likeCount") or 0)
        return {"liked": True, "likeCount": count}
    except DuplicateKeyError:
        count = int(existing.get("likeCount") or 0)
        return {"liked": True, "likeCount": count}
