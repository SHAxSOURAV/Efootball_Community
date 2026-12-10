from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
from bson import ObjectId
from fastapi import Request
from httpx import AsyncClient
from pydantic import ValidationError

from src.app.module.announcement import (
    announcement_audience_service,
    announcement_user_service,
)
from src.app.module.announcement.announcement_validation import (
    AcknowledgeRequest,
    CreateAnnouncement,
)
from src.config import config
from src.error.api_error import ApiError
from src.util.enum import EnumUserRole
from src.util.jwt_helpers import jwt_helpers


def test_create_announcement_validation_rules() -> None:
    """Validates date bounds and custom audience non-empty requirements."""
    now = datetime.now(UTC)
    valid = CreateAnnouncement.model_validate(
        {
            "body": {
                "title": "Season 4 Fair Play Policy",
                "content": "All players must follow fair-play guidelines during ranked matches.",
                "type": "policy",
                "priority": "critical",
                "requires_ack": True,
                "audience": "all",
                "publish_at": now.isoformat(),
                "expires_at": (now + timedelta(days=7)).isoformat(),
            }
        }
    )
    assert valid.body.requires_ack is True

    # Custom audience with empty targets must fail
    with pytest.raises(ValidationError):
        CreateAnnouncement.model_validate(
            {
                "body": {
                    "title": "Targeted Notice",
                    "content": "Custom audience requires at least one role or user.",
                    "audience": "custom",
                    "target_roles": [],
                    "target_auth_ids": [],
                }
            }
        )

    # expires_at <= publish_at must fail
    with pytest.raises(ValidationError):
        CreateAnnouncement.model_validate(
            {
                "body": {
                    "title": "Invalid Window",
                    "content": "Expiry must be strictly after publish_at.",
                    "publish_at": now.isoformat(),
                    "expires_at": (now - timedelta(hours=1)).isoformat(),
                }
            }
        )

    with pytest.raises(ValidationError):
        AcknowledgeRequest.model_validate({"body": {"version": 0}})


def test_user_matches_announcement_audience() -> None:
    """Verifies all, role, and specific user matching in O(1)."""
    uid1 = str(ObjectId())
    uid2 = str(ObjectId())

    assert (
        announcement_audience_service.user_matches_announcement(
            {"audience": "all"}, uid1, EnumUserRole.USER
        )
        is True
    )
    custom_role = {
        "audience": "custom",
        "targetRoles": [EnumUserRole.DRIVER],
        "targetAuthIds": [],
    }
    assert (
        announcement_audience_service.user_matches_announcement(
            custom_role, uid1, EnumUserRole.DRIVER
        )
        is True
    )
    assert (
        announcement_audience_service.user_matches_announcement(
            custom_role, uid1, EnumUserRole.USER
        )
        is False
    )
    custom_user = {
        "audience": "custom",
        "targetRoles": [],
        "targetAuthIds": [uid2],
    }
    assert (
        announcement_audience_service.user_matches_announcement(
            custom_user, uid2, EnumUserRole.USER
        )
        is True
    )
    assert (
        announcement_audience_service.user_matches_announcement(
            custom_user, uid1, EnumUserRole.USER
        )
        is False
    )


