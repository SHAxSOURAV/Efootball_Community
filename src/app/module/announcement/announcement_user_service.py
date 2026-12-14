from __future__ import annotations

import asyncio
from typing import Any

from beanie import PydanticObjectId
from bson import ObjectId
from fastapi import Request
from pymongo.errors import DuplicateKeyError

from src.app.module.announcement.announcement_audience_service import (
    user_matches_announcement,
)
from src.app.module.announcement.announcement_cache_service import (
    USER_SUMMARY_TTL_SECONDS,
    compute_summary_from_ack_map,
    get_active_catalog,
    get_catalog_epoch,
    invalidate_user_summary_cache,
    is_blocking_enabled,
    parse_iso_dt,
    read_cached_blocking_flag,
)
from src.app.module.announcement.announcement_model import (
    Announcement,
    AnnouncementAcknowledgement,
    AnnouncementPriority,
)
from src.error.api_error import ApiError
from src.types.auth_types import AuthUserPayload
from src.util.base_document import utcnow
from src.util.cache_helpers import cached_get_or_set
from src.util.enum import EnumUserRole
from src.util.http_status import status
from src.util.logger import logger
from src.util.post_notification import resolve_profile_user_ids
from src.util.request_body import get_trusted_client_ip
from src.util.serialize import serialize

_PRIORITY_RANK: dict[str, int] = {
    AnnouncementPriority.CRITICAL.value: 0,
    AnnouncementPriority.HIGH.value: 1,
    AnnouncementPriority.MEDIUM.value: 2,
    AnnouncementPriority.LOW.value: 3,
}


def _to_oid(raw: str, label: str = "ID") -> ObjectId:
    if not ObjectId.is_valid(str(raw)):
        raise ApiError(status.BAD_REQUEST, f"Invalid {label} format")
    return ObjectId(str(raw))


async def _fetch_user_ack_map(
    auth_oid: ObjectId,
    targeted_items: list[dict[str, Any]],
) -> dict[tuple[str, int], dict[str, Any]]:
    if not targeted_items:
        return {}
    ann_oids = [ObjectId(str(item["_id"])) for item in targeted_items]
    rows = (
        await AnnouncementAcknowledgement.get_pymongo_collection()
        .find(
            {
                "auth_id": auth_oid,
                "announcement_id": {"$in": ann_oids},
                "isDeleted": {"$ne": True},
            },
            {
                "announcement_id": 1,
                "version": 1,
                "read_at": 1,
                "acknowledged_at": 1,
            },
        )
        .to_list(length=max(200, len(ann_oids) * 3))
    )
    return {(str(r["announcement_id"]), int(r["version"])): r for r in rows}


