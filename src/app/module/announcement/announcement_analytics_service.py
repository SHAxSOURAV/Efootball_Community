from __future__ import annotations

import asyncio
from typing import Any

from beanie import PydanticObjectId
from bson import ObjectId
from pymongo import DESCENDING

from src.app.module.admin.audit_log_model import AuditLog
from src.app.module.announcement.announcement_audience_service import (
    estimate_audience_count,
    iter_pending_reminder_user_batches,
    load_targets_map,
)
from src.app.module.announcement.announcement_cache_service import (
    KILL_SWITCH_KEY,
    is_blocking_enabled,
)
from src.app.module.announcement.announcement_model import (
    Announcement,
    AnnouncementAcknowledgement,
    AnnouncementStatus,
)
from src.app.module.auth.auth_model import Auth
from src.config import config
from src.connection.connect_redis import get_redis_client
from src.error.api_error import ApiError
from src.types.auth_types import AuthUserPayload
from src.util.base_document import utcnow
from src.util.enum import EnumAuditAction, EnumNotificationType
from src.util.fire_and_forget import fire_and_forget
from src.util.http_status import status
from src.util.logger import error_logger, logger
from src.util.post_notification import post_notification_batch
from src.util.serialize import serialize


def _oid(raw: str, label: str = "announcementId") -> ObjectId:
    if not ObjectId.is_valid(str(raw)):
        raise ApiError(status.BAD_REQUEST, f"Invalid {label} format")
    return ObjectId(str(raw))


async def compute_live_version_counts(
    ann_oid: ObjectId, version: int
) -> dict[str, int]:
    ack_col = AnnouncementAcknowledgement.get_pymongo_collection()
    read_count, ack_count = await asyncio.gather(
        ack_col.count_documents(
            {"announcement_id": ann_oid, "version": version, "read_at": {"$ne": None}}
        ),
        ack_col.count_documents(
            {
                "announcement_id": ann_oid,
                "version": version,
                "acknowledged_at": {"$ne": None},
            }
        ),
    )
    return {"readCount": int(read_count), "ackCount": int(ack_count)}


