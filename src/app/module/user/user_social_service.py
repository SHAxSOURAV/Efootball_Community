"""Social Graph Service (Public Profile, Follow/Unfollow, Block/Unblock)."""

import asyncio
from typing import Any

from beanie import PydanticObjectId
from bson import ObjectId
from pymongo.errors import DuplicateKeyError

from src.app.module.admin.admin_model import Admin
from src.app.module.auth.auth_model import Auth
from src.app.module.post.post_interaction_model import PostComment, PostLike
from src.app.module.post.post_model import Post
from src.app.module.user.user_model import User
from src.app.module.user.user_social_model import UserBlock, UserFollow
from src.connection.connect_redis import get_redis_client
from src.error.api_error import ApiError
from src.types.auth_types import AuthUserPayload
from src.util.cache_helpers import cached_get_or_set
from src.util.enum import EnumNotificationType, EnumUserRole
from src.util.fire_and_forget import fire_and_forget
from src.util.http_status import status
from src.util.post_notification import (
    post_notification,
    should_send_dedup_notification,
)


def _oid(value: Any) -> ObjectId:
    try:
        return ObjectId(str(value))
    except Exception as exc:
        raise ApiError(status.BAD_REQUEST, "Invalid user ID format") from exc


def _parse_limit(raw: Any, *, default: int = 20, max_limit: int = 50) -> int:
    if raw is None or raw == "":
        return default
    try:
        val = int(raw)
    except (TypeError, ValueError) as exc:
        raise ApiError(status.BAD_REQUEST, "Invalid limit parameter") from exc
    return max(1, min(max_limit, val))


async def invalidate_activity_summary(*auth_ids: str | ObjectId) -> None:
    """Non-blocking Redis cache invalidation for profile activity summary counts."""
    client = get_redis_client()
    if not client:
        return
    keys = [f"cache:user:activity_summary:{aid}" for aid in auth_ids if aid]
    if not keys:
        return
    try:
        await client.unlink(*keys)
    except Exception:
        pass


async def _get_blocked_peer_oids(viewer_oid: ObjectId) -> set[ObjectId]:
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


async def _find_profile_by_auth_id(auth_oid: ObjectId) -> tuple[Any, dict[str, Any]]:
    auth_doc = await Auth.get_pymongo_collection().find_one(
        {"_id": auth_oid, "isDeleted": {"$ne": True}},
        {"role": 1, "name": 1},
    )
    if not auth_doc:
        raise ApiError(status.NOT_FOUND, "User not found")

    role = auth_doc.get("role", EnumUserRole.USER)
    col = (
        Admin.get_pymongo_collection()
        if role in (EnumUserRole.ADMIN, EnumUserRole.SUPER_ADMIN)
        else User.get_pymongo_collection()
    )
    profile = await col.find_one(
        {"authId": auth_oid},
        {
            "_id": 1,
            "authId": 1,
            "name": 1,
            "profile_image": 1,
            "playStyle": 1,
            "favoriteFormation": 1,
            "followerCount": 1,
            "followingCount": 1,
            "isOnline": 1,
            "lastSeenAt": 1,
            "winnerBadge": 1,
        },
    )
    if not profile:
        raise ApiError(status.NOT_FOUND, "User profile not found")
    return col, profile


