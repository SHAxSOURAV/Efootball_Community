from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from bson import ObjectId
from pydantic import BaseModel, Field, field_validator, model_validator

from src.app.module.announcement.announcement_model import (
    AnnouncementAudience,
    AnnouncementPriority,
    AnnouncementType,
)
from src.util.enum import EnumUserRole

ALLOWED_ROLES = {
    EnumUserRole.USER,
    EnumUserRole.DRIVER,
    EnumUserRole.ADMIN,
    EnumUserRole.SUPER_ADMIN,
}


def _clean_roles(values: list[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for raw in values:
        val = str(raw).strip().upper()
        if val not in ALLOWED_ROLES:
            raise ValueError(f"Unsupported target role '{raw}'")
        if val not in seen:
            seen.add(val)
            out.append(val)
    return out


def _clean_object_ids(values: list[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for raw in values:
        val = str(raw).strip()
        if not val:
            continue
        if not ObjectId.is_valid(val):
            raise ValueError(f"Invalid target user ID '{raw}'")
        if val not in seen:
            seen.add(val)
            out.append(val)
    return out


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


class CreateAnnouncementBody(BaseModel):
    title: str = Field(min_length=3, max_length=255)
    content: str = Field(min_length=5, max_length=20000)
    type: AnnouncementType = AnnouncementType.ANNOUNCEMENT
    priority: AnnouncementPriority = AnnouncementPriority.MEDIUM
    requires_ack: bool = False
    audience: AnnouncementAudience = AnnouncementAudience.ALL
    target_roles: list[str] = Field(default_factory=list)
    target_auth_ids: list[str] = Field(default_factory=list)
    publish_at: datetime | None = None
    expires_at: datetime | None = None
    publish_now: bool = False

    @field_validator("title", "content")
    @classmethod
    def _strip_text(cls, value: str) -> str:
        cleaned = value.replace("\x00", "").strip()
        if not cleaned:
            raise ValueError("Field cannot be blank")
        return cleaned

    @field_validator("target_roles")
    @classmethod
    def _validate_roles(cls, value: list[str]) -> list[str]:
        return _clean_roles(value)

    @field_validator("target_auth_ids")
    @classmethod
    def _validate_auth_ids(cls, value: list[str]) -> list[str]:
        return _clean_object_ids(value)

    @model_validator(mode="after")
    def _validate_rules(self) -> CreateAnnouncementBody:
        self.publish_at = _ensure_utc(self.publish_at)
        self.expires_at = _ensure_utc(self.expires_at)
        if self.publish_at and self.expires_at and self.expires_at <= self.publish_at:
            raise ValueError("expires_at must be later than publish_at")
        if (
            self.audience == AnnouncementAudience.CUSTOM
            and not self.target_roles
            and not self.target_auth_ids
        ):
            raise ValueError(
                "Custom audience requires at least one target role or specific user"
            )
        return self


class CreateAnnouncement(BaseModel):
    body: CreateAnnouncementBody


class UpdateAnnouncementBody(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=255)
    content: str | None = Field(default=None, min_length=5, max_length=20000)
    type: AnnouncementType | None = None
    priority: AnnouncementPriority | None = None
    requires_ack: bool | None = None
    audience: AnnouncementAudience | None = None
    target_roles: list[str] | None = None
    target_auth_ids: list[str] | None = None
    publish_at: datetime | None = None
    expires_at: datetime | None = None
    clear_expires_at: bool = False
    require_reack: bool = False
    change_note: str | None = Field(default=None, max_length=300)

    @field_validator("title", "content")
    @classmethod
    def _strip_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.replace("\x00", "").strip()
        if not cleaned:
            raise ValueError("Field cannot be blank")
        return cleaned

    @field_validator("target_roles")
    @classmethod
    def _validate_roles(cls, value: list[str] | None) -> list[str] | None:
        return _clean_roles(value) if value is not None else None

    @field_validator("target_auth_ids")
    @classmethod
    def _validate_auth_ids(cls, value: list[str] | None) -> list[str] | None:
        return _clean_object_ids(value) if value is not None else None

    @model_validator(mode="after")
    def _validate_dates(self) -> UpdateAnnouncementBody:
        self.publish_at = _ensure_utc(self.publish_at)
        self.expires_at = _ensure_utc(self.expires_at)
        if self.publish_at and self.expires_at and self.expires_at <= self.publish_at:
            raise ValueError("expires_at must be later than publish_at")
        return self


class UpdateAnnouncement(BaseModel):
    body: UpdateAnnouncementBody


class EstimateAudienceBody(BaseModel):
    audience: AnnouncementAudience = AnnouncementAudience.ALL
    target_roles: list[str] = Field(default_factory=list)
    target_auth_ids: list[str] = Field(default_factory=list)

    @field_validator("target_roles")
    @classmethod
    def _validate_roles(cls, value: list[str]) -> list[str]:
        return _clean_roles(value)

    @field_validator("target_auth_ids")
    @classmethod
    def _validate_auth_ids(cls, value: list[str]) -> list[str]:
        return _clean_object_ids(value)


class EstimateAudience(BaseModel):
    body: EstimateAudienceBody


class AcknowledgeBody(BaseModel):
    version: int = Field(ge=1)


class AcknowledgeRequest(BaseModel):
    body: AcknowledgeBody


class ToggleKillSwitchBody(BaseModel):
    enabled: bool
    reason: str | None = Field(default=None, max_length=300)


class ToggleKillSwitch(BaseModel):
    body: ToggleKillSwitchBody


class ReminderBody(BaseModel):
    note: str | None = Field(default=None, max_length=300)
    channel: Literal["default"] = "default"


class ReminderRequest(BaseModel):
    body: ReminderBody


class AnnouncementValidation:
    create_announcement = CreateAnnouncement
    update_announcement = UpdateAnnouncement
    estimate_audience = EstimateAudience
    acknowledge = AcknowledgeRequest
    toggle_kill_switch = ToggleKillSwitch
    reminder = ReminderRequest
