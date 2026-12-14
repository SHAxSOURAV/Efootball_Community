from __future__ import annotations

from typing import Any

from beanie import PydanticObjectId
from bson import ObjectId
from pymongo import DESCENDING
from pymongo.errors import DuplicateKeyError

from src.app.module.admin.audit_log_model import AuditLog
from src.app.module.release.release_model import AppRelease
from src.config import config
from src.connection.connect_redis import get_redis_client
from src.error.api_error import ApiError
from src.types.auth_types import AuthUserPayload
from src.util.base_document import utcnow
from src.util.cache_helpers import cached_get_or_set
from src.util.enum import EnumAuditAction, EnumNotificationType
from src.util.fire_and_forget import fire_and_forget
from src.util.http_status import status
from src.util.logger import logger
from src.util.post_notification import broadcast_active_players_notification
from src.util.s3 import (
    build_public_object_url,
    delete_file_from_s3,
    generate_presigned_download_url,
    generate_presigned_upload_url,
    head_s3_object,
    is_s3_configured,
)
from src.util.serialize import serialize

LATEST_CACHE_TTL_SECONDS = 60
PRESIGNED_UPLOAD_TTL_SECONDS = 900
PRESIGNED_DOWNLOAD_TTL_SECONDS = 900


def _cache_key(platform: str) -> str:
    return f"app_version:latest:{platform}"


def _schedule_release_broadcast(
    *,
    release_id: str,
    platform: str,
    version_name: str,
    version_code: int,
    force_update: bool,
) -> None:
    title = (
        f"Required Update: v{version_name}"
        if force_update
        else f"App Update Available: v{version_name}"
    )
    message = (
        f"A mandatory {platform} update (v{version_name}) is ready. Tap to update now."
        if force_update
        else f"Version {version_name} is now live with new improvements. Tap to update."
    )
    fire_and_forget(
        broadcast_active_players_notification(
            title=title,
            message=message,
            notification_type=EnumNotificationType.SYSTEM,
            data={
                "type": "app_update",
                "releaseId": release_id,
                "platform": platform,
                "versionCode": str(version_code),
                "versionName": version_name,
                "forceUpdate": str(force_update).lower(),
            },
        )
    )


async def invalidate_release_cache(platform: str) -> None:
    client = get_redis_client()
    if client is None:
        return
    try:
        await client.unlink(f"cache:{_cache_key(platform)}")
    except Exception as exc:
        logger.warning(f"Failed to unlink release cache for {platform}: {exc}")


def _oid(raw: str) -> ObjectId:
    if not ObjectId.is_valid(str(raw)):
        raise ApiError(status.BAD_REQUEST, "Invalid release id format")
    return ObjectId(str(raw))


async def _write_release_audit(
    admin_user: AuthUserPayload,
    action: str,
    release_id: str,
    old_status: str,
    new_status: str,
    reason: str,
    ip: str,
    user_agent: str,
    metadata: dict[str, Any] | None = None,
) -> None:
    try:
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
            metadata={"releaseId": release_id, **(metadata or {})},
        ).insert()
    except Exception as exc:
        logger.warning(f"Failed to write release audit log: {exc}")


async def create_upload_url(payload: dict[str, Any]) -> dict[str, Any]:
    platform = str(payload["platform"])
    version_code = int(payload["versionCode"])
    version_name = str(payload["versionName"])
    content_type = str(payload["contentType"])

    existing = await AppRelease.get_pymongo_collection().find_one(
        {"platform": platform, "versionCode": version_code},
        {"_id": 1},
    )
    if existing:
        raise ApiError(
            status.CONFLICT,
            f"Release {platform} v{version_code} already exists",
        )

    presigned = await generate_presigned_upload_url(
        folder=f"releases/{platform}",
        filename=f"efootball-v{version_name}-b{version_code}.apk",
        content_type=content_type,
        expires_in=PRESIGNED_UPLOAD_TTL_SECONDS,
        retention_category="releases",
        include_tagging=False,
    )
    if not presigned.get("configured"):
        raise ApiError(
            status.SERVICE_UNAVAILABLE,
            "Cloud storage is not configured on the server",
        )

    return {
        "uploadUrl": presigned["uploadUrl"],
        "objectKey": presigned["key"],
        "publicUrl": presigned["publicUrl"],
        "expiresIn": presigned["expiresIn"],
        "requiredHeaders": {"Content-Type": content_type},
    }


