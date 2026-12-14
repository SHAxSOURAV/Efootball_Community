from __future__ import annotations

import asyncio
import hashlib
import re
from typing import Any

from beanie import PydanticObjectId
from bson import ObjectId
from pymongo import DESCENDING

from src.app.module.admin.admin_model import Admin
from src.app.module.admin.audit_log_model import AuditLog
from src.app.module.announcement.announcement_analytics_service import (
    compute_live_version_counts,
)
from src.app.module.announcement.announcement_audience_service import (
    active_auth_base_filter,
    build_audience_auth_filter,
    estimate_audience_count,
    load_targets_map,
    replace_announcement_targets,
)
from src.app.module.announcement.announcement_cache_service import (
    bump_announcement_cache_epoch,
)
from src.app.module.announcement.announcement_model import (
    Announcement,
    AnnouncementAudience,
    AnnouncementStatus,
    AnnouncementVersion,
)
from src.app.module.auth.auth_model import Auth
from src.app.module.user.user_model import User
from src.connection.socket_server import sio
from src.error.api_error import ApiError
from src.types.auth_types import AuthUserPayload
from src.util.base_document import utcnow
from src.util.enum import EnumAuditAction, EnumNotificationType, EnumSocketEvent
from src.util.fire_and_forget import fire_and_forget
from src.util.http_status import status
from src.util.logger import logger
from src.util.post_notification import broadcast_active_players_notification
from src.util.serialize import serialize


def _schedule_announcement_broadcast(
    *,
    announcement_id: str,
    title: str,
    content: str,
    priority: str,
    audience: str,
    target_roles: list[str],
    target_auth_ids: list[str],
) -> None:
    snippet = " ".join(content.strip().split())
    if len(snippet) > 120:
        snippet = f"{snippet[:117].rstrip()}..."
    auth_filter = build_audience_auth_filter(audience, target_roles, target_auth_ids)
    fire_and_forget(
        broadcast_active_players_notification(
            title=f"Announcement: {title}",
            message=snippet or "Tap to read the latest announcement.",
            notification_type=EnumNotificationType.ANNOUNCEMENT,
            auth_filter=auth_filter,
            data={
                "type": "announcement",
                "announcementId": announcement_id,
                "priority": priority,
            },
        )
    )


def _compute_content_hash(title: str, content: str) -> str:
    canonical = f"{title.strip()}\n---\n{content.strip()}".encode()
    return hashlib.sha256(canonical).hexdigest()


def _oid(raw: str, label: str = "announcementId") -> ObjectId:
    if not ObjectId.is_valid(str(raw)):
        raise ApiError(status.BAD_REQUEST, f"Invalid {label} format")
    return ObjectId(str(raw))


async def _write_audit(
    admin_user: AuthUserPayload,
    action: str,
    announcement_id: str,
    old_status: str,
    new_status: str,
    reason: str,
    ip: str,
    user_agent: str,
    metadata: dict[str, Any] | None = None,
) -> None:
    admin_oid = PydanticObjectId(str(admin_user["authId"]))
    await AuditLog(
        action=action,
        performedBy=admin_oid,
        performedByRole=str(admin_user.get("role", "ADMIN")),
        targetAuthId=admin_oid,
        targetEmail=str(admin_user.get("email", "")),
        targetRole=str(admin_user.get("role", "ADMIN")),
        reason=reason,
        oldStatus=old_status,
        newStatus=new_status,
        ip=ip,
        userAgent=user_agent,
        metadata={"announcementId": announcement_id, **(metadata or {})},
    ).insert()


async def _emit_live_announcement_update(
    announcement_id: str,
    audience: str,
    target_roles: list[str],
    target_auth_ids: list[str],
    priority: str,
) -> None:
    """Broadcast lightweight Socket.IO refresh hint so active clients refetch badges/modals."""
    try:
        payload = {"announcementId": announcement_id, "priority": priority}
        if audience == AnnouncementAudience.ALL.value or target_roles:
            await sio.emit(
                EnumSocketEvent.ANNOUNCEMENT_UPDATED, payload, room="app_users"
            )
            return
        if target_auth_ids:
            await asyncio.gather(
                *(
                    sio.emit(EnumSocketEvent.ANNOUNCEMENT_UPDATED, payload, room=aid)
                    for aid in target_auth_ids[:200]
                ),
                return_exceptions=True,
            )
    except Exception as exc:
        logger.warning(f"Socket announcement update emit failed: {exc}")