async def get_public_profile(
    viewer: AuthUserPayload, target_auth_id: str
) -> dict[str, Any]:
    target_oid = _oid(target_auth_id)
    viewer_oid = _oid(viewer["authId"])

    _, profile = await _find_profile_by_auth_id(target_oid)

    is_following = False
    is_blocked = False
    if viewer_oid != target_oid:
        follow_doc = await UserFollow.get_pymongo_collection().find_one(
            {"followerAuthId": viewer_oid, "followingAuthId": target_oid},
            {"_id": 1},
        )
        block_doc = await UserBlock.get_pymongo_collection().find_one(
            {"blockerAuthId": viewer_oid, "blockedAuthId": target_oid},
            {"_id": 1},
        )
        is_following = follow_doc is not None
        is_blocked = block_doc is not None

    return {
        "authId": str(target_oid),
        "userId": str(profile["_id"]),
        "name": profile.get("name") or "Player",
        "profile_image": profile.get("profile_image"),
        "playStyle": profile.get("playStyle"),
        "favoriteFormation": profile.get("favoriteFormation"),
        "followerCount": int(profile.get("followerCount") or 0),
        "followingCount": int(profile.get("followingCount") or 0),
        "isOnline": bool(profile.get("isOnline", False)),
        "lastSeenAt": profile.get("lastSeenAt"),
        "winnerBadge": profile.get("winnerBadge"),
        "isFollowing": is_following,
        "isBlocked": is_blocked,
    }


async def toggle_follow(
    viewer: AuthUserPayload, target_auth_id: str
) -> dict[str, Any]:
    target_oid = _oid(target_auth_id)
    viewer_oid = _oid(viewer["authId"])
    if viewer_oid == target_oid:
        raise ApiError(status.BAD_REQUEST, "You cannot follow yourself")

    target_col, target_profile = await _find_profile_by_auth_id(target_oid)
    viewer_col, _ = await _find_profile_by_auth_id(viewer_oid)

    blocked = await UserBlock.get_pymongo_collection().find_one(
        {
            "$or": [
                {"blockerAuthId": viewer_oid, "blockedAuthId": target_oid},
                {"blockerAuthId": target_oid, "blockedAuthId": viewer_oid},
            ]
        },
        {"_id": 1},
    )
    if blocked:
        raise ApiError(status.FORBIDDEN, "Cannot follow a blocked user")

    follow_col = UserFollow.get_pymongo_collection()
    deleted = await follow_col.find_one_and_delete(
        {"followerAuthId": viewer_oid, "followingAuthId": target_oid}
    )
    if deleted:
        updated_target = await target_col.find_one_and_update(
            {"authId": target_oid, "followerCount": {"$gt": 0}},
            {"$inc": {"followerCount": -1}},
            return_document=True,
        )
        await viewer_col.update_one(
            {"authId": viewer_oid, "followingCount": {"$gt": 0}},
            {"$inc": {"followingCount": -1}},
        )
        count = int((updated_target or target_profile).get("followerCount") or 0)
        fire_and_forget(invalidate_activity_summary(viewer_oid, target_oid))
        return {"following": False, "followerCount": max(0, count)}

    doc = UserFollow(
        followerAuthId=PydanticObjectId(viewer_oid),
        followingAuthId=PydanticObjectId(target_oid),
    )
    try:
        await doc.insert()
        updated_target = await target_col.find_one_and_update(
            {"authId": target_oid},
            {"$inc": {"followerCount": 1}},
            return_document=True,
        )
        await viewer_col.update_one(
            {"authId": viewer_oid},
            {"$inc": {"followingCount": 1}},
        )
        count = int((updated_target or target_profile).get("followerCount") or 0)
        fire_and_forget(invalidate_activity_summary(viewer_oid, target_oid))
        fire_and_forget(
            _notify_new_follower(
                str(viewer_oid),
                str(target_oid),
                str(target_profile["_id"]),
                viewer_col,
            )
        )
        return {"following": True, "followerCount": count}
    except DuplicateKeyError:
        count = int(target_profile.get("followerCount") or 0)
        return {"following": True, "followerCount": count}


async def _notify_new_follower(
    follower_auth_id: str,
    target_auth_id: str,
    target_user_id: str,
    follower_col: Any,
) -> None:
    if not await should_send_dedup_notification(
        f"follow:{target_auth_id}:{follower_auth_id}", ttl_seconds=300
    ):
        return
    follower_doc = await follower_col.find_one(
        {"authId": _oid(follower_auth_id)}, {"_id": 1, "name": 1}
    )
    follower_name = (follower_doc or {}).get("name") or "A player"
    follower_user_id = str((follower_doc or {}).get("_id") or "") or None
    await post_notification(
        title="New Follower",
        message=f"{follower_name} started following you",
        to_id=target_user_id,
        sender_id=follower_user_id,
        notification_type=EnumNotificationType.SOCIAL,
        data={
            "type": "social",
            "action": "follow",
            "followerAuthId": follower_auth_id,
        },
    )


