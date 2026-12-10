from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from src.app.module.announcement.announcement_audience_service import (
    load_targets_map,
    user_matches_announcement,
)
from src.app.module.announcement.announcement_model import (
    Announcement,
    AnnouncementPriority,
    AnnouncementStatus,
)
from src.config import config
from src.connection.connect_redis import get_redis_client
from src.util.base_document import utcnow
from src.util.cache_helpers import cached_get_or_set
from src.util.logger import logger
from src.util.serialize import serialize

CATALOG_CACHE_KEY = "ack:active_catalog"
CATALOG_EPOCH_KEY = "ack:catalog_epoch"
KILL_SWITCH_KEY = "ack:kill_switch"
CATALOG_TTL_SECONDS = 60
USER_SUMMARY_TTL_SECONDS = 45
EPOCH_TTL_SECONDS = 86400


def parse_iso_dt(val: Any) -> datetime | None:
    if isinstance(val, datetime):
        return val
    if isinstance(val, str) and val:
        return datetime.fromisoformat(val.replace("Z", "+00:00"))
    return None


async def get_catalog_epoch() -> str:
    client = get_redis_client()
    if client is None:
        return "0"
    try:
        val = await client.get(CATALOG_EPOCH_KEY)
        if val:
            return str(val)
        await client.set(CATALOG_EPOCH_KEY, "1", ex=EPOCH_TTL_SECONDS, nx=True)
        return "1"
    except Exception:
        return "0"


async def bump_announcement_cache_epoch() -> None:
    """O(1) instant invalidation for catalog + all per-user cached summaries."""
    client = get_redis_client()
    if client is None:
        return
    try:
        async with client.pipeline(transaction=False) as pipe:
            pipe.unlink(f"cache:{CATALOG_CACHE_KEY}")
            pipe.incr(CATALOG_EPOCH_KEY)
            pipe.expire(CATALOG_EPOCH_KEY, EPOCH_TTL_SECONDS)
            await pipe.execute()
    except Exception as exc:
        logger.warning(f"Failed to bump announcement cache epoch: {exc}")


async def invalidate_user_summary_cache(auth_id: str) -> None:
    client = get_redis_client()
    if client is None:
        return
    try:
        epoch = await get_catalog_epoch()
        await client.unlink(f"cache:ack:user_summary:{epoch}:{auth_id}")
    except Exception as exc:
        logger.warning(f"Failed to unlink user announcement cache: {exc}")


async def is_blocking_enabled() -> bool:
    """Checks Redis kill-switch override first, falling back to config default."""
    default_enabled = config.announcement.blocking_enabled
    client = get_redis_client()
    if client is None:
        return default_enabled
    try:
        raw = await client.get(KILL_SWITCH_KEY)
        if raw is None:
            return default_enabled
        return str(raw) == "1"
    except Exception:
        return default_enabled


async def get_active_catalog() -> list[dict[str, Any]]:
    """Fetch all currently published announcements (cached in Redis for 60s)."""

    async def _fetch() -> list[dict[str, Any]]:
        now = utcnow()
        docs = (
            await Announcement.get_pymongo_collection()
            .find(
                {
                    "isDeleted": {"$ne": True},
                    "status": AnnouncementStatus.PUBLISHED.value,
                    "$or": [{"expires_at": None}, {"expires_at": {"$gt": now}}],
                },
                {
                    "_id": 1,
                    "title": 1,
                    "content": 1,
                    "content_hash": 1,
                    "type": 1,
                    "priority": 1,
                    "requires_ack": 1,
                    "audience": 1,
                    "status": 1,
                    "version": 1,
                    "publish_at": 1,
                    "expires_at": 1,
                    "published_at": 1,
                    "createdAt": 1,
                },
            )
            .sort([("publish_at", -1), ("_id", -1)])
            .to_list(length=200)
        )
        ann_ids = [d["_id"] for d in docs]
        targets_map = await load_targets_map(ann_ids)

        items: list[dict[str, Any]] = []
        for doc in docs:
            sid = str(doc["_id"])
            t = targets_map.get(sid, {"roles": [], "authIds": []})
            items.append(
                {
                    **serialize(doc),
                    "targetRoles": t["roles"],
                    "targetAuthIds": t["authIds"],
                }
            )
        return items

    result = await cached_get_or_set(
        CATALOG_CACHE_KEY,
        _fetch,
        base_ttl_seconds=CATALOG_TTL_SECONDS,
        cache_null=False,
    )
    now = utcnow()
    visible: list[dict[str, Any]] = []
    for item in result or []:
        pub_at = parse_iso_dt(item.get("publish_at"))
        exp_at = parse_iso_dt(item.get("expires_at"))
        if pub_at and pub_at > now:
            continue
        if exp_at and exp_at <= now:
            continue
        visible.append(item)
    return visible


def compute_summary_from_ack_map(
    targeted: list[dict[str, Any]],
    ack_map: dict[tuple[str, int], dict[str, Any]],
    auth_id: str,
    role: str,
) -> dict[str, Any]:
    unread = 0
    pending_ack = 0
    blocking = 0
    for item in targeted:
        if not user_matches_announcement(item, auth_id, role):
            continue
        aid = str(item["_id"])
        version = int(item.get("version", 1))
        ack_row = ack_map.get((aid, version))
        if not ack_row or ack_row.get("read_at") is None:
            unread += 1
        if item.get("requires_ack") and (
            not ack_row or ack_row.get("acknowledged_at") is None
        ):
            pending_ack += 1
            if item.get("priority") == AnnouncementPriority.CRITICAL.value:
                blocking += 1

    return {
        "unreadCount": unread,
        "pendingAckCount": pending_ack,
        "blockingCount": blocking,
        "hasBlockingCritical": blocking > 0,
    }


async def read_cached_blocking_flag(auth_id: str) -> bool | None:
    """Return cached hasBlockingCritical boolean if present in Redis, else None."""
    client = get_redis_client()
    if client is None:
        return None
    try:
        epoch = await get_catalog_epoch()
        raw = await client.get(f"cache:ack:user_summary:{epoch}:{auth_id}")
        if raw:
            return bool(json.loads(raw).get("hasBlockingCritical"))
    except Exception:
        return None
    return None