async def _ensure_version_snapshot(
    announcement_id: ObjectId,
    version: int,
    title: str,
    content: str,
    content_hash: str,
    requires_reack: bool,
    created_by: PydanticObjectId,
    change_note: str | None = None,
) -> None:
    ann_pid = PydanticObjectId(str(announcement_id))
    col = AnnouncementVersion.get_pymongo_collection()
    existing = await col.find_one(
        {"announcement_id": ann_pid, "version": version}, {"_id": 1}
    )
    if existing is None:
        await AnnouncementVersion(
            announcement_id=ann_pid,
            version=version,
            title=title,
            content=content,
            content_hash=content_hash,
            requires_reack=requires_reack,
            change_note=change_note,
            created_by=created_by,
        ).insert()


async def estimate_audience(payload: dict[str, Any]) -> dict[str, int]:
    count = await estimate_audience_count(
        str(payload.get("audience", AnnouncementAudience.ALL.value)),
        list(payload.get("target_roles") or []),
        list(payload.get("target_auth_ids") or []),
    )
    return {"estimatedAudience": count}


async def search_target_users(query: dict[str, Any]) -> list[dict[str, Any]]:
    search = str(query.get("q") or "").strip()
    limit = min(30, max(1, int(query.get("limit", 15))))
    filt: dict[str, Any] = active_auth_base_filter()
    if search:
        safe = re.escape(search)
        search_or: list[dict[str, Any]] = [
            {"name": {"$regex": safe, "$options": "i"}},
            {"email": {"$regex": safe, "$options": "i"}},
        ]
        if ObjectId.is_valid(search):
            search_or.append({"_id": ObjectId(search)})
        filt["$or"] = search_or

    rows = (
        await Auth.get_pymongo_collection()
        .find(filt, {"_id": 1, "name": 1, "email": 1, "role": 1})
        .sort([("createdAt", DESCENDING)])
        .limit(limit)
        .to_list(length=limit)
    )
    if not rows:
        return []

    auth_ids = [r["_id"] for r in rows]
    user_task = (
        User.get_pymongo_collection()
        .find({"authId": {"$in": auth_ids}}, {"authId": 1, "profile_image": 1})
        .to_list(length=len(auth_ids))
    )
    admin_ids = [r["_id"] for r in rows if r.get("role") in ("ADMIN", "SUPER_ADMIN")]
    if admin_ids:
        admin_task = (
            Admin.get_pymongo_collection()
            .find({"authId": {"$in": admin_ids}}, {"authId": 1, "profile_image": 1})
            .to_list(length=len(admin_ids))
        )
        user_docs, admin_docs = await asyncio.gather(user_task, admin_task)
    else:
        user_docs = await user_task
        admin_docs = []

    avatar_map = {
        doc["authId"]: doc.get("profile_image")
        for doc in [*user_docs, *admin_docs]
        if doc.get("authId")
    }
    for row in rows:
        row["profile_image"] = avatar_map.get(row["_id"])

    return serialize(rows)  # type: ignore[no-any-return]


