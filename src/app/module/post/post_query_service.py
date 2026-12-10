"""Post Comments Listing and User Activity Feed Query Service."""

from typing import Any

from src.app.module.post.post_interaction_model import PostComment, PostLike
from src.app.module.post.post_model import Post
from src.app.module.post.post_utils import (
    PUBLIC_POST_PROJECTION,
    _attach_comment_reactions,
    _attach_liked_flags,
    _get_blocked_author_oids,
    _oid,
    _parse_limit,
    _serialize_comment,
    _serialize_post,
)
from src.app.module.user.author_sync_service import (
    hydrate_comments_authors,
    hydrate_posts_authors,
)
from src.error.api_error import ApiError
from src.types.auth_types import AuthUserPayload
from src.util.http_status import status


async def get_comments(
    post_id: str,
    query_params: dict[str, Any],
    viewer: AuthUserPayload | None = None,
) -> dict[str, Any]:
    oid = _oid(post_id)
    page = max(1, int(query_params.get("page", 1)))
    limit = _parse_limit(query_params.get("limit"), default=20, max_limit=50)
    skip = (page - 1) * limit
    viewer_auth_id = str(viewer["authId"]) if viewer else ""
    blocked_oids = await _get_blocked_author_oids(viewer_auth_id)

    col = PostComment.get_pymongo_collection()
    filter_query: dict[str, Any] = {
        "postId": oid,
        "parentId": None,
        "isDeleted": {"$ne": True},
    }
    if blocked_oids:
        filter_query["authorId"] = {"$nin": list(blocked_oids)}

    docs = (
        await col.find(filter_query)
        .sort([("_id", -1)])
        .skip(skip)
        .limit(limit)
        .to_list(length=limit)
    )
    total = await col.count_documents(filter_query)
    total_page = (total + limit - 1) // limit if total > 0 else 1

    serialized_comments = [_serialize_comment(d) for d in docs]
    await hydrate_comments_authors(serialized_comments)
    await _attach_comment_reactions(serialized_comments, viewer_auth_id)

    return {
        "data": serialized_comments,
        "meta": {
            "page": page,
            "limit": limit,
            "total": total,
            "totalPage": total_page,
        },
    }


async def get_comment_replies(
    comment_id: str,
    query_params: dict[str, Any],
    viewer: AuthUserPayload | None = None,
) -> dict[str, Any]:
    parent_oid = _oid(comment_id)
    page = max(1, int(query_params.get("page", 1)))
    limit = _parse_limit(query_params.get("limit"), default=20, max_limit=50)
    skip = (page - 1) * limit
    viewer_auth_id = str(viewer["authId"]) if viewer else ""

    col = PostComment.get_pymongo_collection()
    parent_doc = await col.find_one(
        {"_id": parent_oid, "isDeleted": {"$ne": True}}, {"_id": 1}
    )
    if not parent_doc:
        raise ApiError(status.NOT_FOUND, "Comment not found")

    blocked_oids = await _get_blocked_author_oids(viewer_auth_id)
    filter_query: dict[str, Any] = {
        "parentId": parent_oid,
        "isDeleted": {"$ne": True},
    }
    if blocked_oids:
        filter_query["authorId"] = {"$nin": list(blocked_oids)}

    docs = (
        await col.find(filter_query)
        .sort([("_id", 1)])
        .skip(skip)
        .limit(limit)
        .to_list(length=limit)
    )
    total = await col.count_documents(filter_query)
    total_page = (total + limit - 1) // limit if total > 0 else 1

    serialized_replies = [_serialize_comment(d) for d in docs]
    await hydrate_comments_authors(serialized_replies)
    await _attach_comment_reactions(serialized_replies, viewer_auth_id)

    return {
        "data": serialized_replies,
        "meta": {
            "page": page,
            "limit": limit,
            "total": total,
            "totalPage": total_page,
        },
    }


async def get_my_posts(
    viewer: AuthUserPayload, query_params: dict[str, Any]
) -> dict[str, Any]:
    """Cursor-paginated posts created by the current user."""
    viewer_oid = _oid(viewer["authId"])
    limit = _parse_limit(query_params.get("limit"), default=10)
    cursor_id = str(query_params.get("cursor", "")).strip()

    filter_query: dict[str, Any] = {"authorId": viewer_oid, "isDeleted": {"$ne": True}}
    if cursor_id:
        filter_query["_id"] = {"$lt": _oid(cursor_id)}

    docs = (
        await Post.get_pymongo_collection()
        .find(filter_query, PUBLIC_POST_PROJECTION)
        .sort([("_id", -1)])
        .limit(limit + 1)
        .to_list(length=limit + 1)
    )

    has_more = len(docs) > limit
    items = docs[:limit]
    next_cursor = str(items[-1]["_id"]) if has_more and items else None

    serialized = [_serialize_post(d) for d in items]
    await hydrate_posts_authors(serialized)
    await _attach_liked_flags(serialized, str(viewer_oid))

    return {
        "data": serialized,
        "meta": {
            "limit": limit,
            "nextCursor": next_cursor,
            "hasMore": has_more,
        },
    }


