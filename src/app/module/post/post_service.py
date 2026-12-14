"""Post Feed, Creation, Search, and HD Cloudinary Media Service."""

import re
from typing import Any

from beanie import PydanticObjectId
from bson import ObjectId
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from src.app.module.post.post_interaction_model import (
    PostComment,
    PostCommentReaction,
)
from src.app.module.post.post_model import Post
from src.app.module.post.post_moderation_service import (
    admin_delete_post,
    admin_restore_post,
    dismiss_post_reports,
    get_admin_posts,
    report_post,
    toggle_like,
)
from src.app.module.post.post_query_service import (
    get_comment_replies,
    get_commented_posts,
    get_comments,
    get_liked_posts,
    get_my_posts,
)
from src.app.module.post.post_rank_service import (
    get_ranked_post_ids,
    mark_posts_seen,
    record_user_affinity,
)
from src.app.module.post.post_utils import (
    _attach_liked_flags,
    _get_blocked_author_oids,
    _oid,
    _resolve_author_summary,
    _serialize_comment,
    _serialize_post,
)
from src.app.module.post.post_utils import (
    _parse_limit as _parse_limit,
)
from src.app.module.referral.promo_sparks_service import (
    award_post_comment_sparks,
    award_post_create_sparks,
    clawback_promo_rewards_for_comment,
    clawback_promo_rewards_for_post,
)
from src.app.module.referral.referral_service import confirm_referral_if_eligible
from src.app.module.user.author_sync_service import (
    get_live_author_summaries,
    hydrate_posts_authors,
)
from src.app.module.user.user_model import User
from src.app.module.user.user_social_service import invalidate_activity_summary
from src.connection.connect_redis import get_redis_client
from src.error.api_error import ApiError
from src.types.auth_types import AuthUserPayload
from src.util.base_document import utcnow
from src.util.cloudinary import generate_upload_signature
from src.util.enum import EnumNotificationType, EnumUserRole
from src.util.fire_and_forget import fire_and_forget
from src.util.http_status import status
from src.util.media_storage import delete_media
from src.util.post_notification import (
    post_notification,
    resolve_profile_user_ids,
    should_send_dedup_notification,
)

# HD resolution cap (1280x1280 max bounding box, preserving aspect ratio)
POST_PHOTO_HD_TRANSFORMATION = "c_limit,w_1280,h_1280,f_auto,q_auto"
POST_PHOTO_MAX_BYTES = 10 * 1024 * 1024


async def get_upload_signature() -> dict[str, Any]:
    """Returns signed Cloudinary params enforcing HD resolution for post photos."""
    sig = generate_upload_signature(
        folder="efootball/posts",
        transformation=POST_PHOTO_HD_TRANSFORMATION,
    )
    sig["maxFileSizeBytes"] = POST_PHOTO_MAX_BYTES
    sig["assetType"] = "post_photo"
    return sig


async def create_post(
    user_data: AuthUserPayload,
    payload: dict[str, Any],
    ip_address: str = "unknown",
) -> dict[str, Any]:
    author_summary = await _resolve_author_summary(user_data)
    post = Post(
        authorId=author_summary.authId,
        author=author_summary,
        headline=payload.get("headline"),
        body=payload["body"],
        tags=payload.get("tags") or [],
        photos=payload.get("photos") or [],
    )
    await post.insert()
    # Invalidate creator's cached For You feed so their new post shows immediately
    client = get_redis_client()
    if client:
        try:
            await client.unlink(f"feed:foryou:{user_data['authId']}")
        except Exception:
            pass
    promo_earned = 0
    try:
        promo_earned = await award_post_create_sparks(
            author_auth_id=str(user_data["authId"]),
            post_id=str(post.id),
            headline=payload.get("headline"),
            body=payload["body"],
            photos=list(payload.get("photos") or []),
            ip_address=ip_address,
        )
    except Exception:
        promo_earned = 0
    res = _serialize_post(post.model_dump(by_alias=True))
    res["isLiked"] = False
    res["promoSparksEarned"] = promo_earned
    fire_and_forget(invalidate_activity_summary(str(user_data["authId"])))
    fire_and_forget(
        confirm_referral_if_eligible(_oid(user_data["authId"]), "post_create")
    )
    return res


