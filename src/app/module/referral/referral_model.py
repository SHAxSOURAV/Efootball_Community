"""MongoDB Beanie Document Models for Referral Program & Disposable Email Guard."""

from datetime import datetime
from typing import Literal

import pymongo
from beanie import PydanticObjectId
from pydantic import Field

from src.util.base_document import TimestampedDocument

ReferralStatus = Literal["pending", "confirmed", "rejected", "clawed_back"]
ReferralActionRequirement = Literal[
    "none", "daily_claim", "giveaway_entry", "post_create"
]


class ReferralConfig(TimestampedDocument):
    """Singleton campaign configuration for referral rewards and anti-fraud caps."""

    key: str = "default"
    isEnabled: bool = True
    campaignName: str = "Invite & Earn Sparks"
    startAt: datetime | None = None
    endAt: datetime | None = None
    referrerRewardSparks: int = 5
    inviteeRewardSparks: int = 2
    requireFirstAction: ReferralActionRequirement = "daily_claim"
    maxRewardedPerUserDaily: int = 10
    maxRewardedPerUserTotal: int = 100
    maxSignupsPerDevice: int = 2
    maxSignupsPerIpHourly: int = 5
    clawbackOnBan: bool = True
    updatedBy: PydanticObjectId | None = None

    class Settings:
        name = "referral_configs"
        indexes = [
            pymongo.IndexModel([("key", pymongo.ASCENDING)], unique=True),
        ]


class DisposableEmailDomain(TimestampedDocument):
    """Admin-managed blocklist of disposable/temporary email domains."""

    domain: str
    source: Literal["seed", "admin"] = "admin"
    isBlocked: bool = True
    addedBy: PydanticObjectId | None = None

    class Settings:
        name = "disposable_email_domains"
        indexes = [
            pymongo.IndexModel([("domain", pymongo.ASCENDING)], unique=True),
            pymongo.IndexModel([("isBlocked", pymongo.ASCENDING)]),
        ]


class Referral(TimestampedDocument):
    """Tracks referrer-invitee relationship, reward snapshots, and anti-fraud flags."""

    referrerAuthId: PydanticObjectId
    inviteeAuthId: PydanticObjectId
    referralCodeUsed: str
    status: ReferralStatus = "pending"
    referrerRewardSnapshot: int = 5
    inviteeRewardSnapshot: int = 2
    signupAt: datetime
    verifiedAt: datetime | None = None
    firstActionAt: datetime | None = None
    confirmedAt: datetime | None = None
    clawedBackAt: datetime | None = None
    clawbackReason: str | None = None
    canonicalEmail: str
    deviceId: str | None = None
    ipAddress: str = "unknown"
    userAgent: str = ""
    fraudFlags: list[str] = Field(default_factory=list)

    class Settings:
        name = "referrals"
        indexes = [
            pymongo.IndexModel([("inviteeAuthId", pymongo.ASCENDING)], unique=True),
            pymongo.IndexModel(
                [
                    ("referrerAuthId", pymongo.ASCENDING),
                    ("status", pymongo.ASCENDING),
                    ("confirmedAt", pymongo.DESCENDING),
                ]
            ),
            pymongo.IndexModel(
                [("status", pymongo.ASCENDING), ("createdAt", pymongo.DESCENDING)]
            ),
            pymongo.IndexModel([("deviceId", pymongo.ASCENDING)], sparse=True),
            pymongo.IndexModel(
                [("ipAddress", pymongo.ASCENDING), ("createdAt", pymongo.DESCENDING)]
            ),
            pymongo.IndexModel([("canonicalEmail", pymongo.ASCENDING)]),
        ]