async def toggle_block(
    viewer: AuthUserPayload, target_auth_id: str
) -> dict[str, Any]:
    target_oid = _oid(target_auth_id)
    viewer_oid = _oid(viewer["authId"])
    if viewer_oid == target_oid:
        raise ApiError(status.BAD_REQUEST, "You cannot block yourself")

    target_col, _ = await _find_profile_by_auth_id(target_oid)
    viewer_col, _ = await _find_profile_by_auth_id(viewer_oid)

    block_col = UserBlock.get_pymongo_collection()
    deleted = await block_col.find_one_and_delete(
        {"blockerAuthId": viewer_oid, "blockedAuthId": target_oid}
    )
    if deleted:
        fire_and_forget(invalidate_activity_summary(viewer_oid, target_oid))
        return {"blocked": False}

    doc = UserBlock(
        blockerAuthId=PydanticObjectId(viewer_oid),
        blockedAuthId=PydanticObjectId(target_oid),
    )
    try:
        await doc.insert()
    except DuplicateKeyError:
        return {"blocked": True}

    # Remove any follow relationship in either direction when blocking
    follow_col = UserFollow.get_pymongo_collection()
    f1 = await follow_col.find_one_and_delete(
        {"followerAuthId": viewer_oid, "followingAuthId": target_oid}
    )
    if f1:
        await viewer_col.update_one(
            {"authId": viewer_oid, "followingCount": {"$gt": 0}},
            {"$inc": {"followingCount": -1}},
        )
        await target_col.update_one(
            {"authId": target_oid, "followerCount": {"$gt": 0}},
            {"$inc": {"followerCount": -1}},
        )

    f2 = await follow_col.find_one_and_delete(
        {"followerAuthId": target_oid, "followingAuthId": viewer_oid}
    )
    if f2:
        await target_col.update_one(
            {"authId": target_oid, "followingCount": {"$gt": 0}},
            {"$inc": {"followingCount": -1}},
        )
        await viewer_col.update_one(
            {"authId": viewer_oid, "followerCount": {"$gt": 0}},
            {"$inc": {"followerCount": -1}},
        )

    fire_and_forget(invalidate_activity_summary(viewer_oid, target_oid))
    return {"blocked": True}


async def _count_active_follows(
    match_field: str,
    peer_field: str,
    viewer_oid: ObjectId,
    blocked_oids: set[ObjectId],
) -> int:
    match_stage: dict[str, Any] = {match_field: viewer_oid}
    if blocked_oids:
        match_stage[peer_field] = {"$nin": list(blocked_oids)}

    pipeline: list[dict[str, Any]] = [
        {"$match": match_stage},
        {
            "$lookup": {
                "from": Auth.get_pymongo_collection().name,
                "localField": peer_field,
                "foreignField": "_id",
                "pipeline": [
                    {"$match": {"isDeleted": {"$ne": True}}},
                    {"$project": {"_id": 1}},
                ],
                "as": "auth",
            }
        },
        {"$match": {"auth": {"$ne": []}}},
        {"$count": "total"},
    ]
    rows = await (
        await UserFollow.get_pymongo_collection().aggregate(pipeline)
    ).to_list(length=1)
    return int(rows[0]["total"]) if rows else 0


