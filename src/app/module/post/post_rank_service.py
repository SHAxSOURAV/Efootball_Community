"""Personalized Feed Ranking Engine (Inventory -> Signals -> Score -> Diversity).

Adapted from Facebook's 4-step feed ranking architecture for 5,000+ users:
1. Inventory: IXSCAN top 250 recent non-deleted, low-report candidate posts.
2. Signals: Viewer eFootball profile (playStyle, favoriteFormation, favoritePlayer),
   post engagement (likes, comments, photos), and Redis affinity/seen sets.
3. Relevance Score: (Base + Affinity + Engagement - Penalty) / (AgeHours + 2)^1.5.
4. Diversity & Caching: Max 2 consecutive posts per author, cached 60s in Redis.
"""

from datetime import UTC, datetime
from typing import Any

from bson import ObjectId
from redis.exceptions import RedisError

from src.app.module.admin.admin_model import Admin
from src.app.module.post.post_model import Post
from src.app.module.user.user_model import User
from src.connection.connect_redis import RedisService, get_redis_client
from src.util.enum import EnumUserRole

CANDIDATE_POOL_LIMIT = 250
FEED_CACHE_TTL_SECONDS = 60
SEEN_TTL_SECONDS = 86400
AFFINITY_TTL_SECONDS = 7 * 86400


async def record_user_affinity(
    auth_id: str, author_id: str, tags: list[str]
) -> None:
    """Stores lightweight tag & author affinity signals in Redis with mandatory TTL."""
    client = get_redis_client()
    if not client:
        return
    try:
        tag_key = f"feed:affinity:tags:{auth_id}"
        author_key = f"feed:affinity:authors:{auth_id}"
        if tags:
            await client.sadd(tag_key, *tags[:10])  # type: ignore[misc]
            await client.expire(tag_key, AFFINITY_TTL_SECONDS)
        if author_id and author_id != auth_id:
            await client.sadd(author_key, author_id)  # type: ignore[misc]
            await client.expire(author_key, AFFINITY_TTL_SECONDS)
    except RedisError:
        pass


async def mark_posts_seen(auth_id: str, post_ids: list[str]) -> None:
    """Tracks recently shown post IDs per user for 24h to keep refreshes fresh."""
    if not post_ids:
        return
    client = get_redis_client()
    if not client:
        return
    try:
        key = f"feed:seen:{auth_id}"
        await client.sadd(key, *post_ids)  # type: ignore[misc]
        await client.expire(key, SEEN_TTL_SECONDS)
    except RedisError:
        pass


async def _get_viewer_signals(auth_id: str, role: str) -> dict[str, Any]:
    col = (
        Admin.get_pymongo_collection()
        if role in (EnumUserRole.ADMIN, EnumUserRole.SUPER_ADMIN)
        else User.get_pymongo_collection()
    )
    profile = await col.find_one(
        {"authId": ObjectId(auth_id)},
        {"playStyle": 1, "favoriteFormation": 1, "favoritePlayer": 1},
    )

    seen_ids: set[str] = set()
    liked_tags: set[str] = set()
    liked_authors: set[str] = set()
    client = get_redis_client()
    if client:
        try:
            seen_raw = await client.smembers(f"feed:seen:{auth_id}")  # type: ignore[misc]
            tags_raw = await client.smembers(f"feed:affinity:tags:{auth_id}")  # type: ignore[misc]
            authors_raw = await client.smembers(f"feed:affinity:authors:{auth_id}")  # type: ignore[misc]
            seen_ids = {str(x) for x in seen_raw}
            liked_tags = {str(x) for x in tags_raw}
            liked_authors = {str(x) for x in authors_raw}
        except RedisError:
            pass

    return {
        "playStyle": (profile or {}).get("playStyle"),
        "favoriteFormation": (profile or {}).get("favoriteFormation"),
        "favoritePlayer": ((profile or {}).get("favoritePlayer") or "").strip().lower(),
        "seenIds": seen_ids,
        "likedTags": liked_tags,
        "likedAuthors": liked_authors,
    }


