"""Hybrid Author Profile Sync & Live Hydration Service.

Combines:
1. Read-time Redis MGET + single MongoDB $in batch overlay (immediate consistency, zero N+1).
2. Write-time non-blocking Redis UNLINK + background PyMongo Async update_many propagation.
"""

import asyncio
import json
from typing import Any

from bson import ObjectId

from src.app.module.admin.admin_model import Admin
from src.app.module.post.post_interaction_model import PostComment
from src.app.module.post.post_model import Post
from src.app.module.user.user_model import User
from src.connection.connect_redis import get_redis_client
from src.util.cache_helpers import add_ttl_jitter
from src.util.fire_and_forget import fire_and_forget
from src.util.logger import error_logger

AUTHOR_CACHE_PREFIX = "cache:author:summary:"
AUTHOR_CACHE_TTL_SECONDS = 300
AUTHOR_SUMMARY_PROJECTION: dict[str, int] = {
    "_id": 0,
    "authId": 1,
    "name": 1,
    "profile_image": 1,
    "playStyle": 1,
    "favoriteFormation": 1,
    "winnerBadge": 1,
}


def _to_valid_oid(value: str) -> ObjectId | None:
    try:
        return ObjectId(value)
    except Exception:
        return None


def _format_summary(doc: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": doc.get("name") or "Player",
        "profile_image": doc.get("profile_image"),
        "playStyle": doc.get("playStyle"),
        "favoriteFormation": doc.get("favoriteFormation"),
        "winnerBadge": doc.get("winnerBadge"),
    }


async def invalidate_author_cache(*auth_ids: str | ObjectId) -> None:
    """Non-blocking Redis UNLINK for cached author summary snapshots."""
    client = get_redis_client()
    if client is None:
        return
    keys = [f"{AUTHOR_CACHE_PREFIX}{aid}" for aid in auth_ids if aid]
    if not keys:
        return
    try:
        await client.unlink(*keys)
    except Exception as exc:
        error_logger.error(f"Author cache unlink error: {exc}")


async def get_live_author_summaries(
    auth_ids: list[str],
) -> dict[str, dict[str, Any]]:
    """Batch-resolves author summaries via Redis MGET + single MongoDB $in fallback."""
    unique_ids: list[str] = []
    seen: set[str] = set()
    for raw_id in auth_ids:
        sid = str(raw_id or "").strip()
        if sid and sid not in seen and _to_valid_oid(sid) is not None:
            seen.add(sid)
            unique_ids.append(sid)

    if not unique_ids:
        return {}

    summaries: dict[str, dict[str, Any]] = {}
    client = get_redis_client()

    if client is not None:
        try:
            keys = [f"{AUTHOR_CACHE_PREFIX}{aid}" for aid in unique_ids]
            raw_vals = await client.mget(keys)
            for aid, raw in zip(unique_ids, raw_vals, strict=False):
                if raw:
                    parsed = json.loads(raw)
                    if isinstance(parsed, dict):
                        summaries[aid] = parsed
        except Exception as exc:
            error_logger.error(f"Author cache mget error: {exc}")

    missing_oids = [
        oid
        for aid in unique_ids
        if aid not in summaries and (oid := _to_valid_oid(aid)) is not None
    ]
    if not missing_oids:
        return summaries

    user_rows, admin_rows = await asyncio.gather(
        User.get_pymongo_collection()
        .find({"authId": {"$in": missing_oids}}, AUTHOR_SUMMARY_PROJECTION)
        .to_list(length=len(missing_oids)),
        Admin.get_pymongo_collection()
        .find({"authId": {"$in": missing_oids}}, AUTHOR_SUMMARY_PROJECTION)
        .to_list(length=len(missing_oids)),
    )

    fetched: dict[str, dict[str, Any]] = {}
    for row in [*admin_rows, *user_rows]:
        aid = str(row["authId"])
        formatted = _format_summary(row)
        summaries[aid] = formatted
        fetched[aid] = formatted

    if client is not None and fetched:
        try:
            async with client.pipeline(transaction=False) as pipe:
                for aid, val in fetched.items():
                    ttl = add_ttl_jitter(AUTHOR_CACHE_TTL_SECONDS)
                    pipe.set(
                        f"{AUTHOR_CACHE_PREFIX}{aid}",
                        json.dumps(val),
                        ex=max(1, ttl),
                    )
                await pipe.execute()
        except Exception as exc:
            error_logger.error(f"Author cache pipeline set error: {exc}")

    return summaries