async def _count_active_liked_posts(
    viewer_oid: ObjectId, blocked_oids: set[ObjectId]
) -> int:
    post_match: dict[str, Any] = {"isDeleted": {"$ne": True}}
    if blocked_oids:
        post_match["authorId"] = {"$nin": list(blocked_oids)}

    pipeline: list[dict[str, Any]] = [
        {"$match": {"userAuthId": viewer_oid}},
        {"$project": {"postId": 1}},
        {
            "$lookup": {
                "from": Post.get_pymongo_collection().name,
                "localField": "postId",
                "foreignField": "_id",
                "pipeline": [
                    {"$match": post_match},
                    {"$project": {"_id": 1}},
                ],
                "as": "post",
            }
        },
        {"$match": {"post": {"$ne": []}}},
        {"$count": "total"},
    ]
    rows = await (
        await PostLike.get_pymongo_collection().aggregate(pipeline)
    ).to_list(length=1)
    return int(rows[0]["total"]) if rows else 0


async def _count_active_commented_posts(
    viewer_oid: ObjectId, blocked_oids: set[ObjectId]
) -> int:
    post_match: dict[str, Any] = {"isDeleted": {"$ne": True}}
    if blocked_oids:
        post_match["authorId"] = {"$nin": list(blocked_oids)}

    pipeline: list[dict[str, Any]] = [
        {"$match": {"authorId": viewer_oid, "isDeleted": {"$ne": True}}},
        {"$project": {"postId": 1}},
        {"$group": {"_id": "$postId"}},
        {
            "$lookup": {
                "from": Post.get_pymongo_collection().name,
                "localField": "_id",
                "foreignField": "_id",
                "pipeline": [
                    {"$match": post_match},
                    {"$project": {"_id": 1}},
                ],
                "as": "post",
            }
        },
        {"$match": {"post": {"$ne": []}}},
        {"$count": "total"},
    ]
    rows = await (
        await PostComment.get_pymongo_collection().aggregate(pipeline)
    ).to_list(length=1)
    return int(rows[0]["total"]) if rows else 0


async def get_activity_summary(viewer: AuthUserPayload) -> dict[str, int]:
    """Returns Redis-cached parallel async counts for Profile tab activity rows."""
    viewer_oid = _oid(viewer["authId"])

    async def _compute() -> dict[str, int]:
        post_col = Post.get_pymongo_collection()
        blocked_oids = await _get_blocked_peer_oids(viewer_oid)

        (
            posts_count,
            following_count,
            followers_count,
            liked_count,
            commented_count,
        ) = await asyncio.gather(
            post_col.count_documents(
                {"authorId": viewer_oid, "isDeleted": {"$ne": True}}
            ),
            _count_active_follows(
                "followerAuthId", "followingAuthId", viewer_oid, blocked_oids
            ),
            _count_active_follows(
                "followingAuthId", "followerAuthId", viewer_oid, blocked_oids
            ),
            _count_active_liked_posts(viewer_oid, blocked_oids),
            _count_active_commented_posts(viewer_oid, blocked_oids),
        )

        return {
            "postsCount": int(posts_count),
            "followingCount": int(following_count),
            "followersCount": int(followers_count),
            "likedPostsCount": int(liked_count),
            "commentedPostsCount": int(commented_count),
        }

    result: dict[str, int] = await cached_get_or_set(
        f"user:activity_summary:{viewer_oid}",
        _compute,
        base_ttl_seconds=60,
        cache_null=False,
    )
    return result