async def create_announcement(
    admin_user: AuthUserPayload,
    payload: dict[str, Any],
    ip: str = "unknown",
    user_agent: str = "",
) -> dict[str, Any]:
    now = utcnow()
    admin_oid = PydanticObjectId(str(admin_user["authId"]))
    audience = str(payload["audience"])
    target_roles = list(payload.get("target_roles") or [])
    target_auth_ids = list(payload.get("target_auth_ids") or [])
    publish_now = bool(payload.get("publish_now", False))
    publish_at = payload.get("publish_at") or now
    expires_at = payload.get("expires_at")

    if expires_at and expires_at <= publish_at:
        raise ApiError(status.BAD_REQUEST, "expires_at must be later than publish_at")

    estimated = await estimate_audience_count(audience, target_roles, target_auth_ids)
    if publish_now and estimated <= 0:
        raise ApiError(
            status.BAD_REQUEST,
            "Cannot publish: estimated target audience is 0 active users.",
        )

    doc_status = (
        AnnouncementStatus.PUBLISHED.value
        if publish_now
        else AnnouncementStatus.DRAFT.value
    )
    title = payload["title"]
    content = payload["content"]
    content_hash = _compute_content_hash(title, content)

    ann = Announcement(
        title=title,
        content=content,
        content_hash=content_hash,
        type=payload["type"],
        priority=payload["priority"],
        requires_ack=bool(payload.get("requires_ack", False)),
        audience=AnnouncementAudience(audience),
        status=AnnouncementStatus(doc_status),
        version=1,
        publish_at=publish_at,
        expires_at=expires_at,
        created_by=admin_oid,
        updated_by=admin_oid,
        published_at=now if publish_now else None,
        estimated_audience=estimated,
    )
    await ann.insert()
    assert ann.id is not None
    await replace_announcement_targets(ann.id, audience, target_roles, target_auth_ids)

    if publish_now:
        await _ensure_version_snapshot(
            ann.id,
            1,
            title,
            content,
            content_hash,
            requires_reack=False,
            created_by=admin_oid,
            change_note="Initial publication",
        )
        await bump_announcement_cache_epoch()
        if publish_at <= now:
            fire_and_forget(
                _emit_live_announcement_update(
                    str(ann.id),
                    audience,
                    target_roles,
                    target_auth_ids,
                    str(ann.priority),
                )
            )
            _schedule_announcement_broadcast(
                announcement_id=str(ann.id),
                title=title,
                content=content,
                priority=str(ann.priority.value),
                audience=audience,
                target_roles=target_roles,
                target_auth_ids=target_auth_ids,
            )

    await _write_audit(
        admin_user,
        EnumAuditAction.ANNOUNCEMENT_PUBLISH
        if publish_now
        else EnumAuditAction.ANNOUNCEMENT_CREATE,
        str(ann.id),
        "none",
        doc_status,
        f"{'Published' if publish_now else 'Created draft'} announcement '{title}'",
        ip,
        user_agent,
        {"version": 1, "estimatedAudience": estimated},
    )
    return await get_admin_announcement_detail(str(ann.id))