@pytest.mark.asyncio
async def test_idor_returns_404_when_outside_audience(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Users outside custom audience receive 404 to prevent IDOR leaks."""
    ann_id = str(ObjectId())
    allowed_auth = str(ObjectId())
    intruder_auth = str(ObjectId())

    monkeypatch.setattr(
        announcement_user_service,
        "get_active_catalog",
        AsyncMock(
            return_value=[
                {
                    "_id": ann_id,
                    "title": "Private Staff Notice",
                    "content": "Internal details",
                    "content_hash": "abc",
                    "type": "announcement",
                    "priority": "high",
                    "requires_ack": True,
                    "audience": "custom",
                    "version": 1,
                    "publish_at": datetime.now(UTC).isoformat(),
                    "targetRoles": [],
                    "targetAuthIds": [allowed_auth],
                }
            ]
        ),
    )

    with pytest.raises(ApiError) as exc_info:
        await announcement_user_service.get_announcement_detail(
            {
                "authId": intruder_auth,
                "userId": str(ObjectId()),
                "role": EnumUserRole.USER,
                "email": "intruder@example.com",
            },
            ann_id,
        )
    assert exc_info.value.status_code == 404


@pytest.mark.asyncio
async def test_acknowledge_version_conflict_returns_409(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Submitting ack for stale v1 while v2 is published must return 409 Conflict."""
    ann_id = str(ObjectId())
    auth_id = str(ObjectId())

    monkeypatch.setattr(
        announcement_user_service,
        "get_active_catalog",
        AsyncMock(
            return_value=[
                {
                    "_id": ann_id,
                    "title": "Updated Policy",
                    "content": "Version 2 terms",
                    "content_hash": "hash_v2",
                    "type": "policy",
                    "priority": "critical",
                    "requires_ack": True,
                    "audience": "all",
                    "version": 2,
                    "publish_at": datetime.now(UTC).isoformat(),
                    "targetRoles": [],
                    "targetAuthIds": [],
                }
            ]
        ),
    )

    fake_req = MagicMock(spec=Request)
    fake_req.headers = {}
    fake_req.client = None

    with pytest.raises(ApiError) as exc_info:
        await announcement_user_service.acknowledge(
            {
                "authId": auth_id,
                "userId": str(ObjectId()),
                "role": EnumUserRole.USER,
                "email": "user@example.com",
            },
            ann_id,
            {"version": 1},
            fake_req,
        )
    assert exc_info.value.status_code == 409
    assert exc_info.value.code == "ANNOUNCEMENT_VERSION_CHANGED"


@pytest.mark.asyncio
async def test_blocking_middleware_403_and_exemptions(
    async_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Users with pending critical ack receive 403 ACK_REQUIRED on protected APIs,
    while /announcements/* and ADMIN role remain exempt."""
    from src.connection import connect_redis

    monkeypatch.setattr(
        connect_redis.RedisService,
        "is_revoked",
        AsyncMock(return_value=(False, False)),
    )
    monkeypatch.setattr(
        announcement_user_service,
        "has_pending_critical_ack",
        AsyncMock(return_value=True),
    )
    monkeypatch.setattr(
        announcement_user_service,
        "get_blocking_queue",
        AsyncMock(return_value=[]),
    )

    user_token = jwt_helpers.create_token(
        {
            "authId": str(ObjectId()),
            "userId": str(ObjectId()),
            "role": EnumUserRole.USER,
            "email": "player@example.com",
            "isActive": True,
            "isBlocked": False,
        },
        config.jwt.secret,
        "15m",
    )

    # Non-exempt route must return 403 ACK_REQUIRED
    blocked_res = await async_client.get(
        "/api/v1/user/profile",
        headers={"Authorization": f"Bearer {user_token}"},
    )
    assert blocked_res.status_code == 403
    assert blocked_res.json().get("code") == "ACK_REQUIRED"

    # Exempt /announcements/blocking route must succeed
    exempt_res = await async_client.get(
        "/api/v1/announcements/blocking",
        headers={"Authorization": f"Bearer {user_token}"},
    )
    assert exempt_res.status_code == 200


@pytest.mark.asyncio
async def test_mark_read_first_write_wins_and_duplicate_key_safe(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """mark_read uses atomic $setOnInsert, handles DuplicateKeyError, and only increments read_count once."""
    from pymongo.errors import DuplicateKeyError

    from src.app.module.announcement import announcement_model

    ann_id = str(ObjectId())
    auth_id = str(ObjectId())
    first_read = datetime.now(UTC) - timedelta(minutes=5)

    monkeypatch.setattr(
        announcement_user_service,
        "get_active_catalog",
        AsyncMock(
            return_value=[
                {
                    "_id": ann_id,
                    "title": "Maintenance Window",
                    "content": "Scheduled downtime",
                    "content_hash": "hash123",
                    "type": "announcement",
                    "priority": "medium",
                    "requires_ack": False,
                    "audience": "all",
                    "version": 1,
                    "publish_at": datetime.now(UTC).isoformat(),
                    "targetRoles": [],
                    "targetAuthIds": [],
                }
            ]
        ),
    )

    mock_ack_col = MagicMock()
    mock_ack_col.update_one = AsyncMock(side_effect=DuplicateKeyError("dup key"))
    # Simulate second call where read_at is already populated (modified_count=0)
    mock_ack_col.update_one.side_effect = [
        DuplicateKeyError("dup key"),
        MagicMock(modified_count=0),
    ]
    mock_ack_col.find_one = AsyncMock(
        return_value={"read_at": first_read, "acknowledged_at": None}
    )

    mock_ann_col = MagicMock()
    mock_ann_col.update_one = AsyncMock()

    monkeypatch.setattr(
        announcement_model.AnnouncementAcknowledgement,
        "get_pymongo_collection",
        MagicMock(return_value=mock_ack_col),
    )
    monkeypatch.setattr(
        announcement_model.Announcement,
        "get_pymongo_collection",
        MagicMock(return_value=mock_ann_col),
    )
    monkeypatch.setattr(
        announcement_user_service,
        "invalidate_user_summary_cache",
        AsyncMock(),
    )

    fake_req = MagicMock(spec=Request)
    fake_req.headers = {"user-agent": "pytest-agent"}
    fake_req.client = None

    res = await announcement_user_service.mark_read(
        {
            "authId": auth_id,
            "userId": str(ObjectId()),
            "role": EnumUserRole.USER,
            "email": "user@example.com",
        },
        ann_id,
        fake_req,
    )
    assert res["version"] == 1
    assert res["readAt"] is not None
    mock_ann_col.update_one.assert_not_awaited()


@pytest.mark.asyncio
async def test_acknowledge_idempotent_when_already_acknowledged(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Re-submitting ack returns alreadyAcknowledged=True without incrementing ack_count."""
    from src.app.module.announcement import announcement_model

    ann_id = str(ObjectId())
    auth_id = str(ObjectId())
    acked_at = datetime.now(UTC) - timedelta(minutes=2)

    monkeypatch.setattr(
        announcement_user_service,
        "get_active_catalog",
        AsyncMock(
            return_value=[
                {
                    "_id": ann_id,
                    "title": "Terms Update",
                    "content": "Updated terms",
                    "content_hash": "hash_v1",
                    "type": "policy",
                    "priority": "critical",
                    "requires_ack": True,
                    "audience": "all",
                    "version": 1,
                    "publish_at": datetime.now(UTC).isoformat(),
                    "targetRoles": [],
                    "targetAuthIds": [],
                }
            ]
        ),
    )

    mock_ack_col = MagicMock()
    mock_ack_col.find_one = AsyncMock(
        return_value={"read_at": acked_at, "acknowledged_at": acked_at}
    )
    mock_ack_col.update_one = AsyncMock()
    mock_ann_col = MagicMock()
    mock_ann_col.update_one = AsyncMock()

    monkeypatch.setattr(
        announcement_model.AnnouncementAcknowledgement,
        "get_pymongo_collection",
        MagicMock(return_value=mock_ack_col),
    )
    monkeypatch.setattr(
        announcement_model.Announcement,
        "get_pymongo_collection",
        MagicMock(return_value=mock_ann_col),
    )

    fake_req = MagicMock(spec=Request)
    fake_req.headers = {}
    fake_req.client = None

    res = await announcement_user_service.acknowledge(
        {
            "authId": auth_id,
            "userId": str(ObjectId()),
            "role": EnumUserRole.USER,
            "email": "user@example.com",
        },
        ann_id,
        {"version": 1},
        fake_req,
    )
    assert res["alreadyAcknowledged"] is True
    mock_ack_col.update_one.assert_not_awaited()
    mock_ann_col.update_one.assert_not_awaited()


@pytest.mark.asyncio
async def test_blocking_guard_admin_killswitch_and_fail_open(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verifies ADMIN exemption, kill-switch bypass, and fail-open on unexpected errors."""
    auth_id = str(ObjectId())

    # 1. ADMIN / SUPER_ADMIN are always exempt
    assert (
        await announcement_user_service.has_pending_critical_ack(
            auth_id, EnumUserRole.ADMIN
        )
        is False
    )
    assert (
        await announcement_user_service.has_pending_critical_ack(
            auth_id, EnumUserRole.SUPER_ADMIN
        )
        is False
    )

    # 2. Kill-switch disabled returns False
    monkeypatch.setattr(
        announcement_user_service,
        "is_blocking_enabled",
        AsyncMock(return_value=False),
    )
    assert (
        await announcement_user_service.has_pending_critical_ack(
            auth_id, EnumUserRole.USER
        )
        is False
    )

    # 3. Unexpected exception fails open (returns False, never locks out users)
    monkeypatch.setattr(
        announcement_user_service,
        "is_blocking_enabled",
        AsyncMock(side_effect=RuntimeError("Redis unreachable")),
    )
    assert (
        await announcement_user_service.has_pending_critical_ack(
            auth_id, EnumUserRole.USER
        )
        is False
    )


@pytest.mark.asyncio
async def test_update_published_with_reack_bumps_version_and_preserves_v1_snapshot(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Editing a published announcement with require_reack=True bumps v1 -> v2,
    resets cached v2 counters, and creates a new v2 snapshot without overwriting v1."""
    from src.app.module.announcement import announcement_model, announcement_service

    ann_oid = ObjectId()
    admin_oid = ObjectId()
    existing_ann = MagicMock()
    existing_ann.id = ann_oid
    existing_ann.isDeleted = False
    existing_ann.title = "Old Title"
    existing_ann.content = "Old Content"
    existing_ann.audience = announcement_model.AnnouncementAudience.ALL
    existing_ann.type = announcement_model.AnnouncementType.POLICY
    existing_ann.priority = announcement_model.AnnouncementPriority.CRITICAL
    existing_ann.requires_ack = True
    existing_ann.status = announcement_model.AnnouncementStatus.PUBLISHED
    existing_ann.version = 1
    existing_ann.publish_at = datetime.now(UTC) - timedelta(hours=1)
    existing_ann.expires_at = None

    monkeypatch.setattr(
        announcement_model.Announcement,
        "get",
        AsyncMock(return_value=existing_ann),
    )
    monkeypatch.setattr(
        announcement_service,
        "load_targets_map",
        AsyncMock(return_value={str(ann_oid): {"roles": [], "authIds": []}}),
    )
    monkeypatch.setattr(
        announcement_service,
        "estimate_audience_count",
        AsyncMock(return_value=42),
    )
    monkeypatch.setattr(
        announcement_service,
        "replace_announcement_targets",
        AsyncMock(),
    )
    ensure_snapshot_mock = AsyncMock()
    monkeypatch.setattr(
        announcement_service,
        "_ensure_version_snapshot",
        ensure_snapshot_mock,
    )
    monkeypatch.setattr(
        announcement_service,
        "bump_announcement_cache_epoch",
        AsyncMock(),
    )
    monkeypatch.setattr(
        announcement_service,
        "_emit_live_announcement_update",
        AsyncMock(),
    )
    monkeypatch.setattr(
        announcement_service,
        "_write_audit",
        AsyncMock(),
    )
    monkeypatch.setattr(
        announcement_service,
        "get_admin_announcement_detail",
        AsyncMock(return_value={"_id": str(ann_oid), "version": 2}),
    )

    mock_ann_col = MagicMock()
    mock_ann_col.update_one = AsyncMock()
    monkeypatch.setattr(
        announcement_model.Announcement,
        "get_pymongo_collection",
        MagicMock(return_value=mock_ann_col),
    )

    res = await announcement_service.update_announcement(
        {
            "authId": str(admin_oid),
            "userId": str(admin_oid),
            "role": EnumUserRole.ADMIN,
            "email": "admin@example.com",
        },
        str(ann_oid),
        {"title": "Updated Title", "require_reack": True, "change_note": "Major v2"},
    )

    assert res["version"] == 2
    update_doc = mock_ann_col.update_one.call_args.args[1]["$set"]
    assert update_doc["version"] == 2
    assert update_doc["read_count"] == 0
    assert update_doc["ack_count"] == 0
    ensure_snapshot_mock.assert_awaited_once()
    assert ensure_snapshot_mock.call_args.args[1] == 2