async def get_liked_posts(
    viewer: AuthUserPayload, query_params: dict[str, Any]
) -> dict[str, Any]:
    """Cursor-paginated posts liked by the current user (most recently liked first)."""
    viewer_oid = _oid(viewer["authId"])
    limit = _parse_limit(query_params.get("limit"), default=10)
    cursor_id = str(query_params.get("cursor", "")).strip()
    blocked_oids = await _get_blocked_author_oids(str(viewer_oid))

    match_stage: dict[str, Any] = {"userAuthId": viewer_oid}
    if cursor_id:
        match_stage["_id"] = {"$lt": _oid(cursor_id)}

    post_match: dict[str, Any] = {"isDeleted": {"$ne": True}}
    if blocked_oids:
        post_match["authorId"] = {"$nin": list(blocked_oids)}

    pipeline: list[dict[str, Any]] = [
        {"$match": match_stage},
        {"$sort": {"_id": -1}},
        {"$project": {"postId": 1, "createdAt": 1}},
        {
            "$lookup": {
                "from": Post.get_pymongo_collection().name,
                "localField": "postId",
                "foreignField": "_id",
                "pipeline": [
                    {"$match": post_match},
                    {"$project": PUBLIC_POST_PROJECTION},
                ],
                "as": "post",
            }
        },
        {"$unwind": "$post"},
        {"$limit": limit + 1},
    ]

    rows = await (
        await PostLike.get_pymongo_collection().aggregate(pipeline)
    ).to_list(length=limit + 1)

    has_more = len(rows) > limit
    items = rows[:limit]
    next_cursor = str(items[-1]["_id"]) if has_more and items else None

    serialized: list[dict[str, Any]] = []
    for row in items:
        post_item = _serialize_post(row["post"])
        post_item["isLiked"] = True
        post_item["likedAt"] = row.get("createdAt")
        serialized.append(post_item)
    await hydrate_posts_authors(serialized)

    return {
        "data": serialized,
        "meta": {
            "limit": limit,
            "nextCursor": next_cursor,
            "hasMore": has_more,
        },
    }


async def get_commented_posts(
    viewer: AuthUserPayload, query_params: dict[str, Any]
) -> dict[str, Any]:
    """Cursor-paginated unique posts commented on by the current user."""
    viewer_oid = _oid(viewer["authId"])
    limit = _parse_limit(query_params.get("limit"), default=10)
    cursor_id = str(query_params.get("cursor", "")).strip()
    blocked_oids = await _get_blocked_author_oids(str(viewer_oid))

    post_match: dict[str, Any] = {"isDeleted": {"$ne": True}}
    if blocked_oids:
        post_match["authorId"] = {"$nin": list(blocked_oids)}

    pipeline: list[dict[str, Any]] = [
        {"$match": {"authorId": viewer_oid, "isDeleted": {"$ne": True}}},
        {"$sort": {"_id": -1}},
        {"$project": {"postId": 1, "text": 1, "createdAt": 1}},
        {
            "$group": {
                "_id": "$postId",
                "lastCommentId": {"$first": "$_id"},
                "lastCommentText": {"$first": "$text"},
                "lastCommentAt": {"$first": "$createdAt"},
                "myCommentCount": {"$sum": 1},
            }
        },
    ]
    if cursor_id:
        pipeline.append({"$match": {"lastCommentId": {"$lt": _oid(cursor_id)}}})
    pipeline.extend(
        [
            {"$sort": {"lastCommentId": -1}},
            {
                "$lookup": {
                    "from": Post.get_pymongo_collection().name,
                    "localField": "_id",
                    "foreignField": "_id",
                    "pipeline": [
                        {"$match": post_match},
                        {"$project": PUBLIC_POST_PROJECTION},
                    ],
                    "as": "post",
                }
            },
            {"$unwind": "$post"},
            {"$limit": limit + 1},
        ]
    )

    rows = await (
        await PostComment.get_pymongo_collection().aggregate(pipeline)
    ).to_list(length=limit + 1)

    has_more = len(rows) > limit
    items = rows[:limit]
    next_cursor = str(items[-1]["lastCommentId"]) if has_more and items else None

    serialized: list[dict[str, Any]] = []
    for row in items:
        post_item = _serialize_post(row["post"])
        post_item["myLastComment"] = {
            "_id": str(row["lastCommentId"]),
            "text": row.get("lastCommentText", ""),
            "createdAt": row.get("lastCommentAt"),
            "count": int(row.get("myCommentCount") or 1),
        }
        serialized.append(post_item)

    await hydrate_posts_authors(serialized)
    await _attach_liked_flags(serialized, str(viewer_oid))

    return {
        "data": serialized,
        "meta": {
            "limit": limit,
            "nextCursor": next_cursor,
            "hasMore": has_more,
        },
    }