async def update_announcement(
    admin_user: AuthUserPayload,
    announcement_id: str,
    payload: dict[str, Any],
    ip: str = "unknown",
    user_agent: str = "",
) -> dict[str, Any]:
    ann_oid = _oid(announcement_id)
    ann = await Announcement.get(ann_oid)
    if not ann or ann.isDeleted:
        raise ApiError(status.NOT_FOUND, "Announcement not found")

    admin_oid = PydanticObjectId(str(admin_user["authId"]))
    now = utcnow()
    targets_map = await load_targets_map([ann_oid])
    current_targets = targets_map.get(announcement_id, {"roles": [], "authIds": []})

    new_title = payload.get("title") or ann.title
    new_content = payload.get("content") or ann.content
    new_audience = str(payload.get("audience") or ann.audience.value)
    new_roles = (
        list(payload["target_roles"])
        if payload.get("target_roles") is not None
        else current_targets["roles"]
    )
    new_auth_ids = (
        list(payload["target_auth_ids"])
        if payload.get("target_auth_ids") is not None
        else current_targets["authIds"]
    )
    new_publish_at = payload.get("publish_at") or ann.publish_at
    new_expires_at = (
        None
        if payload.get("clear_expires_at")
        else (
            payload["expires_at"]
            if payload.get("expires_at") is not None
            else ann.expires_at
        )
    )
    if new_expires_at and new_expires_at <= new_publish_at:
        raise ApiError(status.BAD_REQUEST, "expires_at must be later than publish_at")

    if (
        new_audience == AnnouncementAudience.CUSTOM.value
        and not new_roles
        and not new_auth_ids
    ):
        raise ApiError(
            status.BAD_REQUEST,
            "Custom audience requires at least one target role or specific user",
        )

    estimated = await estimate_audience_count(new_audience, new_roles, new_auth_ids)
    if ann.status == AnnouncementStatus.PUBLISHED and estimated <= 0:
        raise ApiError(
            status.BAD_REQUEST,
            "Cannot keep published announcement with 0 targeted active users.",
        )

    new_hash = _compute_content_hash(new_title, new_content)
    require_reack = bool(payload.get("require_reack", False))
    change_note = payload.get("change_note")
    new_version = ann.version

    update_set: dict[str, Any] = {
        "title": new_title,
        "content": new_content,
        "content_hash": new_hash,
        "type": str(payload.get("type") or ann.type.value),
        "priority": str(payload.get("priority") or ann.priority.value),
        "requires_ack": (
            bool(payload["requires_ack"])
            if payload.get("requires_ack") is not None
            else ann.requires_ack
        ),
        "audience": new_audience,
        "publish_at": new_publish_at,
        "expires_at": new_expires_at,
        "estimated_audience": estimated,
        "updated_by": admin_oid,
        "updatedAt": now,
    }

    if ann.status == AnnouncementStatus.PUBLISHED and require_reack:
        new_version = ann.version + 1
        update_set["version"] = new_version
        update_set["read_count"] = 0
        update_set["ack_count"] = 0

    await Announcement.get_pymongo_collection().update_one(
        {"_id": ann_oid}, {"$set": update_set}
    )
    await replace_announcement_targets(ann_oid, new_audience, new_roles, new_auth_ids)

    if ann.status == AnnouncementStatus.PUBLISHED:
        if require_reack:
            await _ensure_version_snapshot(
                ann_oid,
                new_version,
                new_title,
                new_content,
                new_hash,
                requires_reack=True,
                created_by=admin_oid,
                change_note=change_note or f"Major update to v{new_version}",
            )
        else:
            await AnnouncementVersion.get_pymongo_collection().update_one(
                {"announcement_id": ann_oid, "version": new_version},
                {
                    "$set": {
                        "title": new_title,
                        "content": new_content,
                        "content_hash": new_hash,
                        "change_note": change_note or "Minor typo edit",
                        "updatedAt": now,
                    }
                },
            )
        await bump_announcement_cache_epoch()
        if new_publish_at <= now:
            fire_and_forget(
                _emit_live_announcement_update(
                    announcement_id,
                    new_audience,
                    new_roles,
                    new_auth_ids,
                    update_set["priority"],
                )
            )

    await _write_audit(
        admin_user,
        EnumAuditAction.ANNOUNCEMENT_UPDATE,
        announcement_id,
        f"v{ann.version}",
        f"v{new_version}",
        f"Updated announcement '{new_title}' (re-ack={require_reack})",
        ip,
        user_agent,
        {"requireReack": require_reack, "version": new_version},
    )
    return await get_admin_announcement_detail(announcement_id)


