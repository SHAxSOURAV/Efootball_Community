from datetime import datetime
from typing import Any, Literal

import pymongo
from beanie import PydanticObjectId
from pydantic import Field

from src.util.base_document import TimestampedDocument

ListingPriceType = Literal["FIXED", "NEGOTIABLE"]
ListingStatus = Literal[
    "ACTIVE",
    "IN_ESCROW",
    "SOLD",
    "ARCHIVED",
    "SUSPENDED_BY_BAN",
]
ThreadStatus = Literal["OPEN", "COMPLETED", "CLOSED"]
MessageSenderRole = Literal["BUYER", "SELLER", "ADMIN", "SYSTEM"]
MarketplaceMessageType = Literal[
    "TEXT",
    "OFFER",
    "SYSTEM",
    "DELIVERY",
    "DISPUTE",
    "ADMIN_ACTION",
]
OfferStatus = Literal["PENDING", "ACCEPTED", "CANCELLED", "SUPERSEDED"]
OrderStatus = Literal[
    "ESCROW_HELD",
    "DELIVERED_PENDING_CONFIRMATION",
    "DISPUTED",
    "COMPLETED",
    "AUTO_RELEASED",
    "REFUNDED",
    "SPLIT_RESOLVED",
]
ReviewRoleContext = Literal["BUYER_TO_SELLER", "SELLER_TO_BUYER"]


class MarketplaceListing(TimestampedDocument):
    """eFootball account listing in the Buy & Sell marketplace."""

    sellerAuthId: PydanticObjectId
    sellerUserId: PydanticObjectId
    sellerName: str
    sellerImage: str | None = None
    sellerRatingAvg: float = 0.0
    sellerRatingCount: int = 0
    sellerCompletedTrades: int = 0
    trustScore: float = 4.5

    title: str
    tags: list[str] = Field(default_factory=list)
    gamePlanImage: str
    extraImages: list[str] = Field(default_factory=list)
    description: str
    priceType: ListingPriceType = "FIXED"
    priceCoins: int
    teamStrength: int | None = None
    division: str | None = None
    loginTypes: list[str] = Field(default_factory=list)
    loginType: str | None = None

    status: ListingStatus = "ACTIVE"
    activeOrderId: PydanticObjectId | None = None
    chatCount: int = 0
    isDeleted: bool = False
    deletedAt: datetime | None = None

    class Settings:
        name = "marketplace_listings"
        indexes = [
            pymongo.IndexModel(
                [("status", pymongo.ASCENDING), ("createdAt", pymongo.DESCENDING)]
            ),
            pymongo.IndexModel(
                [
                    ("status", pymongo.ASCENDING),
                    ("trustScore", pymongo.DESCENDING),
                    ("createdAt", pymongo.DESCENDING),
                ]
            ),
            pymongo.IndexModel(
                [
                    ("status", pymongo.ASCENDING),
                    ("priceCoins", pymongo.ASCENDING),
                    ("createdAt", pymongo.DESCENDING),
                ]
            ),
            pymongo.IndexModel(
                [
                    ("sellerAuthId", pymongo.ASCENDING),
                    ("status", pymongo.ASCENDING),
                    ("createdAt", pymongo.DESCENDING),
                ]
            ),
            pymongo.IndexModel(
                [("tags", pymongo.ASCENDING), ("status", pymongo.ASCENDING)]
            ),
            pymongo.IndexModel(
                [
                    ("isDeleted", pymongo.ASCENDING),
                    ("status", pymongo.ASCENDING),
                    ("_id", pymongo.DESCENDING),
                ]
            ),
        ]


class MarketplaceThread(TimestampedDocument):
    """Isolated trade conversation per (listing, buyer) with optional @admin escalation."""

    listingId: PydanticObjectId
    listingTitle: str
    listingImage: str
    listingPriceType: ListingPriceType
    listingPriceCoins: int

    sellerAuthId: PydanticObjectId
    sellerUserId: PydanticObjectId
    buyerAuthId: PydanticObjectId
    buyerUserId: PydanticObjectId
    participants: list[PydanticObjectId] = Field(default_factory=list)

    adminEscalated: bool = False
    escalatedAt: datetime | None = None
    escalatedByAuthId: PydanticObjectId | None = None
    escalationReason: str | None = None

    activeOfferId: PydanticObjectId | None = None
    activeOrderId: PydanticObjectId | None = None
    lastMessageText: str = ""
    lastMessageAt: datetime | None = None
    lastMessageSenderAuthId: PydanticObjectId | None = None
    unreadBySeller: int = 0
    unreadByBuyer: int = 0
    unreadByAdmin: int = 0
    status: ThreadStatus = "OPEN"

    class Settings:
        name = "marketplace_threads"
        indexes = [
            pymongo.IndexModel(
                [("listingId", pymongo.ASCENDING), ("buyerAuthId", pymongo.ASCENDING)],
                unique=True,
            ),
            pymongo.IndexModel(
                [("buyerAuthId", pymongo.ASCENDING), ("lastMessageAt", pymongo.DESCENDING)]
            ),
            pymongo.IndexModel(
                [("sellerAuthId", pymongo.ASCENDING), ("lastMessageAt", pymongo.DESCENDING)]
            ),
            pymongo.IndexModel(
                [("adminEscalated", pymongo.ASCENDING), ("lastMessageAt", pymongo.DESCENDING)]
            ),
            pymongo.IndexModel(
                [("status", pymongo.ASCENDING), ("lastMessageAt", pymongo.DESCENDING)]
            ),
            pymongo.IndexModel(
                [("listingId", pymongo.ASCENDING), ("lastMessageAt", pymongo.DESCENDING)]
            ),
        ]


