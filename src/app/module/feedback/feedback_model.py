from datetime import datetime
from typing import Annotated, Literal

import pymongo
from beanie import Indexed, PydanticObjectId
from pydantic import Field

from src.util.base_document import TimestampedDocument

FeedbackCategory = Literal[
    "feature_request",
    "bug_report",
    "account_issue",
    "payment_wallet",
    "marketplace_trade",
    "other",
]
FeedbackVisibility = Literal["public", "private"]
FeedbackStatus = Literal[
    "PENDING",
    "PLANNED",
    "IN_PROGRESS",
    "RESOLVED",
    "CLOSED",
]


class Feedback(TimestampedDocument):
    """Structured user feedback supporting guided Q&A, visibility, 1 image, and community voting."""

    user: Annotated[PydanticObjectId | None, Indexed()] = None
    authId: Annotated[PydanticObjectId | None, Indexed()] = None
    name: str
    email: str = ""
    category: FeedbackCategory = "other"
    subject: str = ""
    feedback: str
    followUpAnswers: list[dict[str, str]] = Field(default_factory=list)
    visibility: FeedbackVisibility = "private"
    imageUrl: str | None = None
    voteCount: int = 0
    status: FeedbackStatus = "PENDING"
    reply: str | None = None
    repliedBy: PydanticObjectId | None = None
    repliedAt: datetime | None = None
    appVersion: str | None = None
    platform: str | None = None
    isDeleted: bool = False
    deletedAt: datetime | None = None

    class Settings:
        name = "feedbacks"
        indexes = [
            pymongo.IndexModel(
                [
                    ("visibility", pymongo.ASCENDING),
                    ("isDeleted", pymongo.ASCENDING),
                    ("voteCount", pymongo.DESCENDING),
                    ("createdAt", pymongo.DESCENDING),
                    ("_id", pymongo.DESCENDING),
                ],
                name="public_top_voted_idx",
            ),
            pymongo.IndexModel(
                [
                    ("visibility", pymongo.ASCENDING),
                    ("category", pymongo.ASCENDING),
                    ("isDeleted", pymongo.ASCENDING),
                    ("voteCount", pymongo.DESCENDING),
                    ("createdAt", pymongo.DESCENDING),
                ],
                name="public_category_top_idx",
            ),
            pymongo.IndexModel(
                [
                    ("visibility", pymongo.ASCENDING),
                    ("isDeleted", pymongo.ASCENDING),
                    ("createdAt", pymongo.DESCENDING),
                    ("_id", pymongo.DESCENDING),
                ],
                name="public_newest_idx",
            ),
            pymongo.IndexModel(
                [
                    ("authId", pymongo.ASCENDING),
                    ("isDeleted", pymongo.ASCENDING),
                    ("createdAt", pymongo.DESCENDING),
                ],
                name="user_feedback_feed_idx",
            ),
            pymongo.IndexModel(
                [
                    ("status", pymongo.ASCENDING),
                    ("isDeleted", pymongo.ASCENDING),
                    ("createdAt", pymongo.DESCENDING),
                ],
                name="admin_status_feed_idx",
            ),
            pymongo.IndexModel(
                [
                    ("isDeleted", pymongo.ASCENDING),
                    ("visibility", pymongo.ASCENDING),
                    ("createdAt", pymongo.DESCENDING),
                ],
                name="admin_visibility_feed_idx",
            ),
        ]


class FeedbackVote(TimestampedDocument):
    """Per-user unique upvote record for public feedback items (prevents duplicate/race votes)."""

    feedbackId: PydanticObjectId
    authId: PydanticObjectId
    userId: PydanticObjectId

    class Settings:
        name = "feedback_votes"
        indexes = [
            pymongo.IndexModel(
                [("feedbackId", pymongo.ASCENDING), ("authId", pymongo.ASCENDING)],
                unique=True,
                name="feedback_vote_unique_idx",
            ),
            pymongo.IndexModel(
                [("authId", pymongo.ASCENDING), ("feedbackId", pymongo.ASCENDING)],
                name="user_voted_lookup_idx",
            ),
        ]