async def publish_announcement(
    admin_user: AuthUserPayload,
    announcement_id: str,
    ip: str = "unknown",
    user_agent: str = "",
) -> dict[str, Any]:
    ann_oid = _oid(announcement_id)
    ann = await Announcement.get(ann_oid)
    if not ann or ann.isDeleted:
        raise ApiError(status.NOT_FOUND, "Announcement not found")
    if ann.status == AnnouncementStatus.PUBLISHED:
        return await get_admin_announcement_detail(announcement_id)

    targets_map = await load_targets_map([ann_oid])
    t = targets_map.get(announcement_id, {"roles": [], "authIds": []})
    estimated = await estimate_audience_count(ann.audience.value, t["roles"], t["authIds"])
    if estimated <= 0:
        raise ApiError(
            status.BAD_REQUEST,
            "Cannot publish: estimated target audience is 0 active users.",
        )

    now = utcnow()
    admin_oid = PydanticObjectId(str(admin_user["authId"]))
    await Announcement.get_pymongo_collection().update_one(
        {"_id": ann_oid},
        {
            "$set": {
                "status": AnnouncementStatus.PUBLISHED.value,
                "published_at": ann.published_at or now,
                "archived_at": None,
                "estimated_audience": estimated,
                "updated_by": admin_oid,
                "updatedAt": now,
            }
        },
    )
    await _ensure_version_snapshot(
        ann_oid,
        ann.version,
        ann.title,
        ann.content,
        ann.content_hash,
        requires_reack=False,
        created_by=admin_oid,
        change_note="Published",
    )
    await bump_announcement_cache_epoch()
    if ann.publish_at <= now:
        fire_and_forget(
            _emit_live_announcement_update(
                announcement_id,
                ann.audience.value,
                t["roles"],
                t["authIds"],
                ann.priority.value,
            )
        )
        _schedule_announcement_broadcast(
            announcement_id=announcement_id,
            title=ann.title,
            content=ann.content,
            priority=ann.priority.value,
            audience=ann.audience.value,
            target_roles=t["roles"],
            target_auth_ids=t["authIds"],
        )
    await _write_audit(
        admin_user,
        EnumAuditAction.ANNOUNCEMENT_PUBLISH,
        announcement_id,
        ann.status.value,
        AnnouncementStatus.PUBLISHED.value,
        f"Published announcement '{ann.title}' v{ann.version}",
        ip,
        user_agent,
        {"version": ann.version, "estimatedAudience": estimated},
    )
    return await get_admin_announcement_detail(announcement_id)


async def archive_announcement(
    admin_user: AuthUserPayload,
    announcement_id: str,
    ip: str = "unknown",
    user_agent: str = "",
) -> dict[str, Any]:
    ann_oid = _oid(announcement_id)
    ann = await Announcement.get(ann_oid)
    if not ann or ann.isDeleted:
        raise ApiError(status.NOT_FOUND, "Announcement not found")

    now = utcnow()
    admin_oid = PydanticObjectId(str(admin_user["authId"]))
    await Announcement.get_pymongo_collection().update_one(
        {"_id": ann_oid},
        {
            "$set": {
                "status": AnnouncementStatus.ARCHIVED.value,
                "archived_at": now,
                "updated_by": admin_oid,
                "updatedAt": now,
            }
        },
    )
    await bump_announcement_cache_epoch()
    await _write_audit(
        admin_user,
        EnumAuditAction.ANNOUNCEMENT_ARCHIVE,
        announcement_id,
        ann.status.value,
        AnnouncementStatus.ARCHIVED.value,
        f"Archived / recalled announcement '{ann.title}'",
        ip,
        user_agent,
    )
    return await get_admin_announcement_detail(announcement_id)


async def restore_announcement(
    admin_user: AuthUserPayload,
    announcement_id: str,
    ip: str = "unknown",
    user_agent: str = "",
) -> dict[str, Any]:
    ann_oid = _oid(announcement_id)
    ann = await Announcement.get(ann_oid)
    if not ann:
        raise ApiError(status.NOT_FOUND, "Announcement not found")

    now = utcnow()
    admin_oid = PydanticObjectId(str(admin_user["authId"]))
    await Announcement.get_pymongo_collection().update_one(
        {"_id": ann_oid},
        {
            "$set": {
                "isDeleted": False,
                "deletedAt": None,
                "status": AnnouncementStatus.DRAFT.value,
                "archived_at": None,
                "updated_by": admin_oid,
                "updatedAt": now,
            }
        },
    )
    await bump_announcement_cache_epoch()
    await _write_audit(
        admin_user,
        EnumAuditAction.ANNOUNCEMENT_RESTORE,
        announcement_id,
        "deleted" if ann.isDeleted else ann.status.value,
        AnnouncementStatus.DRAFT.value,
        f"Restored announcement '{ann.title}' as draft",
        ip,
        user_agent,
    )
    return await get_admin_announcement_detail(announcement_id)


