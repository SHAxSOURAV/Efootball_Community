from datetime import datetime

import pymongo
from beanie import PydanticObjectId
from pydantic import BaseModel, Field

from src.util.base_document import TimestampedDocument


class PostAuthorSummary(BaseModel):
    authId: PydanticObjectId
    userId: PydanticObjectId
    name: str
    profile_image: str | None = None
    playStyle: str | None = None
    favoriteFormation: str | None = None
    winnerBadge: str | None = None


class Post(TimestampedDocument):
    authorId: PydanticObjectId
    author: PostAuthorSummary
    headline: str | None = None
    body: str
    tags: list[str] = Field(default_factory=list)
    photos: list[str] = Field(default_factory=list)
    likeCount: int = 0
    commentCount: int = 0
    reportCount: int = 0
    lastReportedAt: datetime | None = None
    isDeleted: bool = False
    deletedAt: datetime | None = None

    class Settings:
        name = "posts"
        indexes = [
            pymongo.IndexModel(
                [("isDeleted", pymongo.ASCENDING), ("_id", pymongo.DESCENDING)]
            ),
            pymongo.IndexModel(
                [
                    ("authorId", pymongo.ASCENDING),
                    ("isDeleted", pymongo.ASCENDING),
                    ("_id", pymongo.DESCENDING),
                ]
            ),
            pymongo.IndexModel(
                [
                    ("tags", pymongo.ASCENDING),
                    ("isDeleted", pymongo.ASCENDING),
                    ("_id", pymongo.DESCENDING),
                ]
            ),
            pymongo.IndexModel(
                [
                    ("reportCount", pymongo.DESCENDING),
                    ("isDeleted", pymongo.ASCENDING),
                    ("_id", pymongo.DESCENDING),
                ]
            ),
            pymongo.IndexModel(
                [
                    ("headline", pymongo.TEXT),
                    ("body", pymongo.TEXT),
                    ("tags", pymongo.TEXT),
                    ("author.name", pymongo.TEXT),
                ]
            ),
        ]
