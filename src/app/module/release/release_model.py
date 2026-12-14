from __future__ import annotations

from typing import Literal

import pymongo
from beanie import PydanticObjectId
from pydantic import Field

from src.util.base_document import TimestampedDocument


class AppRelease(TimestampedDocument):
    """Stores mobile build releases for in-app update distribution and rollback."""

    platform: Literal["android", "ios"] = "android"
    versionCode: int = Field(ge=1)
    versionName: str
    objectKey: str
    downloadUrl: str
    fileSize: int = Field(default=0, ge=0)
    sha256: str
    changelog: str
    forceUpdate: bool = False
    isActive: bool = True
    createdBy: PydanticObjectId | None = None

    class Settings:
        name = "app_releases"
        indexes = [
            pymongo.IndexModel(
                [("platform", pymongo.ASCENDING), ("versionCode", pymongo.ASCENDING)],
                unique=True,
                name="uq_platform_versionCode",
            ),
            pymongo.IndexModel(
                [
                    ("platform", pymongo.ASCENDING),
                    ("isActive", pymongo.ASCENDING),
                    ("versionCode", pymongo.DESCENDING),
                ],
                name="idx_platform_active_versionCode",
            ),
        ]