async def soft_delete_announcement(
    admin_user: AuthUserPayload,
    announcement_id: str,
    ip: str = "unknown",
    user_agent: str = "",
) -> dict[str, Any]:
    ann_oid = _oid(announcement_id)
    ann = await Announcement.get(ann_oid)
    if not ann or ann.isDeleted:
        raise ApiError(status.NOT_FOUND, "Announcement not found")

    now = utcnow()
    admin_oid = PydanticObjectId(str(admin_user["authId"]))
    await Announcement.get_pymongo_collection().update_one(
        {"_id": ann_oid},
        {
            "$set": {
                "isDeleted": True,
                "deletedAt": now,
                "updated_by": admin_oid,
                "updatedAt": now,
            }
        },
    )
    await bump_announcement_cache_epoch()
    await _write_audit(
        admin_user,
        EnumAuditAction.ANNOUNCEMENT_DELETE,
        announcement_id,
        ann.status.value,
        "soft_deleted",
        f"Soft-deleted announcement '{ann.title}'",
        ip,
        user_agent,
    )
    return {"id": announcement_id, "isDeleted": True}


async def list_admin_announcements(query: dict[str, Any]) -> dict[str, Any]:
    status_filter = str(query.get("status") or "all").strip().lower()
    search = str(query.get("search") or "").strip()
    page = max(1, int(query.get("page", 1)))
    limit = min(50, max(1, int(query.get("limit", 20))))
    skip = (page - 1) * limit

    filt: dict[str, Any] = {}
    if status_filter == "deleted":
        filt["isDeleted"] = True
    else:
        filt["isDeleted"] = {"$ne": True}
        if status_filter in ("draft", "published", "archived"):
            filt["status"] = status_filter

    if search:
        safe = re.escape(search)
        filt["$or"] = [
            {"title": {"$regex": safe, "$options": "i"}},
            {"content": {"$regex": safe, "$options": "i"}},
        ]

    col = Announcement.get_pymongo_collection()
    total, rows = await asyncio.gather(
        col.count_documents(filt),
        col.find(filt)
        .sort([("createdAt", DESCENDING)])
        .skip(skip)
        .limit(limit)
        .to_list(length=limit),
    )

    targets_map = await load_targets_map([r["_id"] for r in rows])
    items: list[dict[str, Any]] = []
    for r in rows:
        sid = str(r["_id"])
        t = targets_map.get(sid, {"roles": [], "authIds": []})
        estimated = int(r.get("estimated_audience", 0))
        acked = int(r.get("ack_count", 0))
        items.append(
            {
                **serialize(r),
                "targetRoles": t["roles"],
                "targetAuthIds": t["authIds"],
                "analytics": {
                    "estimatedAudience": estimated,
                    "readCount": int(r.get("read_count", 0)),
                    "ackCount": acked,
                    "pendingCount": max(0, estimated - acked),
                },
            }
        )

    return {
        "meta": {
            "page": page,
            "limit": limit,
            "total": total,
            "totalPage": max(1, (total + limit - 1) // limit),
        },
        "announcements": items,
    }


async def get_admin_announcement_detail(announcement_id: str) -> dict[str, Any]:
    ann_oid = _oid(announcement_id)
    doc = await Announcement.get_pymongo_collection().find_one({"_id": ann_oid})
    if not doc:
        raise ApiError(status.NOT_FOUND, "Announcement not found")

    targets_map, versions, live_counts = await asyncio.gather(
        load_targets_map([ann_oid]),
        AnnouncementVersion.get_pymongo_collection()
        .find({"announcement_id": ann_oid})
        .sort([("version", DESCENDING)])
        .to_list(length=50),
        compute_live_version_counts(ann_oid, int(doc.get("version", 1))),
    )
    t = targets_map.get(announcement_id, {"roles": [], "authIds": []})
    estimated = int(doc.get("estimated_audience", 0))
    if doc.get("status") == AnnouncementStatus.PUBLISHED.value:
        estimated = await estimate_audience_count(
            str(doc.get("audience", "all")), t["roles"], t["authIds"]
        )

    return {
        **serialize(doc),
        "targetRoles": t["roles"],
        "targetAuthIds": t["authIds"],
        "versions": serialize(versions),
        "analytics": {
            "estimatedAudience": estimated,
            "readCount": live_counts["readCount"],
            "ackCount": live_counts["ackCount"],
            "pendingCount": max(0, estimated - live_counts["ackCount"]),
        },
    }
