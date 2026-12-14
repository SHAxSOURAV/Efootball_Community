"""MongoDB Beanie Document Models for Home Promotional Sparks & Anti-Fraud Tracking."""

from datetime import datetime
from typing import Literal

import pymongo
from beanie import PydanticObjectId

from src.util.base_document import TimestampedDocument

PromoEventType = Literal["POST_CREATE", "POST_LIKE", "POST_COMMENT"]
PromoEventStatus = Literal["credited", "clawed_back"]


class PromoSparksConfig(TimestampedDocument):
    """Singleton admin-controlled configuration for Home promotional Sparks."""

    key: str = "default"
    isEnabled: bool = True
    timezone: str = "Asia/Dhaka"
    postCreateRewardSparks: int = 2
    maxPostRewardsPerDay: int = 2
    commentAuthorRewardSparks: int = 1
    commentPostOwnerRewardSparks: int = 1
    maxCommentRewardsPerDay: int = 3
    likePostOwnerRewardSparks: int = 1
    maxLikeRewardsPerDay: int = 5
    dailyCapSparks: int = 10
    maxRewardsPerPostLifetime: int = 10
    minPostChars: int = 25
    minCommentChars: int = 8
    commentCooldownSeconds: int = 30
    maxPairInteractionsDaily: int = 1
    blockSameDeviceOrIp: bool = True
    clawbackWindowHours: int = 24
    updatedBy: PydanticObjectId | None = None

    class Settings:
        name = "promo_sparks_configs"
        indexes = [
            pymongo.IndexModel([("key", pymongo.ASCENDING)], unique=True),
        ]


class PromoRewardEvent(TimestampedDocument):
    """Immutable audit & deduplication record for every promotional Home Sparks credit/clawback."""

    eventType: PromoEventType
    dateStr: str
    dedupKey: str
    actorAuthId: PydanticObjectId
    targetAuthorAuthId: PydanticObjectId
    postId: PydanticObjectId
    commentId: PydanticObjectId | None = None
    actorUserId: PydanticObjectId | None = None
    authorUserId: PydanticObjectId | None = None
    actorRewardSparks: int = 0
    authorRewardSparks: int = 0
    actorLedgerId: str | None = None
    authorLedgerId: str | None = None
    status: PromoEventStatus = "credited"
    clawedBackAt: datetime | None = None
    clawbackReason: str | None = None
    deviceId: str | None = None
    ipAddress: str = "unknown"

    class Settings:
        name = "promo_reward_events"
        indexes = [
            pymongo.IndexModel([("dedupKey", pymongo.ASCENDING)], unique=True),
            pymongo.IndexModel(
                [
                    ("actorAuthId", pymongo.ASCENDING),
                    ("dateStr", pymongo.ASCENDING),
                    ("eventType", pymongo.ASCENDING),
                ]
            ),
            pymongo.IndexModel(
                [
                    ("targetAuthorAuthId", pymongo.ASCENDING),
                    ("dateStr", pymongo.ASCENDING),
                    ("eventType", pymongo.ASCENDING),
                ]
            ),
            pymongo.IndexModel(
                [
                    ("actorAuthId", pymongo.ASCENDING),
                    ("targetAuthorAuthId", pymongo.ASCENDING),
                    ("dateStr", pymongo.ASCENDING),
                ]
            ),
            pymongo.IndexModel(
                [("postId", pymongo.ASCENDING), ("status", pymongo.ASCENDING)]
            ),
            pymongo.IndexModel(
                [("commentId", pymongo.ASCENDING), ("status", pymongo.ASCENDING)],
                sparse=True,
            ),
            pymongo.IndexModel(
                [("dateStr", pymongo.ASCENDING), ("status", pymongo.ASCENDING)]
            ),
        ]