async def get_feed(
    query_params: dict[str, Any],
    viewer: AuthUserPayload | None = None,
) -> dict[str, Any]:
    """Returns paginated community posts (personalized `for_you` or `latest`)."""
    tag = str(query_params.get("tag", "")).strip().lstrip("#").lower()
    author_id = str(query_params.get("authorId", "")).strip()
    search = str(query_params.get("search", "")).strip()
    mode = (str(query_params.get("mode") or "for_you").strip().lower()) or "for_you"
    limit = max(1, min(50, int(query_params.get("limit", 10))))
    viewer_auth_id = str(viewer["authId"]) if viewer else ""
    viewer_role = viewer.get("role", EnumUserRole.USER) if viewer else EnumUserRole.USER
    blocked_oids = await _get_blocked_author_oids(viewer_auth_id)

    col = Post.get_pymongo_collection()

    # Personalized For You ranked feed when no explicit search/tag/author filter is active
    if mode == "for_you" and viewer_auth_id and not (tag or author_id or search):
        cursor_id = str(query_params.get("cursor", "")).strip()
        force_refresh = str(query_params.get("refresh", "false")).lower() == "true"
        ranked_ids = await get_ranked_post_ids(
            viewer_auth_id, viewer_role, force_refresh=force_refresh and not cursor_id
        )

        start_idx = 0
        if cursor_id and cursor_id in ranked_ids:
            start_idx = ranked_ids.index(cursor_id) + 1
        elif not cursor_id:
            page = max(1, int(query_params.get("page", 1)))
            start_idx = (page - 1) * limit

        slice_ids = ranked_ids[start_idx : start_idx + limit]
        has_more = (start_idx + limit) < len(ranked_ids)
        next_cursor = slice_ids[-1] if has_more and slice_ids else None

        if slice_ids:
            oid_list = [_oid(pid) for pid in slice_ids]
            find_filter: dict[str, Any] = {
                "_id": {"$in": oid_list},
                "isDeleted": {"$ne": True},
            }
            if blocked_oids:
                find_filter["authorId"] = {"$nin": list(blocked_oids)}
            docs = await col.find(find_filter).to_list(length=len(oid_list))
            docs_by_id = {str(d["_id"]): d for d in docs}
            ordered = [docs_by_id[pid] for pid in slice_ids if pid in docs_by_id]
        else:
            ordered = []

        serialized = [_serialize_post(d) for d in ordered]
        await hydrate_posts_authors(serialized)
        await _attach_liked_flags(serialized, viewer_auth_id)
        if slice_ids:
            fire_and_forget(mark_posts_seen(viewer_auth_id, slice_ids))

        total = len(ranked_ids)
        total_page = (total + limit - 1) // limit if total > 0 else 1
        return {
            "data": serialized,
            "meta": {
                "mode": "for_you",
                "page": (start_idx // limit) + 1,
                "limit": limit,
                "total": total,
                "totalPage": total_page,
                "nextCursor": next_cursor,
                "hasMore": has_more,
            },
        }

    # Chronological Latest / Search / Tag / Author feed
    filter_query: dict[str, Any] = {"isDeleted": {"$ne": True}}
    if blocked_oids:
        filter_query["authorId"] = {"$nin": list(blocked_oids)}
    if tag:
        filter_query["tags"] = tag
    if author_id:
        filter_query["authorId"] = _oid(author_id)
    if search:
        regex = {"$regex": re.escape(search), "$options": "i"}
        filter_query["$or"] = [
            {"headline": regex},
            {"body": regex},
            {"tags": regex},
            {"author.name": regex},
        ]

    cursor_id = str(query_params.get("cursor", "")).strip()
    if cursor_id:
        filter_query["_id"] = {"$lt": _oid(cursor_id)}
        skip = 0
        page = 1
    else:
        page = max(1, int(query_params.get("page", 1)))
        skip = (page - 1) * limit

    cursor = col.find(filter_query).sort([("_id", -1)]).skip(skip).limit(limit + 1)
    docs = await cursor.to_list(length=limit + 1)

    has_more = len(docs) > limit
    items = docs[:limit]
    next_cursor = str(items[-1]["_id"]) if has_more and items else None

    total = await col.count_documents(
        {k: v for k, v in filter_query.items() if k != "_id"}
    )
    total_page = (total + limit - 1) // limit if total > 0 else 1

    serialized = [_serialize_post(d) for d in items]
    await hydrate_posts_authors(serialized)
    await _attach_liked_flags(serialized, viewer_auth_id)

    return {
        "data": serialized,
        "meta": {
            "mode": "latest",
            "page": page,
            "limit": limit,
            "total": total,
            "totalPage": total_page,
            "nextCursor": next_cursor,
            "hasMore": has_more,
        },
    }


async def get_post_by_id(post_id: str) -> dict[str, Any]:
    doc = await Post.get_pymongo_collection().find_one(
        {"_id": _oid(post_id), "isDeleted": {"$ne": True}}
    )
    if not doc:
        raise ApiError(status.NOT_FOUND, "Post not found")
    serialized = _serialize_post(doc)
    await hydrate_posts_authors([serialized])
    return serialized


async def update_post(
    user_data: AuthUserPayload, post_id: str, payload: dict[str, Any]
) -> dict[str, Any]:
    oid = _oid(post_id)
    col = Post.get_pymongo_collection()
    existing = await col.find_one({"_id": oid, "isDeleted": {"$ne": True}})
    if not existing:
        raise ApiError(status.NOT_FOUND, "Post not found")

    if str(existing["authorId"]) != str(user_data["authId"]):
        raise ApiError(status.FORBIDDEN, "You can only edit your own posts")

    update_fields: dict[str, Any] = {"updatedAt": utcnow()}
    for key in ("headline", "body", "tags", "photos"):
        if key in payload:
            update_fields[key] = payload[key]

    old_photos = set(existing.get("photos") or [])
    new_photos = set(update_fields.get("photos", existing.get("photos") or []))
    removed_photos = old_photos - new_photos

    await col.update_one({"_id": oid}, {"$set": update_fields})
    for url in removed_photos:
        fire_and_forget(delete_media(url))

    updated = await col.find_one({"_id": oid})
    if not updated:
        raise ApiError(status.NOT_FOUND, "Post not found")
    return _serialize_post(updated)


async def delete_post(user_data: AuthUserPayload, post_id: str) -> None:
    oid = _oid(post_id)
    col = Post.get_pymongo_collection()
    existing = await col.find_one({"_id": oid, "isDeleted": {"$ne": True}})
    if not existing:
        raise ApiError(status.NOT_FOUND, "Post not found")

    role = user_data.get("role", EnumUserRole.USER)
    is_owner = str(existing["authorId"]) == str(user_data["authId"])
    is_moderator = role in (EnumUserRole.ADMIN, EnumUserRole.SUPER_ADMIN)
    if not is_owner and not is_moderator:
        raise ApiError(status.FORBIDDEN, "You do not have permission to delete this post")

    await col.update_one(
        {"_id": oid},
        {"$set": {"isDeleted": True, "deletedAt": utcnow(), "updatedAt": utcnow()}},
    )
    fire_and_forget(
        clawback_promo_rewards_for_post(
            str(oid),
            by_admin=is_moderator,
            reason="Post removed by moderator" if is_moderator else "Post deleted by user",
        )
    )
    fire_and_forget(invalidate_activity_summary(str(existing["authorId"])))
    for url in existing.get("photos") or []:
        fire_and_forget(delete_media(url))


async def _notify_post_comment(
    commenter_name: str,
    commenter_user_id: str,
    target_auth_id: str,
    post_id: str,
    comment_id: str,
    comment_text: str,
    *,
    is_reply: bool = False,
) -> None:
    id_map = await resolve_profile_user_ids([target_auth_id])
    target_user_id = id_map.get(target_auth_id)
    if not target_user_id:
        return
    snippet = comment_text.strip()
    if len(snippet) > 100:
        snippet = snippet[:97] + "..."
    await post_notification(
        title=(
            f"{commenter_name} replied to your comment"
            if is_reply
            else f"{commenter_name} commented on your post"
        ),
        message=snippet,
        to_id=target_user_id,
        sender_id=commenter_user_id,
        notification_type=EnumNotificationType.POST,
        data={
            "type": "post",
            "action": "reply" if is_reply else "comment",
            "postId": post_id,
            "commentId": comment_id,
        },
    )


async def _notify_comment_like(
    liker_auth_id: str,
    comment_author_auth_id: str,
    post_id: str,
    comment_id: str,
    comment_text: str,
) -> None:
    if liker_auth_id == comment_author_auth_id:
        return
    if not await should_send_dedup_notification(
        f"comment_like:{comment_id}:{liker_auth_id}", ttl_seconds=300
    ):
        return
    id_map = await resolve_profile_user_ids([comment_author_auth_id, liker_auth_id])
    target_user_id = id_map.get(comment_author_auth_id)
    if not target_user_id:
        return
    liker_doc = await User.get_pymongo_collection().find_one(
        {"authId": _oid(liker_auth_id)}, {"name": 1}
    )
    liker_name = (liker_doc or {}).get("name") or "A player"
    snippet = comment_text.strip() or "your comment"
    if len(snippet) > 80:
        snippet = snippet[:77] + "..."
    await post_notification(
        title=f"{liker_name} liked your comment",
        message=snippet,
        to_id=target_user_id,
        sender_id=id_map.get(liker_auth_id),
        notification_type=EnumNotificationType.POST,
        data={
            "type": "post",
            "action": "comment_like",
            "postId": post_id,
            "commentId": comment_id,
        },
    )


async def add_comment(
    user_data: AuthUserPayload,
    post_id: str,
    payload: dict[str, Any],
    ip_address: str = "unknown",
) -> dict[str, Any]:
    oid = _oid(post_id)
    post_col = Post.get_pymongo_collection()
    existing = await post_col.find_one({"_id": oid, "isDeleted": {"$ne": True}})
    if not existing:
        raise ApiError(status.NOT_FOUND, "Post not found")

    comment_col = PostComment.get_pymongo_collection()
    raw_parent_id = payload.get("parentId")
    root_parent_oid: ObjectId | None = None
    reply_to_auth_oid: ObjectId | None = None
    reply_to_name: str | None = None

    if raw_parent_id:
        target_oid = _oid(raw_parent_id)
        target_doc = await comment_col.find_one(
            {"_id": target_oid, "postId": oid, "isDeleted": {"$ne": True}},
            {"_id": 1, "parentId": 1, "authorId": 1, "authorName": 1},
        )
        if not target_doc:
            raise ApiError(status.NOT_FOUND, "Parent comment not found")

        # 2-level threading: reply to a reply attaches under its root top-level comment
        root_parent_oid = (
            target_doc["parentId"] if target_doc.get("parentId") else target_doc["_id"]
        )
        reply_to_auth_oid = target_doc["authorId"]
        live_map = await get_live_author_summaries([str(reply_to_auth_oid)])
        reply_to_name = (live_map.get(str(reply_to_auth_oid)) or {}).get(
            "name"
        ) or target_doc.get("authorName") or "Player"

    author = await _resolve_author_summary(user_data)
    comment = PostComment(
        postId=PydanticObjectId(oid),
        parentId=PydanticObjectId(root_parent_oid) if root_parent_oid else None,
        replyToAuthId=(
            PydanticObjectId(reply_to_auth_oid) if reply_to_auth_oid else None
        ),
        replyToName=reply_to_name,
        authorId=author.authId,
        authorName=author.name,
        authorImage=author.profile_image,
        authorBadge=author.winnerBadge,
        text=payload["text"],
    )
    await comment.insert()
    await post_col.update_one({"_id": oid}, {"$inc": {"commentCount": 1}})
    if root_parent_oid is not None:
        await comment_col.update_one(
            {"_id": root_parent_oid},
            {"$inc": {"replyCount": 1}, "$set": {"updatedAt": utcnow()}},
        )

    fire_and_forget(
        record_user_affinity(
            str(author.authId),
            str(existing["authorId"]),
            list(existing.get("tags") or []),
        )
    )
    fire_and_forget(invalidate_activity_summary(str(author.authId)))

    if reply_to_auth_oid is not None and str(reply_to_auth_oid) != str(author.authId):
        fire_and_forget(
            _notify_post_comment(
                author.name,
                str(author.userId),
                str(reply_to_auth_oid),
                str(oid),
                str(comment.id),
                payload["text"],
                is_reply=True,
            )
        )
    if str(existing["authorId"]) != str(author.authId) and (
        reply_to_auth_oid is None or str(existing["authorId"]) != str(reply_to_auth_oid)
    ):
        fire_and_forget(
            _notify_post_comment(
                author.name,
                str(author.userId),
                str(existing["authorId"]),
                str(oid),
                str(comment.id),
                payload["text"],
                is_reply=False,
            )
        )

    promo_earned = 0
    try:
        promo_earned = await award_post_comment_sparks(
            commenter_auth_id=str(author.authId),
            post_author_auth_id=str(existing["authorId"]),
            post_id=str(oid),
            comment_id=str(comment.id),
            text=payload["text"],
            ip_address=ip_address,
        )
    except Exception:
        promo_earned = 0
    res = _serialize_comment(comment.model_dump(by_alias=True))
    res["myReaction"] = None
    res["promoSparksEarned"] = promo_earned
    return res


async def toggle_comment_reaction(
    user_data: AuthUserPayload, comment_id: str, reaction: str
) -> dict[str, Any]:
    comment_oid = _oid(comment_id)
    user_oid = _oid(user_data["authId"])
    now = utcnow()

    comment_col = PostComment.get_pymongo_collection()
    comment = await comment_col.find_one(
        {"_id": comment_oid, "isDeleted": {"$ne": True}},
        {
            "_id": 1,
            "postId": 1,
            "authorId": 1,
            "text": 1,
            "likeCount": 1,
            "dislikeCount": 1,
        },
    )
    if not comment:
        raise ApiError(status.NOT_FOUND, "Comment not found")

    react_col = PostCommentReaction.get_pymongo_collection()
    existing = await react_col.find_one(
        {"commentId": comment_oid, "userAuthId": user_oid},
        {"_id": 1, "reaction": 1},
    )

    next_reaction: str | None = reaction
    updated_comment: dict[str, Any] | None = None

    if existing and existing.get("reaction") == reaction:
        deleted = await react_col.find_one_and_delete(
            {"_id": existing["_id"], "reaction": reaction}
        )
        next_reaction = None
        if deleted:
            field = f"{reaction}Count"
            updated_comment = await comment_col.find_one_and_update(
                {"_id": comment_oid},
                [
                    {
                        "$set": {
                            field: {
                                "$max": [
                                    0,
                                    {"$subtract": [{"$ifNull": [f"${field}", 0]}, 1]},
                                ]
                            },
                            "updatedAt": now,
                        }
                    }
                ],
                return_document=ReturnDocument.AFTER,
                projection={"likeCount": 1, "dislikeCount": 1},
            )
    elif existing and existing.get("reaction") != reaction:
        old_reaction = str(existing["reaction"])
        swapped = await react_col.find_one_and_update(
            {"_id": existing["_id"], "reaction": old_reaction},
            {"$set": {"reaction": reaction, "updatedAt": now}},
        )
        if swapped:
            old_field = f"{old_reaction}Count"
            new_field = f"{reaction}Count"
            updated_comment = await comment_col.find_one_and_update(
                {"_id": comment_oid},
                [
                    {
                        "$set": {
                            old_field: {
                                "$max": [
                                    0,
                                    {"$subtract": [{"$ifNull": [f"${old_field}", 0]}, 1]},
                                ]
                            },
                            new_field: {
                                "$add": [{"$ifNull": [f"${new_field}", 0]}, 1]
                            },
                            "updatedAt": now,
                        }
                    }
                ],
                return_document=ReturnDocument.AFTER,
                projection={"likeCount": 1, "dislikeCount": 1},
            )
            if reaction == "like" and str(comment["authorId"]) != str(user_oid):
                fire_and_forget(
                    _notify_comment_like(
                        str(user_oid),
                        str(comment["authorId"]),
                        str(comment["postId"]),
                        str(comment_oid),
                        str(comment.get("text") or ""),
                    )
                )
    else:
        doc = PostCommentReaction(
            commentId=PydanticObjectId(comment_oid),
            userAuthId=PydanticObjectId(user_oid),
            reaction=reaction,  # type: ignore[arg-type]
        )
        try:
            await doc.insert()
            field = f"{reaction}Count"
            updated_comment = await comment_col.find_one_and_update(
                {"_id": comment_oid},
                {"$inc": {field: 1}, "$set": {"updatedAt": now}},
                return_document=ReturnDocument.AFTER,
                projection={"likeCount": 1, "dislikeCount": 1},
            )
            if reaction == "like" and str(comment["authorId"]) != str(user_oid):
                fire_and_forget(
                    _notify_comment_like(
                        str(user_oid),
                        str(comment["authorId"]),
                        str(comment["postId"]),
                        str(comment_oid),
                        str(comment.get("text") or ""),
                    )
                )
        except DuplicateKeyError:
            cur = await react_col.find_one(
                {"commentId": comment_oid, "userAuthId": user_oid},
                {"reaction": 1},
            )
            next_reaction = cur.get("reaction") if cur else None

    source = updated_comment or comment
    return {
        "_id": str(comment_oid),
        "myReaction": next_reaction,
        "likeCount": int(source.get("likeCount") or 0),
        "dislikeCount": int(source.get("dislikeCount") or 0),
    }


async def delete_comment(
    user_data: AuthUserPayload, comment_id: str
) -> dict[str, Any]:
    comment_oid = _oid(comment_id)
    now = utcnow()
    comment_col = PostComment.get_pymongo_collection()
    existing = await comment_col.find_one(
        {"_id": comment_oid, "isDeleted": {"$ne": True}},
        {"_id": 1, "postId": 1, "parentId": 1, "authorId": 1},
    )
    if not existing:
        raise ApiError(status.NOT_FOUND, "Comment not found")

    post_col = Post.get_pymongo_collection()
    post_doc = await post_col.find_one(
        {"_id": existing["postId"]}, {"authorId": 1}
    )

    viewer_auth_id = str(user_data["authId"])
    role = user_data.get("role", EnumUserRole.USER)
    is_comment_owner = str(existing["authorId"]) == viewer_auth_id
    is_post_owner = bool(post_doc and str(post_doc["authorId"]) == viewer_auth_id)
    is_moderator = role in (EnumUserRole.ADMIN, EnumUserRole.SUPER_ADMIN)

    if not is_comment_owner and not is_post_owner and not is_moderator:
        raise ApiError(
            status.FORBIDDEN,
            "You do not have permission to delete this comment",
        )

    await comment_col.update_one(
        {"_id": comment_oid},
        {"$set": {"isDeleted": True, "deletedAt": now, "updatedAt": now}},
    )

    deleted_count = 1
    parent_oid = existing.get("parentId")
    if parent_oid is None:
        replies_res = await comment_col.update_many(
            {"parentId": comment_oid, "isDeleted": {"$ne": True}},
            {"$set": {"isDeleted": True, "deletedAt": now, "updatedAt": now}},
        )
        deleted_count += int(replies_res.modified_count or 0)
    else:
        await comment_col.update_one(
            {"_id": parent_oid},
            [
                {
                    "$set": {
                        "replyCount": {
                            "$max": [
                                0,
                                {"$subtract": [{"$ifNull": ["$replyCount", 0]}, 1]},
                            ]
                        },
                        "updatedAt": now,
                    }
                }
            ],
        )

    await post_col.update_one(
        {"_id": existing["postId"]},
        [
            {
                "$set": {
                    "commentCount": {
                        "$max": [
                            0,
                            {
                                "$subtract": [
                                    {"$ifNull": ["$commentCount", 0]},
                                    deleted_count,
                                ]
                            },
                        ]
                    },
                    "updatedAt": now,
                }
            }
        ],
    )

    fire_and_forget(
        clawback_promo_rewards_for_comment(
            str(comment_oid),
            by_admin=is_moderator,
            reason="Comment removed by moderator" if is_moderator else "Comment deleted by user",
        )
    )
    fire_and_forget(invalidate_activity_summary(str(existing["authorId"])))
    return {
        "_id": str(comment_oid),
        "postId": str(existing["postId"]),
        "parentId": str(parent_oid) if parent_oid else None,
        "deletedCount": deleted_count,
    }


class PostService:
    get_upload_signature = staticmethod(get_upload_signature)
    create_post = staticmethod(create_post)
    get_feed = staticmethod(get_feed)
    get_post_by_id = staticmethod(get_post_by_id)
    update_post = staticmethod(update_post)
    delete_post = staticmethod(delete_post)
    get_admin_posts = staticmethod(get_admin_posts)
    admin_delete_post = staticmethod(admin_delete_post)
    admin_restore_post = staticmethod(admin_restore_post)
    report_post = staticmethod(report_post)
    dismiss_post_reports = staticmethod(dismiss_post_reports)
    toggle_like = staticmethod(toggle_like)
    get_comments = staticmethod(get_comments)
    get_comment_replies = staticmethod(get_comment_replies)
    add_comment = staticmethod(add_comment)
    toggle_comment_reaction = staticmethod(toggle_comment_reaction)
    delete_comment = staticmethod(delete_comment)
    get_my_posts = staticmethod(get_my_posts)
    get_liked_posts = staticmethod(get_liked_posts)
    get_commented_posts = staticmethod(get_commented_posts)