async def get_my_announcements(
    user_data: AuthUserPayload,
    query: dict[str, Any],
) -> dict[str, Any]:
    """Return active announcements targeted to the active user with read/ack state."""
    auth_id = str(user_data["authId"])
    role = str(user_data.get("role") or EnumUserRole.USER)
    auth_oid = _to_oid(auth_id, "authId")

    catalog = await get_active_catalog()
    targeted = [
        item for item in catalog if user_matches_announcement(item, auth_id, role)
    ]
    ack_map = await _fetch_user_ack_map(auth_oid, targeted)

    enriched: list[dict[str, Any]] = []
    unread_count = 0
    pending_ack_count = 0
    blocking_count = 0
    filter_type = str(query.get("type") or "").strip().lower()
    only_pending = str(query.get("pending") or "").lower() == "true"

    for item in targeted:
        aid = str(item["_id"])
        version = int(item.get("version", 1))
        ack_row = ack_map.get((aid, version))
        read_at = ack_row.get("read_at") if ack_row else None
        ack_at = ack_row.get("acknowledged_at") if ack_row else None

        is_read = read_at is not None
        is_acked = ack_at is not None
        requires_ack = bool(item.get("requires_ack"))
        is_critical_blocking = (
            requires_ack
            and item.get("priority") == AnnouncementPriority.CRITICAL.value
            and not is_acked
        )

        if not is_read:
            unread_count += 1
        if requires_ack and not is_acked:
            pending_ack_count += 1
        if is_critical_blocking:
            blocking_count += 1

        if filter_type and item.get("type") != filter_type:
            continue
        if only_pending and not (requires_ack and not is_acked) and is_read:
            continue

        enriched.append(
            {
                "_id": aid,
                "title": item["title"],
                "content": item["content"],
                "content_hash": item["content_hash"],
                "type": item["type"],
                "priority": item["priority"],
                "requires_ack": requires_ack,
                "version": version,
                "publish_at": item["publish_at"],
                "expires_at": item.get("expires_at"),
                "isRead": is_read,
                "readAt": serialize(read_at),
                "isAcknowledged": is_acked,
                "acknowledgedAt": serialize(ack_at),
                "isBlocking": is_critical_blocking,
            }
        )

    enriched.sort(
        key=lambda x: (
            0 if x["isBlocking"] else 1,
            _PRIORITY_RANK.get(str(x["priority"]), 9),
            -(parse_iso_dt(x["publish_at"]) or utcnow()).timestamp(),
        )
    )

    page = max(1, int(query.get("page", 1)))
    limit = min(50, max(1, int(query.get("limit", 20))))
    total = len(enriched)
    start = (page - 1) * limit
    return {
        "meta": {
            "page": page,
            "limit": limit,
            "total": total,
            "totalPage": max(1, (total + limit - 1) // limit),
            "unreadCount": unread_count,
            "pendingAckCount": pending_ack_count,
            "blockingCount": blocking_count,
        },
        "announcements": enriched[start : start + limit],
    }


async def _compute_user_summary(auth_id: str, role: str) -> dict[str, Any]:
    epoch = await get_catalog_epoch()
    cache_key = f"ack:user_summary:{epoch}:{auth_id}"

    async def _compute() -> dict[str, Any]:
        auth_oid = _to_oid(auth_id, "authId")
        catalog = await get_active_catalog()
        targeted = [
            item for item in catalog if user_matches_announcement(item, auth_id, role)
        ]
        if not targeted:
            return {
                "unreadCount": 0,
                "pendingAckCount": 0,
                "blockingCount": 0,
                "hasBlockingCritical": False,
            }
        ack_map = await _fetch_user_ack_map(auth_oid, targeted)
        return compute_summary_from_ack_map(targeted, ack_map, auth_id, role)

    summary: dict[str, Any] = await cached_get_or_set(
        cache_key,
        _compute,
        base_ttl_seconds=USER_SUMMARY_TTL_SECONDS,
        cache_null=False,
    )
    return {**summary, "blockingEnabled": await is_blocking_enabled()}


async def get_user_summary(user_data: AuthUserPayload) -> dict[str, Any]:
    """Fast cached summary for sidebar/header badge & blocking state."""
    auth_id = str(user_data["authId"])
    role = str(user_data.get("role") or EnumUserRole.USER)
    return await _compute_user_summary(auth_id, role)


async def get_blocking_queue(user_data: AuthUserPayload) -> list[dict[str, Any]]:
    """Return ordered list of unacknowledged critical announcements (oldest first)."""
    if not await is_blocking_enabled():
        return []
    auth_id = str(user_data["authId"])
    role = str(user_data.get("role") or EnumUserRole.USER)
    if role in (EnumUserRole.ADMIN, EnumUserRole.SUPER_ADMIN):
        return []

    auth_oid = _to_oid(auth_id, "authId")
    catalog = await get_active_catalog()
    critical_targeted = [
        item
        for item in catalog
        if item.get("requires_ack")
        and item.get("priority") == AnnouncementPriority.CRITICAL.value
        and user_matches_announcement(item, auth_id, role)
    ]
    if not critical_targeted:
        return []

    ack_map = await _fetch_user_ack_map(auth_oid, critical_targeted)
    queue: list[dict[str, Any]] = []
    for item in critical_targeted:
        aid = str(item["_id"])
        version = int(item.get("version", 1))
        ack_row = ack_map.get((aid, version))
        if ack_row and ack_row.get("acknowledged_at") is not None:
            continue
        queue.append(
            {
                "_id": aid,
                "title": item["title"],
                "content": item["content"],
                "content_hash": item["content_hash"],
                "type": item["type"],
                "priority": item["priority"],
                "requires_ack": True,
                "version": version,
                "publish_at": item["publish_at"],
                "expires_at": item.get("expires_at"),
            }
        )

    queue.sort(key=lambda x: (parse_iso_dt(x["publish_at"]) or utcnow()).timestamp())
    return queue


async def has_pending_critical_ack(auth_id: str, role: str) -> bool:
    """Middleware guard check: fast Redis lookup with fail-open on error."""
    if role in (EnumUserRole.ADMIN, EnumUserRole.SUPER_ADMIN):
        return False
    try:
        if not await is_blocking_enabled():
            return False
        cached = await read_cached_blocking_flag(auth_id)
        if cached is not None:
            return cached
        summary = await _compute_user_summary(auth_id, role)
        return bool(summary.get("hasBlockingCritical"))
    except Exception as exc:
        logger.warning(f"Critical ack middleware check failed open: {exc}")
        return False


async def _get_authorized_active_announcement(
    user_data: AuthUserPayload,
    announcement_id: str,
) -> dict[str, Any]:
    auth_id = str(user_data["authId"])
    role = str(user_data.get("role") or EnumUserRole.USER)
    _to_oid(announcement_id, "announcementId")
    catalog = await get_active_catalog()
    match = next((item for item in catalog if str(item["_id"]) == announcement_id), None)
    if not match or not user_matches_announcement(match, auth_id, role):
        raise ApiError(status.NOT_FOUND, "Announcement not found")
    return match


async def get_announcement_detail(
    user_data: AuthUserPayload,
    announcement_id: str,
) -> dict[str, Any]:
    """Retrieve single targeted announcement with user's read/ack status (IDOR safe)."""
    item = await _get_authorized_active_announcement(user_data, announcement_id)
    auth_oid = _to_oid(str(user_data["authId"]), "authId")
    version = int(item.get("version", 1))
    ack_row = await AnnouncementAcknowledgement.get_pymongo_collection().find_one(
        {
            "announcement_id": ObjectId(announcement_id),
            "auth_id": auth_oid,
            "version": version,
        },
        {"read_at": 1, "acknowledged_at": 1},
    )
    return {
        "_id": str(item["_id"]),
        "title": item["title"],
        "content": item["content"],
        "content_hash": item["content_hash"],
        "type": item["type"],
        "priority": item["priority"],
        "requires_ack": bool(item.get("requires_ack")),
        "version": version,
        "publish_at": item["publish_at"],
        "expires_at": item.get("expires_at"),
        "isRead": bool(ack_row and ack_row.get("read_at")),
        "readAt": serialize(ack_row.get("read_at")) if ack_row else None,
        "isAcknowledged": bool(ack_row and ack_row.get("acknowledged_at")),
        "acknowledgedAt": serialize(ack_row.get("acknowledged_at")) if ack_row else None,
    }


async def _resolve_single_user_oid(
    auth_id: str, user_data: AuthUserPayload
) -> ObjectId | None:
    raw_uid = user_data.get("userId")
    if raw_uid and ObjectId.is_valid(str(raw_uid)):
        return ObjectId(str(raw_uid))
    mapping = await resolve_profile_user_ids([auth_id])
    resolved = mapping.get(auth_id)
    return ObjectId(resolved) if resolved and ObjectId.is_valid(resolved) else None


async def mark_read(
    user_data: AuthUserPayload,
    announcement_id: str,
    request: Request,
) -> dict[str, Any]:
    """Idempotent first-write-wins read marker using lazy insertion."""
    item = await _get_authorized_active_announcement(user_data, announcement_id)
    auth_id = str(user_data["authId"])
    auth_oid = _to_oid(auth_id, "authId")
    ann_oid = ObjectId(announcement_id)
    version = int(item.get("version", 1))
    now = utcnow()
    user_oid = await _resolve_single_user_oid(auth_id, user_data)

    ack_col = AnnouncementAcknowledgement.get_pymongo_collection()
    ip = get_trusted_client_ip(request)
    user_agent = request.headers.get("user-agent", "")[:300]

    upserted = False
    try:
        res = await ack_col.update_one(
            {"announcement_id": ann_oid, "auth_id": auth_oid, "version": version},
            {
                "$setOnInsert": {
                    "announcement_id": ann_oid,
                    "auth_id": auth_oid,
                    "user_id": user_oid,
                    "version": version,
                    "content_hash": item["content_hash"],
                    "read_at": now,
                    "acknowledged_at": None,
                    "ip_address": ip,
                    "user_agent": user_agent,
                    "isDeleted": False,
                    "deletedAt": None,
                    "createdAt": now,
                    "updatedAt": now,
                }
            },
            upsert=True,
        )
        upserted = res.upserted_id is not None
    except DuplicateKeyError:
        upserted = False

    if not upserted:
        fill_res = await ack_col.update_one(
            {
                "announcement_id": ann_oid,
                "auth_id": auth_oid,
                "version": version,
                "read_at": None,
            },
            {"$set": {"read_at": now, "updatedAt": now}},
        )
        upserted = fill_res.modified_count > 0

    if upserted:
        await asyncio.gather(
            Announcement.get_pymongo_collection().update_one(
                {"_id": ann_oid, "version": version}, {"$inc": {"read_count": 1}}
            ),
            invalidate_user_summary_cache(auth_id),
        )

    doc = await ack_col.find_one(
        {"announcement_id": ann_oid, "auth_id": auth_oid, "version": version},
        {"read_at": 1, "acknowledged_at": 1},
    )
    return {
        "announcementId": announcement_id,
        "version": version,
        "readAt": serialize(doc.get("read_at") if doc else now),
        "acknowledgedAt": serialize(doc.get("acknowledged_at") if doc else None),
    }


async def acknowledge(
    user_data: AuthUserPayload,
    announcement_id: str,
    payload: dict[str, Any],
    request: Request,
) -> dict[str, Any]:
    """Idempotent version-checked acknowledgement with UTC server timestamp & IP proof."""
    item = await _get_authorized_active_announcement(user_data, announcement_id)
    current_version = int(item.get("version", 1))
    if int(payload["version"]) != current_version:
        raise ApiError(
            status.CONFLICT,
            "This announcement was updated. Please review the latest version before acknowledging.",
            code="ANNOUNCEMENT_VERSION_CHANGED",
            details={"latestVersion": current_version},
        )

    auth_id = str(user_data["authId"])
    auth_oid = _to_oid(auth_id, "authId")
    ann_oid = ObjectId(announcement_id)
    now = utcnow()
    user_oid = await _resolve_single_user_oid(auth_id, user_data)
    ip = get_trusted_client_ip(request)
    user_agent = request.headers.get("user-agent", "")[:300]

    ack_col = AnnouncementAcknowledgement.get_pymongo_collection()
    existing = await ack_col.find_one(
        {"announcement_id": ann_oid, "auth_id": auth_oid, "version": current_version},
        {"read_at": 1, "acknowledged_at": 1},
    )
    if existing and existing.get("acknowledged_at") is not None:
        return {
            "announcementId": announcement_id,
            "version": current_version,
            "readAt": serialize(existing.get("read_at")),
            "acknowledgedAt": serialize(existing.get("acknowledged_at")),
            "alreadyAcknowledged": True,
        }

    newly_read = existing is None or existing.get("read_at") is None
    newly_acked = False
    try:
        if existing is None:
            res = await ack_col.update_one(
                {
                    "announcement_id": ann_oid,
                    "auth_id": auth_oid,
                    "version": current_version,
                },
                {
                    "$setOnInsert": {
                        "announcement_id": ann_oid,
                        "auth_id": auth_oid,
                        "user_id": user_oid,
                        "version": current_version,
                        "content_hash": item["content_hash"],
                        "read_at": now,
                        "acknowledged_at": now,
                        "ip_address": ip,
                        "user_agent": user_agent,
                        "isDeleted": False,
                        "deletedAt": None,
                        "createdAt": now,
                        "updatedAt": now,
                    }
                },
                upsert=True,
            )
            newly_acked = res.upserted_id is not None
        else:
            update_fields: dict[str, Any] = {
                "acknowledged_at": now,
                "ip_address": ip,
                "user_agent": user_agent,
                "content_hash": item["content_hash"],
                "updatedAt": now,
            }
            if existing.get("read_at") is None:
                update_fields["read_at"] = now
            res = await ack_col.update_one(
                {
                    "announcement_id": ann_oid,
                    "auth_id": auth_oid,
                    "version": current_version,
                    "acknowledged_at": None,
                },
                {"$set": update_fields},
            )
            newly_acked = res.modified_count > 0
    except DuplicateKeyError:
        newly_acked = False

    if newly_acked:
        inc_fields: dict[str, int] = {"ack_count": 1}
        if newly_read:
            inc_fields["read_count"] = 1
        await asyncio.gather(
            Announcement.get_pymongo_collection().update_one(
                {"_id": ann_oid, "version": current_version}, {"$inc": inc_fields}
            ),
            invalidate_user_summary_cache(auth_id),
        )

    final_doc = await ack_col.find_one(
        {"announcement_id": ann_oid, "auth_id": auth_oid, "version": current_version},
        {"read_at": 1, "acknowledged_at": 1},
    )
    return {
        "announcementId": announcement_id,
        "version": current_version,
        "readAt": serialize(final_doc.get("read_at") if final_doc else now),
        "acknowledgedAt": serialize(
            final_doc.get("acknowledged_at") if final_doc else now
        ),
        "alreadyAcknowledged": False,
    }


def _unused_import_guard() -> type[PydanticObjectId]:
    return PydanticObjectId