async def create_release(
    admin_user: AuthUserPayload,
    payload: dict[str, Any],
    ip: str = "unknown",
    user_agent: str = "",
) -> dict[str, Any]:
    platform = str(payload["platform"])
    version_code = int(payload["versionCode"])
    version_name = str(payload["versionName"])
    object_key = str(payload["objectKey"])
    sha256 = str(payload["sha256"])
    file_size = int(payload["fileSize"])
    changelog = str(payload["changelog"])
    force_update = bool(payload.get("forceUpdate", False))
    is_active = bool(payload.get("isActive", True))

    expected_prefix = f"releases/{platform}/"
    if not object_key.startswith(expected_prefix):
        raise ApiError(status.BAD_REQUEST, "Invalid release objectKey for platform")

    if is_s3_configured():
        meta = await head_s3_object(object_key)
        if not meta:
            raise ApiError(
                status.BAD_REQUEST,
                "Uploaded APK file was not found in cloud storage",
            )
        if meta.get("contentLength", 0) > 0:
            file_size = int(meta["contentLength"])

    download_url = build_public_object_url(object_key)
    admin_oid = (
        PydanticObjectId(str(admin_user["authId"]))
        if ObjectId.is_valid(str(admin_user.get("authId", "")))
        else None
    )

    doc = AppRelease(
        platform=platform,  # type: ignore[arg-type]
        versionCode=version_code,
        versionName=version_name,
        objectKey=object_key,
        downloadUrl=download_url,
        fileSize=file_size,
        sha256=sha256,
        changelog=changelog,
        forceUpdate=force_update,
        isActive=is_active,
        createdBy=admin_oid,
    )
    try:
        await doc.insert()
    except DuplicateKeyError as exc:
        raise ApiError(
            status.CONFLICT,
            f"Release {platform} v{version_code} already exists",
        ) from exc

    await invalidate_release_cache(platform)
    fire_and_forget(
        _write_release_audit(
            admin_user=admin_user,
            action=EnumAuditAction.RELEASE_CREATE,
            release_id=str(doc.id),
            old_status="NONE",
            new_status="ACTIVE" if is_active else "INACTIVE",
            reason=f"Published {platform} v{version_name} ({version_code})",
            ip=ip,
            user_agent=user_agent,
            metadata={
                "platform": platform,
                "versionCode": version_code,
                "versionName": version_name,
                "forceUpdate": force_update,
            },
        )
    )
    if is_active:
        _schedule_release_broadcast(
            release_id=str(doc.id),
            platform=platform,
            version_name=version_name,
            version_code=version_code,
            force_update=force_update,
        )
    return serialize(doc.model_dump(by_alias=True))


