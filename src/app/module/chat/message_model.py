from datetime import datetime
from typing import Literal

import pymongo
from beanie import PydanticObjectId
from pydantic import Field

from src.util.base_document import TimestampedDocument


class Message(TimestampedDocument):
    chatId: PydanticObjectId
    sender: PydanticObjectId
    receiver: PydanticObjectId
    message: str = ""
    photos: list[str] = Field(default_factory=list)
    status: Literal["sent", "delivered", "read"] = "sent"
    deliveredAt: datetime | None = None
    readAt: datetime | None = None
    isRead: bool = False
    clientTempId: str | None = None

    class Settings:
        name = "messages"
        indexes = [
            # Hot path: paginated message history for a chat, newest first
            pymongo.IndexModel(
                [("chatId", pymongo.ASCENDING), ("createdAt", pymongo.DESCENDING)]
            ),
            # Hot path: unread counts per receiver
            pymongo.IndexModel(
                [("receiver", pymongo.ASCENDING), ("isRead", pymongo.ASCENDING)]
            ),
            # Hot path: mark-seen & per-chat unread count IXSCAN
            pymongo.IndexModel(
                [
                    ("chatId", pymongo.ASCENDING),
                    ("receiver", pymongo.ASCENDING),
                    ("isRead", pymongo.ASCENDING),
                ]
            ),
            # Hot path: auto-deliver pending 'sent' messages when receiver reconnects
            pymongo.IndexModel(
                [("receiver", pymongo.ASCENDING), ("status", pymongo.ASCENDING)]
            ),
            # Hot path: per-chat delivery & clientTempId idempotency
            pymongo.IndexModel(
                [
                    ("chatId", pymongo.ASCENDING),
                    ("receiver", pymongo.ASCENDING),
                    ("status", pymongo.ASCENDING),
                ]
            ),
            pymongo.IndexModel(
                [
                    ("chatId", pymongo.ASCENDING),
                    ("sender", pymongo.ASCENDING),
                    ("clientTempId", pymongo.ASCENDING),
                ]
            ),
        ]
