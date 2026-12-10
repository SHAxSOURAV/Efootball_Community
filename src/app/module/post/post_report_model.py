from datetime import datetime
from typing import Literal

import pymongo
from beanie import PydanticObjectId

from src.util.base_document import TimestampedDocument

ReportReason = Literal["SPAM", "HARASSMENT", "INAPPROPRIATE", "SCAM", "OTHER"]
ReportStatus = Literal["PENDING", "REVIEWED", "DISMISSED"]


class PostReport(TimestampedDocument):
    postId: PydanticObjectId
    reporterAuthId: PydanticObjectId
    reporterName: str
    reason: ReportReason
    details: str | None = None
    status: ReportStatus = "PENDING"
    reviewedBy: PydanticObjectId | None = None
    reviewedAt: datetime | None = None

    class Settings:
        name = "post_reports"
        indexes = [
            pymongo.IndexModel(
                [("postId", pymongo.ASCENDING), ("reporterAuthId", pymongo.ASCENDING)],
                unique=True,
            ),
            pymongo.IndexModel(
                [("status", pymongo.ASCENDING), ("_id", pymongo.DESCENDING)]
            ),
            pymongo.IndexModel(
                [("postId", pymongo.ASCENDING), ("status", pymongo.ASCENDING)]
            ),
        ]
