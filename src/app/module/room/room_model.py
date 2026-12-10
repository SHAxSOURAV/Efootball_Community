from datetime import datetime
from typing import Literal

import pymongo
from beanie import PydanticObjectId

from src.app.module.post.post_model import PostAuthorSummary
from src.util.base_document import TimestampedDocument

RoomType = Literal["1v1", "3v3"]
PlayType = Literal["golden_goal", "standard"]


class MatchRoom(TimestampedDocument):
    """Temporary 10-minute eFootball match room shared by a player."""

    authorId: PydanticObjectId
    author: PostAuthorSummary
    roomId: str
    roomType: RoomType
    playType: PlayType
    copyCount: int = 0
    expiresAt: datetime

    class Settings:
        name = "match_rooms"
        indexes = [
            pymongo.IndexModel(
                [("expiresAt", pymongo.ASCENDING)],
                expireAfterSeconds=0,
            ),
            pymongo.IndexModel(
                [
                    ("isDeleted", pymongo.ASCENDING),
                    ("expiresAt", pymongo.ASCENDING),
                    ("_id", pymongo.DESCENDING),
                ]
            ),
            pymongo.IndexModel(
                [
                    ("authorId", pymongo.ASCENDING),
                    ("isDeleted", pymongo.ASCENDING),
                    ("expiresAt", pymongo.ASCENDING),
                ]
            ),
            pymongo.IndexModel(
                [
                    ("roomId", pymongo.ASCENDING),
                    ("isDeleted", pymongo.ASCENDING),
                    ("expiresAt", pymongo.ASCENDING),
                ]
            ),
        ]


class RoomCopy(TimestampedDocument):
    """Tracks the single active room copy per user so switching rooms moves the count."""

    userAuthId: PydanticObjectId
    roomDocId: PydanticObjectId
    expiresAt: datetime

    class Settings:
        name = "room_copies"
        indexes = [
            pymongo.IndexModel(
                [("userAuthId", pymongo.ASCENDING)],
                unique=True,
            ),
            pymongo.IndexModel(
                [("roomDocId", pymongo.ASCENDING)],
            ),
            pymongo.IndexModel(
                [("expiresAt", pymongo.ASCENDING)],
                expireAfterSeconds=0,
            ),
        ]