async def get_acknowledgements_list(
    announcement_id: str, query: dict[str, Any]
) -> dict[str, Any]:
    ann_oid = _oid(announcement_id)
    ann = await Announcement.get_pymongo_collection().find_one(
        {"_id": ann_oid}, {"version": 1}
    )
    if not ann:
        raise ApiError(status.NOT_FOUND, "Announcement not found")

    version = int(query.get("version") or ann.get("version", 1))
    only_acked = str(query.get("state") or "").lower()
    page = max(1, int(query.get("page", 1)))
    limit = min(50, max(1, int(query.get("limit", 20))))
    skip = (page - 1) * limit

    filt: dict[str, Any] = {"announcement_id": ann_oid, "version": version}
    if only_acked == "acked":
        filt["acknowledged_at"] = {"$ne": None}
    elif only_acked == "read_only":
        filt["read_at"] = {"$ne": None}
        filt["acknowledged_at"] = None

    ack_col = AnnouncementAcknowledgement.get_pymongo_collection()
    total, rows = await asyncio.gather(
        ack_col.count_documents(filt),
        ack_col.find(filt)
        .sort([("acknowledged_at", DESCENDING), ("read_at", DESCENDING)])
        .skip(skip)
        .limit(limit)
        .to_list(length=limit),
    )

    auth_oids = [r["auth_id"] for r in rows if r.get("auth_id")]
    auth_map: dict[str, dict[str, Any]] = {}
    if auth_oids:
        auth_docs = (
            await Auth.get_pymongo_collection()
            .find(
                {"_id": {"$in": auth_oids}},
                {"_id": 1, "name": 1, "email": 1, "role": 1},
            )
            .to_list(length=len(auth_oids))
        )
        auth_map = {str(a["_id"]): serialize(a) for a in auth_docs}

    enriched = []
    for r in rows:
        item = serialize(r)
        item["user"] = auth_map.get(str(r["auth_id"]), None)
        enriched.append(item)

    return {
        "meta": {
            "page": page,
            "limit": limit,
            "total": total,
            "totalPage": max(1, (total + limit - 1) // limit),
            "version": version,
        },
        "records": enriched,
    }


async def _dispatch_reminder_batches(
    announcement_id: str,
    title: str,
    version: int,
    priority: str,
    audience: str,
    target_roles: list[str],
    target_auth_ids: list[str],
) -> None:
    ann_oid = ObjectId(announcement_id)
    batch_size = config.announcement.reminder_batch_size
    total_sent = 0
    try:
        async for user_ids in iter_pending_reminder_user_batches(
            ann_oid, version, audience, target_roles, target_auth_ids, batch_size
        ):
            sent = await post_notification_batch(
                recipient_user_ids=user_ids,
                title=f"Action Required: {title}"
                if priority == "critical"
                else f"Announcement Reminder: {title}",
                message="Please review and acknowledge the latest announcement in your inbox.",
                notification_type=EnumNotificationType.ANNOUNCEMENT,
                data={
                    "type": EnumNotificationType.ANNOUNCEMENT,
                    "announcementId": announcement_id,
                    "version": version,
                    "priority": priority,
                },
            )
            total_sent += sent
            await asyncio.sleep(0.15)
        logger.info(
            f"Announcement reminder complete: id={announcement_id} v{version} sent={total_sent}"
        )
    except Exception as exc:
        error_logger.error(f"Reminder dispatch failed for {announcement_id}: {exc}")


async def send_reminder(
    admin_user: AuthUserPayload,
    announcement_id: str,
    ip: str = "unknown",
    user_agent: str = "",
) -> dict[str, Any]:
    ann_oid = _oid(announcement_id)
    ann = await Announcement.get(ann_oid)
    if not ann or ann.isDeleted or ann.status != AnnouncementStatus.PUBLISHED:
        raise ApiError(
            status.BAD_REQUEST,
            "Reminders can only be sent for published announcements.",
        )

    cooldown = config.announcement.reminder_cooldown_seconds
    client = get_redis_client()
    if client is not None:
        try:
            lock_key = f"ack:reminder_cooldown:{announcement_id}"
            acquired = await client.set(lock_key, "1", nx=True, ex=cooldown)
            if not acquired:
                ttl = await client.ttl(lock_key)
                raise ApiError(
                    status.TOO_MANY_REQUESTS,
                    f"Reminder cooldown active. Try again in {max(1, int(ttl))} seconds.",
                )
        except ApiError:
            raise
        except Exception as exc:
            logger.warning(f"Reminder cooldown check failed open: {exc}")

    targets_map = await load_targets_map([ann_oid])
    t = targets_map.get(announcement_id, {"roles": [], "authIds": []})

    now = utcnow()
    await Announcement.get_pymongo_collection().update_one(
        {"_id": ann_oid}, {"$set": {"last_reminder_at": now, "updatedAt": now}}
    )

    fire_and_forget(
        _dispatch_reminder_batches(
            announcement_id=announcement_id,
            title=ann.title,
            version=ann.version,
            priority=ann.priority.value,
            audience=ann.audience.value,
            target_roles=t["roles"],
            target_auth_ids=t["authIds"],
        )
    )

    admin_oid = PydanticObjectId(str(admin_user["authId"]))
    await AuditLog(
        action=EnumAuditAction.ANNOUNCEMENT_REMIND,
        performedBy=admin_oid,
        performedByRole=str(admin_user.get("role", "ADMIN")),
        targetAuthId=admin_oid,
        targetEmail=str(admin_user.get("email", "")),
        targetRole=str(admin_user.get("role", "ADMIN")),
        reason=f"Queued reminder broadcast for '{ann.title}' v{ann.version}",
        oldStatus=f"v{ann.version}",
        newStatus=f"v{ann.version}",
        ip=ip,
        userAgent=user_agent,
        metadata={"announcementId": announcement_id},
    ).insert()

    return {
        "queued": True,
        "cooldownSeconds": cooldown,
        "lastReminderAt": serialize(now),
    }


async def get_kill_switch_status() -> dict[str, bool]:
    return {"blockingEnabled": await is_blocking_enabled()}


async def set_kill_switch_status(
    admin_user: AuthUserPayload,
    payload: dict[str, Any],
    ip: str = "unknown",
    user_agent: str = "",
) -> dict[str, bool]:
    enabled = bool(payload["enabled"])
    client = get_redis_client()
    if client is not None:
        try:
            await client.set(KILL_SWITCH_KEY, "1" if enabled else "0", ex=30 * 86400)
        except Exception as exc:
            logger.warning(f"Failed to persist kill switch in Redis: {exc}")

    admin_oid = PydanticObjectId(str(admin_user["authId"]))
    await AuditLog(
        action=EnumAuditAction.ANNOUNCEMENT_KILL_SWITCH,
        performedBy=admin_oid,
        performedByRole=str(admin_user.get("role", "ADMIN")),
        targetAuthId=admin_oid,
        targetEmail=str(admin_user.get("email", "")),
        targetRole=str(admin_user.get("role", "ADMIN")),
        reason=payload.get("reason")
        or f"Critical blocking enforcement {'enabled' if enabled else 'disabled'}",
        oldStatus="unknown",
        newStatus="enabled" if enabled else "disabled",
        ip=ip,
        userAgent=user_agent,
        metadata={"announcementId": "global"},
    ).insert()
    return {"blockingEnabled": enabled}


async def reconcile_announcement_counters() -> None:
    """Periodic job reconciling cached read_count/ack_count against acknowledgement rows."""
    ann_col = Announcement.get_pymongo_collection()
    active_rows = (
        await ann_col.find(
            {"isDeleted": {"$ne": True}, "status": AnnouncementStatus.PUBLISHED.value},
            {"_id": 1, "version": 1, "audience": 1},
        )
        .to_list(length=200)
    )
    if not active_rows:
        return
    targets_map = await load_targets_map([r["_id"] for r in active_rows])
    for row in active_rows:
        oid = row["_id"]
        ver = int(row.get("version", 1))
        t = targets_map.get(str(oid), {"roles": [], "authIds": []})
        counts, estimated = await asyncio.gather(
            compute_live_version_counts(oid, ver),
            estimate_audience_count(
                str(row.get("audience", "all")), t["roles"], t["authIds"]
            ),
        )
        await ann_col.update_one(
            {"_id": oid, "version": ver},
            {
                "$set": {
                    "read_count": counts["readCount"],
                    "ack_count": counts["ackCount"],
                    "estimated_audience": estimated,
                }
            },
        )