async def admin_list_releases(query: dict[str, Any]) -> dict[str, Any]:
    platform = str(query.get("platform") or "").strip().lower()
    page = max(1, int(query.get("page") or 1))
    limit = max(1, min(50, int(query.get("limit") or 20)))

    flt: dict[str, Any] = {}
    if platform in {"android", "ios"}:
        flt["platform"] = platform

    col = AppRelease.get_pymongo_collection()
    total = await col.count_documents(flt)
    skip = (page - 1) * limit
    cursor = (
        col.find(flt)
        .sort([("versionCode", DESCENDING), ("createdAt", DESCENDING)])
        .skip(skip)
        .limit(limit)
    )
    rows = await cursor.to_list(length=limit)
    total_page = max(1, (total + limit - 1) // limit)
    return {
        "releases": serialize(rows),
        "meta": {
            "page": page,
            "limit": limit,
            "total": total,
            "totalPage": total_page,
        },
    }


async def admin_update_release(
    admin_user: AuthUserPayload,
    release_id: str,
    payload: dict[str, Any],
    ip: str = "unknown",
    user_agent: str = "",
) -> dict[str, Any]:
    oid = _oid(release_id)
    col = AppRelease.get_pymongo_collection()
    existing = await col.find_one({"_id": oid})
    if not existing:
        raise ApiError(status.NOT_FOUND, "Release not found")

    updates: dict[str, Any] = {"updatedAt": utcnow()}
    for field in ("versionName", "changelog", "forceUpdate", "isActive"):
        if field in payload and payload[field] is not None:
            updates[field] = payload[field]

    await col.update_one({"_id": oid}, {"$set": updates})
    updated = await col.find_one({"_id": oid})
    if not updated:
        raise ApiError(status.NOT_FOUND, "Release not found")

    platform = str(updated.get("platform", "android"))
    await invalidate_release_cache(platform)

    toggled_only = set(updates.keys()) == {"isActive", "updatedAt"}
    old_active = bool(existing.get("isActive", True))
    new_active = bool(updated.get("isActive", True))
    fire_and_forget(
        _write_release_audit(
            admin_user=admin_user,
            action=(
                EnumAuditAction.RELEASE_TOGGLE
                if toggled_only
                else EnumAuditAction.RELEASE_UPDATE
            ),
            release_id=release_id,
            old_status="ACTIVE" if old_active else "INACTIVE",
            new_status="ACTIVE" if new_active else "INACTIVE",
            reason=(
                f"{'Enabled' if new_active else 'Disabled'} "
                f"{platform} v{updated.get('versionName')} ({updated.get('versionCode')})"
            ),
            ip=ip,
            user_agent=user_agent,
            metadata={"updatedFields": [k for k in updates if k != "updatedAt"]},
        )
    )
    if not old_active and new_active:
        _schedule_release_broadcast(
            release_id=release_id,
            platform=platform,
            version_name=str(updated.get("versionName") or ""),
            version_code=int(updated.get("versionCode") or 0),
            force_update=bool(updated.get("forceUpdate", False)),
        )
    return serialize(updated)


async def admin_delete_release(
    admin_user: AuthUserPayload,
    release_id: str,
    ip: str = "unknown",
    user_agent: str = "",
) -> None:
    oid = _oid(release_id)
    col = AppRelease.get_pymongo_collection()
    existing = await col.find_one({"_id": oid})
    if not existing:
        raise ApiError(status.NOT_FOUND, "Release not found")

    await col.delete_one({"_id": oid})
    platform = str(existing.get("platform", "android"))
    await invalidate_release_cache(platform)

    object_key = str(existing.get("objectKey") or "")
    if object_key:
        fire_and_forget(delete_file_from_s3(object_key))

    fire_and_forget(
        _write_release_audit(
            admin_user=admin_user,
            action=EnumAuditAction.RELEASE_DELETE,
            release_id=release_id,
            old_status="ACTIVE" if existing.get("isActive") else "INACTIVE",
            new_status="DELETED",
            reason=(
                f"Deleted {platform} v{existing.get('versionName')} "
                f"({existing.get('versionCode')})"
            ),
            ip=ip,
            user_agent=user_agent,
        )
    )


async def _fetch_latest_active_release(platform: str) -> dict[str, Any] | None:
    col = AppRelease.get_pymongo_collection()
    doc = await (
        col.find({"platform": platform, "isActive": True})
        .sort([("versionCode", DESCENDING)])
        .limit(1)
        .to_list(length=1)
    )
    if not doc:
        return None
    row = doc[0]
    forced_doc = await (
        col.find(
            {"platform": platform, "isActive": True, "forceUpdate": True},
            {"versionCode": 1},
        )
        .sort([("versionCode", DESCENDING)])
        .limit(1)
        .to_list(length=1)
    )
    min_required_code = int(forced_doc[0]["versionCode"]) if forced_doc else None
    return serialize(
        {
            "id": str(row["_id"]),
            "platform": row["platform"],
            "versionCode": int(row["versionCode"]),
            "versionName": str(row["versionName"]),
            "objectKey": str(row["objectKey"]),
            "downloadUrl": str(row["downloadUrl"]),
            "fileSize": int(row.get("fileSize", 0)),
            "sha256": str(row.get("sha256", "")),
            "changelog": str(row.get("changelog", "")),
            "forceUpdate": bool(row.get("forceUpdate", False)),
            "minRequiredVersionCode": min_required_code,
            "releasedAt": row.get("createdAt"),
        }
    )


async def get_latest_app_version(
    platform: str = "android",
    current_version_code: int | None = None,
) -> dict[str, Any]:
    clean_platform = platform.strip().lower()
    if clean_platform not in {"android", "ios"}:
        raise ApiError(status.BAD_REQUEST, "Invalid platform")

    async def _load_latest() -> dict[str, Any] | None:
        return await _fetch_latest_active_release(clean_platform)

    latest = await cached_get_or_set(
        cache_key=_cache_key(clean_platform),
        fetch_func=_load_latest,
        base_ttl_seconds=LATEST_CACHE_TTL_SECONDS,
        null_ttl_seconds=30,
    )
    if not latest:
        return {
            "hasUpdate": False,
            "forceUpdate": False,
            "latest": None,
        }

    download_url = str(latest["downloadUrl"])
    if not config.s3.public_url and is_s3_configured() and latest.get("objectKey"):
        try:
            download_url = await generate_presigned_download_url(
                str(latest["objectKey"]),
                expires_in=PRESIGNED_DOWNLOAD_TTL_SECONDS,
            )
        except Exception as exc:
            logger.warning(f"Presigned download URL fallback failed: {exc}")

    latest_code = int(latest["versionCode"])
    has_update = (
        current_version_code is not None and latest_code > current_version_code
    )
    min_required_raw = latest.get("minRequiredVersionCode")
    min_required_code = (
        int(min_required_raw) if min_required_raw is not None else None
    )
    is_forced = bool(
        has_update
        and (
            latest.get("forceUpdate", False)
            or (
                current_version_code is not None
                and min_required_code is not None
                and current_version_code < min_required_code
            )
        )
    )

    return {
        "hasUpdate": has_update,
        "forceUpdate": is_forced,
        "latest": {
            "id": latest["id"],
            "platform": latest["platform"],
            "versionCode": latest_code,
            "versionName": latest["versionName"],
            "downloadUrl": download_url,
            "fileSize": int(latest.get("fileSize", 0)),
            "sha256": latest.get("sha256", ""),
            "changelog": latest.get("changelog", ""),
            "forceUpdate": bool(latest.get("forceUpdate", False)),
            "releasedAt": latest.get("releasedAt"),
        },
    }
