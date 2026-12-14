"""MongoDB Beanie Document Models for Giveaways, Entries, Draw Audits & Winners."""

from datetime import datetime
from typing import Literal

import pymongo
from beanie import PydanticObjectId

from src.util.base_document import TimestampedDocument

GiveawayCurrencyMode = Literal["sparks_and_coin", "coin_only"]
GiveawayPayCurrency = Literal["SPARKS", "COIN"]

GiveawayStatus = Literal[
    "draft",
    "scheduled",
    "active",
    "ended",
    "drawn",
    "prize_delivered",
    "cancelled",
]

WinnerStatus = Literal[
    "pending_claim",
    "claimed",
    "prize_delivered",
    "forfeited",
    "revoked",
]


class Giveaway(TimestampedDocument):
    """Admin-managed Sparks giveaway with strict lifecycle and atomic ticket counters."""

    title: str
    description: str | None = None
    rules: str | None = None
    prizeSummary: str
    efootballId: str | None = None
    gameplanScreenshot: str | None = None
    currencyMode: GiveawayCurrencyMode = "sparks_and_coin"
    entryPriceSparks: int = 10
    entryPriceCoins: int = 1
    maxEntriesPerUser: int | None = None
    maxEntriesPerRequest: int = 100
    winnerCount: int = 1
    requireVerifiedEmail: bool = True
    minAccountAgeHours: int = 0
    allowMultipleWinsPerUser: bool = False
    status: GiveawayStatus = "draft"
    startAt: datetime
    endAt: datetime
    drawnAt: datetime | None = None
    prizeDeliveredAt: datetime | None = None
    cancelledAt: datetime | None = None
    cancelReason: str | None = None
    totalEntries: int = 0
    uniqueParticipants: int = 0
    totalSparksSpent: int = 0
    totalCoinsSpent: int = 0
    nextTicketSeq: int = 1
    entriesFreezeHash: str | None = None
    launchNotifSentAt: datetime | None = None
    createdBy: PydanticObjectId
    updatedBy: PydanticObjectId | None = None
    isDeleted: bool = False
    deletedAt: datetime | None = None

    class Settings:
        name = "giveaways"
        indexes = [
            pymongo.IndexModel(
                [
                    ("isDeleted", pymongo.ASCENDING),
                    ("status", pymongo.ASCENDING),
                    ("startAt", pymongo.ASCENDING),
                    ("endAt", pymongo.ASCENDING),
                ]
            ),
            pymongo.IndexModel([("createdAt", pymongo.DESCENDING)]),
        ]


class GiveawayEntry(TimestampedDocument):
    """Immutable atomic batch of giveaway tickets purchased by a user."""

    giveawayId: PydanticObjectId
    authId: PydanticObjectId
    userId: PydanticObjectId
    entryCount: int
    pricePerEntrySnapshot: int
    paidCurrency: GiveawayPayCurrency | None = None
    paidAmount: int = 0
    totalCostSparks: int = 0
    totalCostCoins: int = 0
    bonusSparksUsed: int = 0
    withdrawableSparksUsed: int = 0
    ticketStart: int
    ticketEnd: int
    userEfootballId: str | None = None
    ledgerId: str | None = None
    idempotencyKey: str
    deviceId: str | None = None
    ipAddress: str = "unknown"
    userAgent: str = ""
    isVoided: bool = False
    voidReason: str | None = None
    voidedAt: datetime | None = None

    class Settings:
        name = "giveaway_entries"
        indexes = [
            pymongo.IndexModel(
                [
                    ("giveawayId", pymongo.ASCENDING),
                    ("authId", pymongo.ASCENDING),
                    ("idempotencyKey", pymongo.ASCENDING),
                ],
                unique=True,
            ),
            pymongo.IndexModel(
                [
                    ("giveawayId", pymongo.ASCENDING),
                    ("isVoided", pymongo.ASCENDING),
                    ("ticketStart", pymongo.ASCENDING),
                    ("ticketEnd", pymongo.ASCENDING),
                ]
            ),
            pymongo.IndexModel(
                [
                    ("giveawayId", pymongo.ASCENDING),
                    ("authId", pymongo.ASCENDING),
                    ("isVoided", pymongo.ASCENDING),
                ]
            ),
            pymongo.IndexModel(
                [("giveawayId", pymongo.ASCENDING), ("ipAddress", pymongo.ASCENDING)]
            ),
            pymongo.IndexModel(
                [("giveawayId", pymongo.ASCENDING), ("deviceId", pymongo.ASCENDING)],
                sparse=True,
            ),
            pymongo.IndexModel(
                [("authId", pymongo.ASCENDING), ("createdAt", pymongo.DESCENDING)]
            ),
        ]


class GiveawayDrawAudit(TimestampedDocument):
    """Cryptographic audit record for each CSPRNG giveaway winner draw attempt."""

    giveawayId: PydanticObjectId
    attemptNumber: int
    drawnBy: PydanticObjectId
    drawnAt: datetime
    totalEligibleEntries: int
    totalEligibleUsers: int
    entriesFreezeHash: str
    seedHex: str
    status: Literal["completed", "failed"] = "completed"
    notes: str | None = None

    class Settings:
        name = "giveaway_draw_audits"
        indexes = [
            pymongo.IndexModel(
                [
                    ("giveawayId", pymongo.ASCENDING),
                    ("attemptNumber", pymongo.ASCENDING),
                ],
                unique=True,
            ),
            pymongo.IndexModel(
                [("giveawayId", pymongo.ASCENDING), ("status", pymongo.ASCENDING)]
            ),
        ]


class GiveawayWinner(TimestampedDocument):
    """Selected winner record tracking claim, prize delivery, chat & notifications."""

    giveawayId: PydanticObjectId
    drawAuditId: PydanticObjectId
    rank: int
    winningTicket: int
    winningEntryId: PydanticObjectId
    winnerAuthId: PydanticObjectId
    winnerUserId: PydanticObjectId
    status: WinnerStatus = "pending_claim"
    claimDeadlineAt: datetime
    claimedAt: datetime | None = None
    submittedEfootballId: str | None = None
    deliveredAt: datetime | None = None
    deliveredBy: PydanticObjectId | None = None
    revokedAt: datetime | None = None
    revokeReason: str | None = None
    notifSentAt: datetime | None = None
    claimReminderSentAt: datetime | None = None
    emailStatus: Literal["pending", "sent", "failed"] = "pending"
    emailError: str | None = None
    chatId: PydanticObjectId | None = None
    chatMessageSentAt: datetime | None = None
    badgeAwardedAt: datetime | None = None

    class Settings:
        name = "giveaway_winners"
        indexes = [
            pymongo.IndexModel(
                [
                    ("giveawayId", pymongo.ASCENDING),
                    ("winnerAuthId", pymongo.ASCENDING),
                ],
                unique=True,
            ),
            pymongo.IndexModel(
                [("giveawayId", pymongo.ASCENDING), ("rank", pymongo.ASCENDING)]
            ),
            pymongo.IndexModel(
                [("winnerAuthId", pymongo.ASCENDING), ("status", pymongo.ASCENDING)]
            ),
            pymongo.IndexModel(
                [
                    ("status", pymongo.ASCENDING),
                    ("claimReminderSentAt", pymongo.ASCENDING),
                    ("claimDeadlineAt", pymongo.ASCENDING),
                ],
                name="winner_claim_reminder_idx",
            ),
        ]
