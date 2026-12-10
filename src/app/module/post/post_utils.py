"""Shared Serialization, Projection, and Author Helpers for Post Services."""

from typing import Any

from beanie import PydanticObjectId
from bson import ObjectId

from src.app.module.admin.admin_model import Admin
from src.app.module.post.post_interaction_model import PostCommentReaction, PostLike
from src.app.module.post.post_model import PostAuthorSummary
from src.app.module.user.user_model import User
from src.app.module.user.user_social_model import UserBlock
from src.error.api_error import ApiError
from src.types.auth_types import AuthUserPayload
from src.util.enum import EnumUserRole
from src.util.http_status import status

PUBLIC_POST_PROJECTION: dict[str, int] = {
    "_id": 1,
    "authorId": 1,
    "author": 1,
    "headline": 1,
    "body": 1,
    "tags": 1,
    "photos": 1,
    "likeCount": 1,
    "commentCount": 1,
    "createdAt": 1,
    "updatedAt": 1,
}


def _oid(value: Any) -> ObjectId:
    try:
        return ObjectId(str(value))
    except Exception as exc:
        raise ApiError(status.BAD_REQUEST, "Invalid ID format") from exc


def _parse_limit(raw: Any, *, default: int = 10, max_limit: int = 50) -> int:
    if raw is None or raw == "":
        return default
    try:
        val = int(raw)
    except (TypeError, ValueError) as exc:
        raise ApiError(status.BAD_REQUEST, "Invalid limit parameter") from exc
    return max(1, min(max_limit, val))


def _serialize_post(
    doc: dict[str, Any], *, include_moderation: bool = False
) -> dict[str, Any]:
    author = doc.get("author") or {}
    payload: dict[str, Any] = {
        "_id": str(doc["_id"]),
        "authorId": str(doc["authorId"]),
        "author": {
            "authId": str(author.get("authId", "")),
            "userId": str(author.get("userId", "")),
            "name": author.get("name", "Player"),
            "profile_image": author.get("profile_image"),
            "playStyle": author.get("playStyle"),
            "favoriteFormation": author.get("favoriteFormation"),
            "winnerBadge": author.get("winnerBadge"),
        },
        "headline": doc.get("headline"),
        "body": doc.get("body", ""),
        "tags": doc.get("tags") or [],
        "photos": doc.get("photos") or [],
        "likeCount": int(doc.get("likeCount") or 0),
        "commentCount": int(doc.get("commentCount") or 0),
        "createdAt": doc.get("createdAt"),
        "updatedAt": doc.get("updatedAt"),
    }
    if include_moderation:
        payload["reportCount"] = int(doc.get("reportCount") or 0)
        payload["lastReportedAt"] = doc.get("lastReportedAt")
        payload["isDeleted"] = bool(doc.get("isDeleted", False))
        payload["deletedAt"] = doc.get("deletedAt")
    return payload


def _serialize_comment(doc: dict[str, Any]) -> dict[str, Any]:
    return {
        "_id": str(doc["_id"]),
        "postId": str(doc["postId"]),
        "parentId": str(doc["parentId"]) if doc.get("parentId") else None,
        "replyToAuthId": (
            str(doc["replyToAuthId"]) if doc.get("replyToAuthId") else None
        ),
        "replyToName": doc.get("replyToName"),
        "authorId": str(doc["authorId"]),
        "authorName": doc.get("authorName", "Player"),
        "authorImage": doc.get("authorImage"),
        "authorBadge": doc.get("authorBadge"),
        "text": doc.get("text", ""),
        "replyCount": int(doc.get("replyCount") or 0),
        "likeCount": int(doc.get("likeCount") or 0),
        "dislikeCount": int(doc.get("dislikeCount") or 0),
        "createdAt": doc.get("createdAt"),
    }


async def _resolve_author_summary(user_data: AuthUserPayload) -> PostAuthorSummary:
    role = user_data.get("role", EnumUserRole.USER)
    auth_oid = _oid(user_data["authId"])
    user_oid = _oid(user_data["userId"])

    col = (
        Admin.get_pymongo_collection()
        if role in (EnumUserRole.ADMIN, EnumUserRole.SUPER_ADMIN)
        else User.get_pymongo_collection()
    )
    profile = await col.find_one(
        {"authId": auth_oid},
        {
            "_id": 1,
            "name": 1,
            "profile_image": 1,
            "playStyle": 1,
            "favoriteFormation": 1,
            "winnerBadge": 1,
        },
    )
    if not profile:
        raise ApiError(status.NOT_FOUND, "Author profile not found")

    return PostAuthorSummary(
        authId=PydanticObjectId(auth_oid),
        userId=PydanticObjectId(profile.get("_id", user_oid)),
        name=profile.get("name") or "Player",
        profile_image=profile.get("profile_image"),
        playStyle=profile.get("playStyle"),
        favoriteFormation=profile.get("favoriteFormation"),
        winnerBadge=profile.get("winnerBadge"),
    )


async def _attach_liked_flags(
    items: list[dict[str, Any]], viewer_auth_id: str | None
) -> list[dict[str, Any]]:
    if not items or not viewer_auth_id:
        for item in items:
            item["isLiked"] = False
        return items

    post_oids = [_oid(item["_id"]) for item in items]
    viewer_oid = _oid(viewer_auth_id)
    cursor = PostLike.get_pymongo_collection().find(
        {"postId": {"$in": post_oids}, "userAuthId": viewer_oid},
        {"postId": 1},
    )
    liked_set = {str(d["postId"]) for d in await cursor.to_list(length=len(post_oids))}
    for item in items:
        item["isLiked"] = item["_id"] in liked_set
    return items


async def _attach_comment_reactions(
    items: list[dict[str, Any]], viewer_auth_id: str
) -> list[dict[str, Any]]:
    if not items:
        return items
    if not viewer_auth_id:
        for item in items:
            item["myReaction"] = None
        return items

    comment_oids = [_oid(item["_id"]) for item in items]
    viewer_oid = _oid(viewer_auth_id)
    docs = (
        await PostCommentReaction.get_pymongo_collection()
        .find(
            {"commentId": {"$in": comment_oids}, "userAuthId": viewer_oid},
            {"commentId": 1, "reaction": 1},
        )
        .to_list(length=len(comment_oids))
    )
    reaction_map = {str(d["commentId"]): d.get("reaction") for d in docs}
    for item in items:
        item["myReaction"] = reaction_map.get(item["_id"])
    return items


async def _get_blocked_author_oids(viewer_auth_id: str) -> set[ObjectId]:
    if not viewer_auth_id:
        return set()
    viewer_oid = _oid(viewer_auth_id)
    docs = (
        await UserBlock.get_pymongo_collection()
        .find(
            {
                "$or": [
                    {"blockerAuthId": viewer_oid},
                    {"blockedAuthId": viewer_oid},
                ]
            },
            {"blockerAuthId": 1, "blockedAuthId": 1},
        )
        .to_list(length=500)
    )
    blocked: set[ObjectId] = set()
    for d in docs:
        if d.get("blockerAuthId") != viewer_oid:
            blocked.add(d["blockerAuthId"])
        if d.get("blockedAuthId") != viewer_oid:
            blocked.add(d["blockedAuthId"])
    return blocked