def _score_post(
    doc: dict[str, Any], signals: dict[str, Any], now: datetime
) -> float:
    author = doc.get("author") or {}
    post_id = str(doc["_id"])
    author_id = str(doc.get("authorId", ""))

    affinity = 0.0
    if signals["playStyle"] and author.get("playStyle") == signals["playStyle"]:
        affinity += 3.0
    if (
        signals["favoriteFormation"]
        and author.get("favoriteFormation") == signals["favoriteFormation"]
    ):
        affinity += 2.5

    fav_player = signals["favoritePlayer"]
    if fav_player:
        haystack = " ".join(
            [
                str(doc.get("headline") or ""),
                str(doc.get("body") or ""),
                " ".join(doc.get("tags") or []),
            ]
        ).lower()
        if fav_player in haystack:
            affinity += 4.0

    post_tags = {str(t).lower() for t in (doc.get("tags") or [])}
    if post_tags and (post_tags & signals["likedTags"]):
        affinity += 3.5
    if author_id in signals["likedAuthors"]:
        affinity += 3.0

    like_count = int(doc.get("likeCount") or 0)
    comment_count = int(doc.get("commentCount") or 0)
    has_photo = 1.5 if (doc.get("photos") or []) else 0.0
    engagement = like_count * 1.0 + comment_count * 2.5 + has_photo

    report_penalty = int(doc.get("reportCount") or 0) * 5.0
    seen_penalty = 4.0 if post_id in signals["seenIds"] else 0.0

    created_at = doc.get("createdAt") or now
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=UTC)
    age_hours = max(0.0, (now - created_at).total_seconds() / 3600.0)

    numerator = 1.0 + affinity + engagement - report_penalty - seen_penalty
    return numerator / ((age_hours + 2.0) ** 1.5)


def _apply_diversity(scored_docs: list[dict[str, Any]]) -> list[str]:
    """Prevents >2 consecutive posts by the same author in the feed."""
    remaining = list(scored_docs)
    ordered_ids: list[str] = []
    last_authors: list[str] = []

    while remaining:
        picked_idx = 0
        for idx, doc in enumerate(remaining):
            aid = str(doc.get("authorId", ""))
            if (
                len(last_authors) >= 2
                and last_authors[-1] == aid
                and last_authors[-2] == aid
            ):
                continue
            picked_idx = idx
            break

        chosen = remaining.pop(picked_idx)
        ordered_ids.append(str(chosen["_id"]))
        last_authors.append(str(chosen.get("authorId", "")))

    return ordered_ids


async def get_ranked_post_ids(
    auth_id: str, role: str, force_refresh: bool = False
) -> list[str]:
    """Returns cached or freshly ranked post IDs for the viewer."""
    cache_key = f"feed:foryou:{auth_id}"
    if not force_refresh:
        cached = await RedisService.get_json(cache_key)
        if isinstance(cached, list):
            return [str(x) for x in cached]

    col = Post.get_pymongo_collection()
    cursor = (
        col.find(
            {"isDeleted": {"$ne": True}, "reportCount": {"$lt": 3}},
            {
                "_id": 1,
                "authorId": 1,
                "author.playStyle": 1,
                "author.favoriteFormation": 1,
                "headline": 1,
                "body": 1,
                "tags": 1,
                "photos": 1,
                "likeCount": 1,
                "commentCount": 1,
                "reportCount": 1,
                "createdAt": 1,
            },
        )
        .sort([("_id", -1)])
        .limit(CANDIDATE_POOL_LIMIT)
    )
    candidates = await cursor.to_list(length=CANDIDATE_POOL_LIMIT)
    if not candidates:
        return []

    signals = await _get_viewer_signals(auth_id, role)
    now = datetime.now(UTC)
    candidates.sort(key=lambda d: _score_post(d, signals, now), reverse=True)
    ranked_ids = _apply_diversity(candidates)

    await RedisService.set_json(
        cache_key, ranked_ids, ttl_seconds=FEED_CACHE_TTL_SECONDS
    )
    return ranked_ids
