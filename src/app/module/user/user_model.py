from datetime import datetime

import pymongo
from beanie import PydanticObjectId
from pydantic import BaseModel, Field

from src.util.base_document import TimestampedDocument


class LocationCoordinates(BaseModel):
    type: str = "Point"
    coordinates: list[float] = Field(default_factory=list)


class UserBadge(BaseModel):
    code: str
    emoji: str = "🏆"
    giveawayId: PydanticObjectId | None = None
    awardedAt: datetime
    revokedAt: datetime | None = None


class User(TimestampedDocument):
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
    badges: list[UserBadge] = Field(default_factory=list)
    winnerBadge: str | None = None
    # Absent until a location is set -- a bare { type: "Point" } without
    # coordinates breaks the 2dsphere index
    locationCoordinates: LocationCoordinates | None = None

    class Settings:
        name = "users"
        indexes = [
            pymongo.IndexModel([("authId", pymongo.ASCENDING)]),
            pymongo.IndexModel([("email", pymongo.ASCENDING)]),
            pymongo.IndexModel(
                [("isDeleted", pymongo.ASCENDING), ("deletedAt", pymongo.ASCENDING)]
            ),
            # Geospatial queries on live location updates
            pymongo.IndexModel([("locationCoordinates", pymongo.GEOSPHERE)]),
        ]