async def hydrate_posts_authors(
    posts: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Overlays live author profile fields onto serialized Post dicts."""
    if not posts:
        return posts
    author_ids = [
        str(p.get("authorId") or (p.get("author") or {}).get("authId") or "")
        for p in posts
    ]
    summaries = await get_live_author_summaries(author_ids)
    if not summaries:
        return posts

    for post in posts:
        aid = str(post.get("authorId") or (post.get("author") or {}).get("authId") or "")
        live = summaries.get(aid)
        if not live:
            continue
        author = post.setdefault("author", {})
        author["name"] = live["name"]
        author["profile_image"] = live["profile_image"]
        author["playStyle"] = live["playStyle"]
        author["favoriteFormation"] = live["favoriteFormation"]
        author["winnerBadge"] = live.get("winnerBadge")
    return posts


async def hydrate_comments_authors(
    comments: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Overlays live author name & avatar onto serialized PostComment dicts."""
    if not comments:
        return comments
    summaries = await get_live_author_summaries(
        [str(c.get("authorId") or "") for c in comments]
    )
    if not summaries:
        return comments

    for comment in comments:
        live = summaries.get(str(comment.get("authorId") or ""))
        if not live:
            continue
        comment["authorName"] = live["name"]
        comment["authorImage"] = live["profile_image"]
        comment["authorBadge"] = live.get("winnerBadge")
    return comments


async def propagate_author_snapshots(
    auth_id: str | ObjectId, summary: dict[str, Any]
) -> None:
    """Propagates updated profile fields to stored Post and PostComment snapshots."""
    auth_oid = _to_valid_oid(str(auth_id))
    if auth_oid is None:
        return

    post_set: dict[str, Any] = {}
    comment_set: dict[str, Any] = {}

    if "name" in summary:
        post_set["author.name"] = summary["name"]
        comment_set["authorName"] = summary["name"]
    if "profile_image" in summary:
        post_set["author.profile_image"] = summary["profile_image"]
        comment_set["authorImage"] = summary["profile_image"]
    if "playStyle" in summary:
        post_set["author.playStyle"] = summary["playStyle"]
    if "favoriteFormation" in summary:
        post_set["author.favoriteFormation"] = summary["favoriteFormation"]
    if "winnerBadge" in summary:
        post_set["author.winnerBadge"] = summary["winnerBadge"]
        comment_set["authorBadge"] = summary["winnerBadge"]

    tasks = []
    if post_set:
        tasks.append(
            Post.get_pymongo_collection().update_many(
                {"authorId": auth_oid},
                {"$set": post_set},
            )
        )
    if comment_set:
        tasks.append(
            PostComment.get_pymongo_collection().update_many(
                {"authorId": auth_oid},
                {"$set": comment_set},
            )
        )

    if not tasks:
        return

    try:
        await asyncio.gather(*tasks)
    except Exception as exc:
        error_logger.error(
            f"Failed propagating author snapshot for {auth_oid}: {exc}"
        )


async def sync_author_profile_change(
    auth_id: str | ObjectId, profile_doc: dict[str, Any]
) -> None:
    """Invalidates live author cache immediately and propagates DB snapshots in background."""
    summary = _format_summary(profile_doc)
    await invalidate_author_cache(auth_id)
    fire_and_forget(propagate_author_snapshots(auth_id, summary))
