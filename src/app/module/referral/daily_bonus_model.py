"""MongoDB Beanie Document Models for Daily Bonus Streak Engine."""

from typing import Literal

import pymongo
from beanie import PydanticObjectId
from pydantic import Field

from src.util.base_document import TimestampedDocument

CapBehavior = Literal["stay_at_max", "cycle"]


class DailyBonusConfig(TimestampedDocument):
    """Singleton configuration for server-timezone daily Sparks streak rewards."""

    key: str = "default"
    isEnabled: bool = True
    timezone: str = "Asia/Dhaka"
    maxStreakDay: int = 7
    capBehavior: CapBehavior = "stay_at_max"
    dayRewards: list[int] = Field(default_factory=lambda: [1, 2, 3, 4, 5, 6, 7])
    globalFreezeDates: list[str] = Field(default_factory=list)
    updatedBy: PydanticObjectId | None = None

    class Settings:
        name = "daily_bonus_configs"
        indexes = [
            pymongo.IndexModel([("key", pymongo.ASCENDING)], unique=True),
        ]


class DailyBonusState(TimestampedDocument):
    """Per-user streak progression state."""

    authId: PydanticObjectId
    currentStreak: int = 0
    longestStreak: int = 0
    lastClaimDateStr: str | None = None
    totalClaimedDays: int = 0
    totalSparksEarned: int = 0
    freezeCredits: int = 0

    class Settings:
        name = "daily_bonus_states"
        indexes = [
            pymongo.IndexModel([("authId", pymongo.ASCENDING)], unique=True),
            pymongo.IndexModel(
                [
                    ("currentStreak", pymongo.ASCENDING),
                    ("lastClaimDateStr", pymongo.ASCENDING),
                ],
                name="streak_at_risk_idx",
            ),
        ]


class DailyBonusClaim(TimestampedDocument):
    """Immutable per-day claim lock preventing double-claims on the same server date."""

    authId: PydanticObjectId
    claimDateStr: str
    streakDay: int
    rewardSparks: int
    ledgerId: str | None = None
    isAdminRestored: bool = False
    deviceId: str | None = None
    ipAddress: str = "unknown"

    class Settings:
        name = "daily_bonus_claims"
        indexes = [
            pymongo.IndexModel(
                [("authId", pymongo.ASCENDING), ("claimDateStr", pymongo.ASCENDING)],
                unique=True,
            ),
            pymongo.IndexModel(
                [("authId", pymongo.ASCENDING), ("createdAt", pymongo.DESCENDING)]
            ),
        ]
