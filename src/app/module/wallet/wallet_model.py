from datetime import datetime
from typing import Literal

import pymongo
from beanie import PydanticObjectId

from src.util.base_document import TimestampedDocument

TopUpStatus = Literal["PENDING", "APPROVED", "REJECTED", "EXPIRED"]
LedgerType = Literal[
    "TOPUP",
    "SPEND",
    "ADMIN_ADJUSTMENT",
    "REVERSAL",
    "GIVEAWAY_ENTRY",
    "GIVEAWAY_REFUND",
    "REFERRAL_REWARD",
    "REFERRAL_CLAWBACK",
    "DAILY_BONUS",
]


class Wallet(TimestampedDocument):
    """Per-user virtual coin wallet. Balance is strictly integer (negative only on clawback)."""

    userId: PydanticObjectId
    authId: PydanticObjectId
    balance: int = 0
    isFrozen: bool = False

    class Settings:
        name = "wallets"
        indexes = [
            pymongo.IndexModel([("userId", pymongo.ASCENDING)], unique=True),
            pymongo.IndexModel([("authId", pymongo.ASCENDING)], unique=True),
        ]


class TopUpRequest(TimestampedDocument):
    """Manual bKash top-up request with rate snapshot & fraud telemetry."""

    userId: PydanticObjectId
    authId: PydanticObjectId
    userName: str = "Player"
    userEmail: str = ""
    senderNumber: str
    trxId: str
    amountBdt: int
    coinsPerBdt: int
    requestedCoins: int
    approvedCoins: int | None = None
    status: TopUpStatus = "PENDING"
    deviceId: str
    ipAddress: str
    idempotencyKey: str
    adminNote: str | None = None
    reviewedBy: PydanticObjectId | None = None
    reviewedAt: datetime | None = None
    reopenedBy: PydanticObjectId | None = None
    reopenedAt: datetime | None = None
    expiresAt: datetime

    class Settings:
        name = "topup_requests"
        indexes = [
            pymongo.IndexModel([("trxId", pymongo.ASCENDING)], unique=True),
            pymongo.IndexModel(
                [("authId", pymongo.ASCENDING), ("idempotencyKey", pymongo.ASCENDING)],
                unique=True,
            ),
            pymongo.IndexModel(
                [("status", pymongo.ASCENDING), ("createdAt", pymongo.DESCENDING)]
            ),
            pymongo.IndexModel(
                [
                    ("authId", pymongo.ASCENDING),
                    ("status", pymongo.ASCENDING),
                    ("createdAt", pymongo.DESCENDING),
                ]
            ),
            pymongo.IndexModel(
                [("senderNumber", pymongo.ASCENDING), ("createdAt", pymongo.DESCENDING)]
            ),
            pymongo.IndexModel(
                [("deviceId", pymongo.ASCENDING), ("createdAt", pymongo.DESCENDING)]
            ),
            pymongo.IndexModel(
                [("status", pymongo.ASCENDING), ("expiresAt", pymongo.ASCENDING)]
            ),
        ]


class CoinLedger(TimestampedDocument):
    """Append-only immutable audit ledger for every wallet credit/debit."""

    userId: PydanticObjectId
    authId: PydanticObjectId
    type: LedgerType
    amount: int
    balanceAfter: int
    referenceId: str
    idempotencyKey: str
    note: str | None = None
    performedBy: PydanticObjectId | None = None

    class Settings:
        name = "coin_ledgers"
        indexes = [
            pymongo.IndexModel(
                [("authId", pymongo.ASCENDING), ("createdAt", pymongo.DESCENDING)]
            ),
            pymongo.IndexModel(
                [("userId", pymongo.ASCENDING), ("createdAt", pymongo.DESCENDING)]
            ),
            pymongo.IndexModel(
                [("referenceId", pymongo.ASCENDING), ("type", pymongo.ASCENDING)]
            ),
            pymongo.IndexModel(
                [
                    ("authId", pymongo.ASCENDING),
                    ("type", pymongo.ASCENDING),
                    ("idempotencyKey", pymongo.ASCENDING),
                ],
                unique=True,
            ),
        ]


class CoinBan(TimestampedDocument):
    """Time-based or permanent fraud ban on user & optional Android device_id."""

    authId: PydanticObjectId
    userId: PydanticObjectId | None = None
    deviceId: str | None = None
    reason: str
    bannedUntil: datetime | None = None
    bannedBy: PydanticObjectId
    revokedAt: datetime | None = None
    revokedBy: PydanticObjectId | None = None
    revokeNote: str | None = None

    class Settings:
        name = "coin_bans"
        indexes = [
            pymongo.IndexModel(
                [
                    ("authId", pymongo.ASCENDING),
                    ("revokedAt", pymongo.ASCENDING),
                    ("bannedUntil", pymongo.DESCENDING),
                ]
            ),
            pymongo.IndexModel(
                [
                    ("deviceId", pymongo.ASCENDING),
                    ("revokedAt", pymongo.ASCENDING),
                    ("bannedUntil", pymongo.DESCENDING),
                ],
                sparse=True,
            ),
            pymongo.IndexModel([("createdAt", pymongo.DESCENDING)]),
        ]


class WalletConfig(TimestampedDocument):
    """Singleton wallet/top-up configuration (e.g. receiving bKash number)."""

    key: str = "default"
    bkashNumber: str = ""
    updatedBy: PydanticObjectId | None = None

    class Settings:
        name = "wallet_configs"
        indexes = [
            pymongo.IndexModel([("key", pymongo.ASCENDING)], unique=True),
        ]
