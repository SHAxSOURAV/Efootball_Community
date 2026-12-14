from datetime import datetime
from typing import Literal

import pymongo
from beanie import PydanticObjectId

from src.util.base_document import TimestampedDocument

TopUpStatus = Literal["PENDING", "APPROVED", "REJECTED", "EXPIRED"]
WithdrawStatus = Literal["PENDING", "APPROVED", "REJECTED", "CANCELLED"]
WithdrawMethod = Literal["bkash"]
CurrencyType = Literal["COIN", "SPARKS"]
LedgerCurrencyType = Literal["COIN", "SPARKS", "LEGACY"]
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
    "PROMO_POST_REWARD",
    "PROMO_LIKE_REWARD",
    "PROMO_COMMENT_REWARD",
    "PROMO_REWARD_CLAWBACK",
    "WITHDRAW_REQUEST",
    "WITHDRAW_REFUND",
    "CURRENCY_MIGRATION",
    "SEASON_RESET",
    "MARKETPLACE_ESCROW_HOLD",
    "MARKETPLACE_RELEASE",
    "MARKETPLACE_REFUND",
    "MARKETPLACE_COMPENSATION",
]


class Wallet(TimestampedDocument):
    """Per-user dual-currency wallet with strictly separated COIN and Sparks balances."""

    userId: PydanticObjectId
    authId: PydanticObjectId
    coinBalance: int = 0
    sparksBalance: int = 0
    isFrozen: bool = False
    freezeReason: str | None = None
    # Deprecated legacy fields kept optional for smooth migration reads only
    balance: int | None = None
    withdrawableBalance: int | None = None
    bonusBalance: int | None = None

    class Settings:
        name = "wallets"
        indexes = [
            pymongo.IndexModel([("userId", pymongo.ASCENDING)], unique=True),
            pymongo.IndexModel([("authId", pymongo.ASCENDING)], unique=True),
        ]


class TopUpRequest(TimestampedDocument):
    """Manual bKash top-up request crediting COIN (1 BDT = 1 COIN) with fraud telemetry."""

    userId: PydanticObjectId
    authId: PydanticObjectId
    userName: str = "Player"
    userEmail: str = ""
    senderNumber: str
    trxId: str
    currency: Literal["COIN"] = "COIN"
    amountBdt: int
    bdtPerCoin: int = 1
    coinsPerBdt: int | None = None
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
    """Append-only immutable audit ledger for every COIN or Sparks credit/debit."""

    userId: PydanticObjectId
    authId: PydanticObjectId
    currency: LedgerCurrencyType = "COIN"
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
                [
                    ("authId", pymongo.ASCENDING),
                    ("currency", pymongo.ASCENDING),
                    ("createdAt", pymongo.DESCENDING),
                ]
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


class WithdrawRequest(TimestampedDocument):
    """Manual bKash withdrawal request holding COIN immediately (1 COIN = 1 BDT)."""

    userId: PydanticObjectId
    authId: PydanticObjectId
    userName: str = "Player"
    userEmail: str = ""
    method: WithdrawMethod = "bkash"
    currency: Literal["COIN"] = "COIN"
    receiverNumber: str
    requestedCoins: int
    bdtPerCoin: int = 1
    coinsPerBdt: int | None = None
    grossBdt: int
    feePercent: int
    feeBdt: int
    netPayoutBdt: int
    status: WithdrawStatus = "PENDING"
    payoutTrxId: str | None = None
    deviceId: str
    ipAddress: str
    idempotencyKey: str
    adminNote: str | None = None
    reviewedBy: PydanticObjectId | None = None
    reviewedAt: datetime | None = None
    cancelledAt: datetime | None = None
    holdLedgerId: str | None = None
    refundLedgerId: str | None = None

    class Settings:
        name = "withdraw_requests"
        indexes = [
            pymongo.IndexModel(
                [("authId", pymongo.ASCENDING), ("idempotencyKey", pymongo.ASCENDING)],
                unique=True,
            ),
            pymongo.IndexModel(
                [("payoutTrxId", pymongo.ASCENDING)],
                unique=True,
                partialFilterExpression={"payoutTrxId": {"$type": "string"}},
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
                [("receiverNumber", pymongo.ASCENDING), ("createdAt", pymongo.DESCENDING)]
            ),
            pymongo.IndexModel(
                [("deviceId", pymongo.ASCENDING), ("createdAt", pymongo.DESCENDING)]
            ),
        ]


class WalletConfig(TimestampedDocument):
    """Singleton wallet/top-up/withdraw configuration."""

    key: str = "default"
    bkashNumber: str = ""
    withdrawMode: Literal["auto", "enabled", "paused"] = "auto"
    withdrawEnabled: bool | None = None
    withdrawLaunchAt: datetime | None = None
    updatedBy: PydanticObjectId | None = None

    class Settings:
        name = "wallet_configs"
        indexes = [
            pymongo.IndexModel([("key", pymongo.ASCENDING)], unique=True),
        ]
