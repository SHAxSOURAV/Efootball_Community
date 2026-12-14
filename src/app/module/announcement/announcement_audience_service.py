from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

from bson import ObjectId

from src.app.module.announcement.announcement_model import (
    AnnouncementAcknowledgement,
    AnnouncementAudience,
    AnnouncementTarget,
    AnnouncementTargetType,
)
from src.app.module.auth.auth_model import Auth
from src.util.post_notification import resolve_profile_user_ids


def active_auth_base_filter() -> dict[str, Any]:
    """Filter for active, non-deleted, non-blocked accounts."""
    return {
        "isDeleted": {"$ne": True},
        "isBlocked": {"$ne": True},
        "isActive": True,
        "status": "ACTIVE",
    }


def build_audience_auth_filter(
    audience: str,
    target_roles: list[str],
    target_auth_ids: list[str],
) -> dict[str, Any]:
    """Construct an indexed Auth query matching the announcement's target audience."""
    base = active_auth_base_filter()
    if audience == AnnouncementAudience.ALL.value:
        return base

    or_clauses: list[dict[str, Any]] = []
    if target_roles:
        or_clauses.append({"role": {"$in": target_roles}})
    if target_auth_ids:
        valid_oids = [ObjectId(aid) for aid in target_auth_ids if ObjectId.is_valid(aid)]
        if valid_oids:
            or_clauses.append({"_id": {"$in": valid_oids}})

    if not or_clauses:
        return {"_id": {"$in": []}}
    if len(or_clauses) == 1:
        return {**base, **or_clauses[0]}
    return {**base, "$or": or_clauses}


async def estimate_audience_count(
    audience: str,
    target_roles: list[str],
    target_auth_ids: list[str],
) -> int:
    """Count active eligible accounts using indexed filters."""
    if audience == AnnouncementAudience.CUSTOM.value and not target_roles and not target_auth_ids:
        return 0
    filt = build_audience_auth_filter(audience, target_roles, target_auth_ids)
    return int(await Auth.get_pymongo_collection().count_documents(filt))


async def load_targets_map(
    announcement_ids: list[ObjectId],
) -> dict[str, dict[str, list[str]]]:
    """Batch-load target roles & authIds for a list of announcements (zero N+1)."""
    if not announcement_ids:
        return {}
    rows = (
        await AnnouncementTarget.get_pymongo_collection()
        .find(
            {"announcement_id": {"$in": announcement_ids}, "isDeleted": {"$ne": True}},
            {"announcement_id": 1, "target_type": 1, "target_value": 1},
        )
        .to_list(length=5000)
    )
    mapping: dict[str, dict[str, list[str]]] = {}
    for row in rows:
        key = str(row["announcement_id"])
        bucket = mapping.setdefault(key, {"roles": [], "authIds": []})
        if row["target_type"] == AnnouncementTargetType.ROLE.value:
            bucket["roles"].append(str(row["target_value"]))
        elif row["target_type"] == AnnouncementTargetType.USER.value:
            bucket["authIds"].append(str(row["target_value"]))
    return mapping


async def replace_announcement_targets(
    announcement_id: ObjectId,
    audience: str,
    target_roles: list[str],
    target_auth_ids: list[str],
) -> None:
    """Synchronize custom audience targets for an announcement."""
    col = AnnouncementTarget.get_pymongo_collection()
    await col.delete_many({"announcement_id": announcement_id})
    if audience != AnnouncementAudience.CUSTOM.value:
        return

    docs: list[dict[str, Any]] = []
    for role in target_roles:
        docs.append(
            {
                "announcement_id": announcement_id,
                "target_type": AnnouncementTargetType.ROLE.value,
                "target_value": role,
                "isDeleted": False,
                "deletedAt": None,
            }
        )
    for aid in target_auth_ids:
        docs.append(
            {
                "announcement_id": announcement_id,
                "target_type": AnnouncementTargetType.USER.value,
                "target_value": aid,
                "isDeleted": False,
                "deletedAt": None,
            }
        )
    if docs:
        await col.insert_many(docs, ordered=False)


def user_matches_announcement(
    item: dict[str, Any],
    auth_id: str,
    role: str,
) -> bool:
    """Determine in O(1) memory whether a user belongs to a cached announcement's audience."""
    if item.get("audience") == AnnouncementAudience.ALL.value:
        return True
    roles: list[str] = item.get("targetRoles") or []
    auth_ids: list[str] = item.get("targetAuthIds") or []
    return role in roles or auth_id in auth_ids


async def iter_pending_reminder_user_batches(
    announcement_id: ObjectId,
    version: int,
    audience: str,
    target_roles: list[str],
    target_auth_ids: list[str],
    batch_size: int = 500,
) -> AsyncIterator[list[str]]:
    """Yield batches of profile user_ids who have NOT acknowledged the given version."""
    ack_rows = (
        await AnnouncementAcknowledgement.get_pymongo_collection()
        .find(
            {
                "announcement_id": announcement_id,
                "version": version,
                "acknowledged_at": {"$ne": None},
            },
            {"auth_id": 1},
        )
        .to_list(length=500_000)
    )
    acked_auth_ids = {row["auth_id"] for row in ack_rows}

    auth_filter = build_audience_auth_filter(audience, target_roles, target_auth_ids)
    cursor = Auth.get_pymongo_collection().find(auth_filter, {"_id": 1})

    pending_auth_batch: list[str] = []
    async for auth_doc in cursor:
        if auth_doc["_id"] in acked_auth_ids:
            continue
        pending_auth_batch.append(str(auth_doc["_id"]))
        if len(pending_auth_batch) >= batch_size:
            profile_map = await resolve_profile_user_ids(pending_auth_batch)
            user_ids = [profile_map[aid] for aid in pending_auth_batch if aid in profile_map]
            pending_auth_batch = []
            if user_ids:
                yield user_ids

    if pending_auth_batch:
        profile_map = await resolve_profile_user_ids(pending_auth_batch)
        user_ids = [profile_map[aid] for aid in pending_auth_batch if aid in profile_map]
        if user_ids:
            yield user_ids