async def _get_follow_list(
    viewer: AuthUserPayload,
    query_params: dict[str, Any],
    *,
    direction: str,
) -> dict[str, Any]:
    """Cursor-paginated following/followers list with batch profile hydration."""
    viewer_oid = _oid(viewer["authId"])
    limit = _parse_limit(query_params.get("limit"), default=20)
    cursor_id = str(query_params.get("cursor", "")).strip()

    match_field = "followerAuthId" if direction == "following" else "followingAuthId"
    peer_field = "followingAuthId" if direction == "following" else "followerAuthId"

    blocked_oids = await _get_blocked_peer_oids(viewer_oid)
    filter_query: dict[str, Any] = {match_field: viewer_oid}
    if blocked_oids:
        filter_query[peer_field] = {"$nin": list(blocked_oids)}
    if cursor_id:
        filter_query["_id"] = {"$lt": _oid(cursor_id)}

    follow_col = UserFollow.get_pymongo_collection()
    edge_docs = (
        await follow_col.find(filter_query)
        .sort([("_id", -1)])
        .limit(limit + 1)
        .to_list(length=limit + 1)
    )

    has_more = len(edge_docs) > limit
    edges = edge_docs[:limit]
    next_cursor = str(edges[-1]["_id"]) if has_more and edges else None

    if not edges:
        return {
            "data": [],
            "meta": {"limit": limit, "nextCursor": None, "hasMore": False},
        }

    peer_oids = [edge[peer_field] for edge in edges]
    profile_projection = {
        "_id": 1,
        "authId": 1,
        "name": 1,
        "profile_image": 1,
        "playStyle": 1,
        "favoriteFormation": 1,
        "followerCount": 1,
        "followingCount": 1,
    }

    async def _fetch_following_set() -> set[ObjectId]:
        if direction == "following":
            return set(peer_oids)
        rows = (
            await follow_col.find(
                {"followerAuthId": viewer_oid, "followingAuthId": {"$in": peer_oids}},
                {"followingAuthId": 1},
            ).to_list(length=len(peer_oids))
        )
        return {row["followingAuthId"] for row in rows}

    auth_rows, user_rows, admin_rows, following_set = await asyncio.gather(
        Auth.get_pymongo_collection()
        .find({"_id": {"$in": peer_oids}, "isDeleted": {"$ne": True}}, {"_id": 1})
        .to_list(length=len(peer_oids)),
        User.get_pymongo_collection()
        .find({"authId": {"$in": peer_oids}}, profile_projection)
        .to_list(length=len(peer_oids)),
        Admin.get_pymongo_collection()
        .find({"authId": {"$in": peer_oids}}, profile_projection)
        .to_list(length=len(peer_oids)),
        _fetch_following_set(),
    )

    active_auth_ids = {row["_id"] for row in auth_rows}
    profiles_by_auth: dict[ObjectId, dict[str, Any]] = {}
    for row in admin_rows:
        profiles_by_auth[row["authId"]] = row
    for row in user_rows:
        profiles_by_auth[row["authId"]] = row

    items: list[dict[str, Any]] = []
    for edge in edges:
        peer_oid = edge[peer_field]
        if peer_oid not in active_auth_ids:
            continue
        prof = profiles_by_auth.get(peer_oid)
        if not prof:
            continue
        items.append(
            {
                "authId": str(peer_oid),
                "name": prof.get("name") or "Player",
                "profile_image": prof.get("profile_image"),
                "playStyle": prof.get("playStyle"),
                "favoriteFormation": prof.get("favoriteFormation"),
                "followerCount": int(prof.get("followerCount") or 0),
                "followingCount": int(prof.get("followingCount") or 0),
                "isFollowing": peer_oid in following_set,
                "followedAt": edge.get("createdAt"),
            }
        )

    return {
        "data": items,
        "meta": {
            "limit": limit,
            "nextCursor": next_cursor,
            "hasMore": has_more,
        },
    }


async def get_my_following(
    viewer: AuthUserPayload, query_params: dict[str, Any]
) -> dict[str, Any]:
    return await _get_follow_list(viewer, query_params, direction="following")


async def get_my_followers(
    viewer: AuthUserPayload, query_params: dict[str, Any]
) -> dict[str, Any]:
    return await _get_follow_list(viewer, query_params, direction="followers")


class UserSocialService:
    get_public_profile = staticmethod(get_public_profile)
    toggle_follow = staticmethod(toggle_follow)
    toggle_block = staticmethod(toggle_block)
    get_activity_summary = staticmethod(get_activity_summary)
    get_my_following = staticmethod(get_my_following)
    get_my_followers = staticmethod(get_my_followers)
    invalidate_activity_summary = staticmethod(invalidate_activity_summary)
