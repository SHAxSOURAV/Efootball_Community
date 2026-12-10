from __future__ import annotations

from datetime import datetime
from enum import StrEnum

import pymongo
from beanie import PydanticObjectId
from pymongo import ASCENDING, DESCENDING, IndexModel

from src.util.base_document import TimestampedDocument


class AnnouncementType(StrEnum):
    ANNOUNCEMENT = "announcement"
    NOTIFICATION = "notification"
    POLICY = "policy"


class AnnouncementPriority(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class AnnouncementAudience(StrEnum):
    ALL = "all"
    CUSTOM = "custom"


class AnnouncementStatus(StrEnum):
    DRAFT = "draft"
    PUBLISHED = "published"
    ARCHIVED = "archived"


class AnnouncementTargetType(StrEnum):
    ROLE = "role"
    USER = "user"


class Announcement(TimestampedDocument):
    """Broadcast announcement, policy, or acknowledgement notice.

    Active visibility is evaluated at query time via status == 'published'
    and publish_at <= now < expires_at, eliminating scheduled-status cron drift.
    """

    title: str
    content: str
    content_hash: str
    type: AnnouncementType = AnnouncementType.ANNOUNCEMENT
    priority: AnnouncementPriority = AnnouncementPriority.MEDIUM
    requires_ack: bool = False
    audience: AnnouncementAudience = AnnouncementAudience.ALL
    status: AnnouncementStatus = AnnouncementStatus.DRAFT
    version: int = 1
    publish_at: datetime
    expires_at: datetime | None = None
    created_by: PydanticObjectId
    updated_by: PydanticObjectId | None = None
    published_at: datetime | None = None
    archived_at: datetime | None = None
    estimated_audience: int = 0
    read_count: int = 0
    ack_count: int = 0
    last_reminder_at: datetime | None = None

    class Settings:
        name = "announcements"
        indexes = [
            IndexModel(
                [
                    ("isDeleted", ASCENDING),
                    ("status", ASCENDING),
                    ("publish_at", ASCENDING),
                    ("expires_at", ASCENDING),
                ],
                name="announcement_active_window_idx",
            ),
            IndexModel(
                [
                    ("isDeleted", ASCENDING),
                    ("status", ASCENDING),
                    ("priority", ASCENDING),
                    ("publish_at", ASCENDING),
                ],
                name="announcement_priority_idx",
            ),
            IndexModel([("createdAt", DESCENDING)], name="announcement_created_idx"),
        ]


class AnnouncementVersion(TimestampedDocument):
    """Immutable historical snapshot of each published announcement version."""

    announcement_id: PydanticObjectId
    version: int
    title: str
    content: str
    content_hash: str
    requires_reack: bool = False
    change_note: str | None = None
    created_by: PydanticObjectId

    class Settings:
        name = "announcement_versions"
        indexes = [
            IndexModel(
                [("announcement_id", ASCENDING), ("version", ASCENDING)],
                unique=True,
                name="announcement_version_unique_idx",
            ),
        ]


class AnnouncementTarget(TimestampedDocument):
    """Custom audience target entries (role or specific user auth_id)."""

    announcement_id: PydanticObjectId
    target_type: AnnouncementTargetType
    target_value: str

    class Settings:
        name = "announcement_targets"
        indexes = [
            IndexModel(
                [
                    ("announcement_id", ASCENDING),
                    ("target_type", ASCENDING),
                    ("target_value", ASCENDING),
                ],
                unique=True,
                name="announcement_target_unique_idx",
            ),
            IndexModel(
                [
                    ("target_type", ASCENDING),
                    ("target_value", ASCENDING),
                    ("announcement_id", ASCENDING),
                ],
                name="announcement_target_lookup_idx",
            ),
        ]


class AnnouncementAcknowledgement(TimestampedDocument):
    """Lazy-inserted per-user read & acknowledgement audit proof per version."""

    announcement_id: PydanticObjectId
    auth_id: PydanticObjectId
    user_id: PydanticObjectId | None = None
    version: int
    content_hash: str
    read_at: datetime | None = None
    acknowledged_at: datetime | None = None
    ip_address: str | None = None
    user_agent: str | None = None

    class Settings:
        name = "announcement_acknowledgements"
        indexes = [
            IndexModel(
                [
                    ("announcement_id", pymongo.ASCENDING),
                    ("auth_id", pymongo.ASCENDING),
                    ("version", pymongo.ASCENDING),
                ],
                unique=True,
                name="ack_unique_user_version_idx",
            ),
            IndexModel(
                [
                    ("auth_id", pymongo.ASCENDING),
                    ("announcement_id", pymongo.ASCENDING),
                    ("version", pymongo.ASCENDING),
                ],
                name="ack_user_lookup_idx",
            ),
            IndexModel(
                [
                    ("announcement_id", pymongo.ASCENDING),
                    ("version", pymongo.ASCENDING),
                    ("acknowledged_at", pymongo.ASCENDING),
                ],
                name="ack_analytics_ack_idx",
            ),
            IndexModel(
                [
                    ("announcement_id", pymongo.ASCENDING),
                    ("version", pymongo.ASCENDING),
                    ("read_at", pymongo.ASCENDING),
                ],
                name="ack_analytics_read_idx",
            ),
        ]
