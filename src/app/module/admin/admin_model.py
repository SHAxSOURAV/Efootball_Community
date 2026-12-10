from datetime import datetime

import pymongo
from beanie import PydanticObjectId

from src.util.base_document import TimestampedDocument


class Admin(TimestampedDocument):
    authId: PydanticObjectId
    name: str
    email: str
    profile_image: str | None = None
    game_plan_image: str | None = None
    phoneNumber: str | None = None
    gender: str | None = None
    dateOfBirth: str | None = None
    playStyle: str | None = None
    favoritePlayer: str | None = None
    favoriteFormation: str | None = None
    followerCount: int = 0
    followingCount: int = 0
    profileCompleted: bool = False
    address: str | None = None
    isOnline: bool | None = False
    lastSeenAt: datetime | None = None
    isDeleted: bool | None = False
    deletedAt: datetime | None = None

    class Settings:
        name = "admins"
        indexes = [
            pymongo.IndexModel([("authId", pymongo.ASCENDING)]),
            pymongo.IndexModel([("email", pymongo.ASCENDING)]),
            pymongo.IndexModel(
                [("isDeleted", pymongo.ASCENDING), ("deletedAt", pymongo.ASCENDING)]
            ),
        ]
