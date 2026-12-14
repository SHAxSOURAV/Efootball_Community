from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator

VERSION_NAME_RE = re.compile(r"^[0-9A-Za-z._+-]{1,32}$")
SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")
MAX_APK_BYTES = 500 * 1024 * 1024

ALLOWED_APK_CONTENT_TYPES = {
    "application/vnd.android.package-archive",
    "application/octet-stream",
}


class CreateUploadUrlBody(BaseModel):
    platform: Literal["android", "ios"] = "android"
    versionCode: int = Field(ge=1, le=2_000_000_000)
    versionName: str = Field(min_length=1, max_length=32)
    fileName: str = Field(default="app-release.apk", min_length=1, max_length=160)
    fileSize: int = Field(ge=1, le=MAX_APK_BYTES)
    contentType: str = Field(
        default="application/vnd.android.package-archive", max_length=120
    )

    @field_validator("versionName")
    @classmethod
    def _validate_version_name(cls, v: str) -> str:
        cleaned = v.strip()
        if not VERSION_NAME_RE.match(cleaned):
            raise ValueError("Invalid versionName format")
        return cleaned

    @field_validator("contentType")
    @classmethod
    def _validate_content_type(cls, v: str) -> str:
        cleaned = v.strip().lower()
        if cleaned not in ALLOWED_APK_CONTENT_TYPES:
            raise ValueError("Unsupported contentType for APK upload")
        return cleaned


class CreateUploadUrlSchema(BaseModel):
    body: CreateUploadUrlBody


class CreateReleaseBody(BaseModel):
    platform: Literal["android", "ios"] = "android"
    versionCode: int = Field(ge=1, le=2_000_000_000)
    versionName: str = Field(min_length=1, max_length=32)
    objectKey: str = Field(min_length=5, max_length=300)
    sha256: str = Field(min_length=64, max_length=64)
    fileSize: int = Field(ge=1, le=MAX_APK_BYTES)
    changelog: str = Field(min_length=1, max_length=4000)
    forceUpdate: bool = False
    isActive: bool = True

    @field_validator("versionName")
    @classmethod
    def _validate_version_name(cls, v: str) -> str:
        cleaned = v.strip()
        if not VERSION_NAME_RE.match(cleaned):
            raise ValueError("Invalid versionName format")
        return cleaned

    @field_validator("objectKey")
    @classmethod
    def _validate_object_key(cls, v: str) -> str:
        cleaned = v.strip().lstrip("/")
        if ".." in cleaned or not cleaned.startswith("releases/"):
            raise ValueError("Invalid objectKey prefix")
        return cleaned

    @field_validator("sha256")
    @classmethod
    def _validate_sha256(cls, v: str) -> str:
        cleaned = v.strip().lower()
        if not SHA256_RE.match(cleaned):
            raise ValueError("Invalid sha256 digest")
        return cleaned

    @field_validator("changelog")
    @classmethod
    def _validate_changelog(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Changelog cannot be empty")
        return cleaned


class CreateReleaseSchema(BaseModel):
    body: CreateReleaseBody


class UpdateReleaseBody(BaseModel):
    versionName: str | None = Field(default=None, min_length=1, max_length=32)
    changelog: str | None = Field(default=None, min_length=1, max_length=4000)
    forceUpdate: bool | None = None
    isActive: bool | None = None

    @field_validator("versionName")
    @classmethod
    def _validate_version_name(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        if not VERSION_NAME_RE.match(cleaned):
            raise ValueError("Invalid versionName format")
        return cleaned

    @field_validator("changelog")
    @classmethod
    def _validate_changelog(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Changelog cannot be empty")
        return cleaned


class UpdateReleaseSchema(BaseModel):
    body: UpdateReleaseBody


class ReleaseValidation:
    create_upload_url = CreateUploadUrlSchema
    create_release = CreateReleaseSchema
    update_release = UpdateReleaseSchema