class MarketplaceMessage(TimestampedDocument):
    """Immutable, non-deletable trade chat message log."""

    threadId: PydanticObjectId
    listingId: PydanticObjectId
    senderAuthId: PydanticObjectId
    senderUserId: PydanticObjectId | None = None
    senderRole: MessageSenderRole
    senderName: str
    messageType: MarketplaceMessageType = "TEXT"
    body: str = ""
    photos: list[str] = Field(default_factory=list)
    mentionsAdmin: bool = False
    offerId: PydanticObjectId | None = None
    offerSnapshot: dict[str, Any] | None = None
    clientTempId: str | None = None

    class Settings:
        name = "marketplace_messages"
        indexes = [
            pymongo.IndexModel(
                [("threadId", pymongo.ASCENDING), ("_id", pymongo.DESCENDING)]
            ),
            pymongo.IndexModel(
                [("threadId", pymongo.ASCENDING), ("createdAt", pymongo.DESCENDING)]
            ),
            pymongo.IndexModel(
                [
                    ("threadId", pymongo.ASCENDING),
                    ("senderAuthId", pymongo.ASCENDING),
                    ("clientTempId", pymongo.ASCENDING),
                ],
                sparse=True,
            ),
        ]


class MarketplaceOffer(TimestampedDocument):
    """Seller price offer in a trade chat (multiples of 10 COIN, editable until accepted)."""

    threadId: PydanticObjectId
    listingId: PydanticObjectId
    sellerAuthId: PydanticObjectId
    buyerAuthId: PydanticObjectId
    amountCoins: int
    note: str | None = None
    version: int = 1
    status: OfferStatus = "PENDING"
    acceptedAt: datetime | None = None
    cancelledAt: datetime | None = None

    class Settings:
        name = "marketplace_offers"
        indexes = [
            pymongo.IndexModel(
                [
                    ("threadId", pymongo.ASCENDING),
                    ("status", pymongo.ASCENDING),
                    ("createdAt", pymongo.DESCENDING),
                ]
            ),
            pymongo.IndexModel(
                [("listingId", pymongo.ASCENDING), ("status", pymongo.ASCENDING)]
            ),
        ]


class MarketplaceOrder(TimestampedDocument):
    """Escrow order holding buyer COIN until buyer confirms, 10h expires, or admin resolves."""

    listingId: PydanticObjectId
    threadId: PydanticObjectId
    offerId: PydanticObjectId
    sellerAuthId: PydanticObjectId
    sellerUserId: PydanticObjectId
    buyerAuthId: PydanticObjectId
    buyerUserId: PydanticObjectId
    amountCoins: int
    status: OrderStatus = "ESCROW_HELD"
    escrowLedgerId: str
    acceptedAt: datetime
    deliveredAt: datetime | None = None
    deliveryNote: str | None = None
    autoReleaseAt: datetime | None = None
    autoReleasePaused: bool = False
    autoReleaseWarningSentAt: datetime | None = None
    disputedAt: datetime | None = None
    disputedByAuthId: PydanticObjectId | None = None
    disputeReason: str | None = None
    resolvedAt: datetime | None = None
    resolvedByAuthId: PydanticObjectId | None = None
    resolutionNote: str | None = None
    buyerPayoutCoins: int = 0
    sellerPayoutCoins: int = 0
    buyerCompensationCoins: int = 0
    sellerCompensationCoins: int = 0
    compensationCurrency: Literal["COIN", "SPARKS"] = "COIN"

    class Settings:
        name = "marketplace_orders"
        indexes = [
            pymongo.IndexModel([("offerId", pymongo.ASCENDING)], unique=True),
            pymongo.IndexModel(
                [("listingId", pymongo.ASCENDING), ("status", pymongo.ASCENDING)]
            ),
            pymongo.IndexModel(
                [("threadId", pymongo.ASCENDING), ("createdAt", pymongo.DESCENDING)]
            ),
            pymongo.IndexModel(
                [("status", pymongo.ASCENDING), ("autoReleaseAt", pymongo.ASCENDING)]
            ),
            pymongo.IndexModel(
                [
                    ("status", pymongo.ASCENDING),
                    ("autoReleasePaused", pymongo.ASCENDING),
                    ("autoReleaseWarningSentAt", pymongo.ASCENDING),
                    ("autoReleaseAt", pymongo.ASCENDING),
                ],
                name="escrow_deadline_warning_idx",
            ),
            pymongo.IndexModel(
                [("buyerAuthId", pymongo.ASCENDING), ("createdAt", pymongo.DESCENDING)]
            ),
            pymongo.IndexModel(
                [("sellerAuthId", pymongo.ASCENDING), ("createdAt", pymongo.DESCENDING)]
            ),
        ]


class MarketplaceReview(TimestampedDocument):
    """Lifetime review between two users (editable on subsequent trades, max 1 per pair)."""

    reviewerAuthId: PydanticObjectId
    targetAuthId: PydanticObjectId
    lastOrderId: PydanticObjectId
    roleContext: ReviewRoleContext
    rating: int = Field(ge=1, le=5)
    comment: str
    editCount: int = 0

    class Settings:
        name = "marketplace_reviews"
        indexes = [
            pymongo.IndexModel(
                [("reviewerAuthId", pymongo.ASCENDING), ("targetAuthId", pymongo.ASCENDING)],
                unique=True,
            ),
            pymongo.IndexModel(
                [("targetAuthId", pymongo.ASCENDING), ("updatedAt", pymongo.DESCENDING)]
            ),
        ]
