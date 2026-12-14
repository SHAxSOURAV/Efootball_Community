import pymongo
from beanie import PydanticObjectId

from src.util.base_document import TimestampedDocument


class UserFollow(TimestampedDocument):
    followerAuthId: PydanticObjectId
    followingAuthId: PydanticObjectId

    class Settings:
        name = "user_follows"
        indexes = [
            pymongo.IndexModel(
                [
                    ("followerAuthId", pymongo.ASCENDING),
                    ("followingAuthId", pymongo.ASCENDING),
                ],
                unique=True,
            ),
            pymongo.IndexModel(
                [("followerAuthId", pymongo.ASCENDING), ("_id", pymongo.DESCENDING)]
            ),
            pymongo.IndexModel(
                [("followingAuthId", pymongo.ASCENDING), ("_id", pymongo.DESCENDING)]
            ),
        ]


class UserBlock(TimestampedDocument):
    blockerAuthId: PydanticObjectId
    blockedAuthId: PydanticObjectId

    class Settings:
        name = "user_blocks"
        indexes = [
            pymongo.IndexModel(
                [
                    ("blockerAuthId", pymongo.ASCENDING),
                    ("blockedAuthId", pymongo.ASCENDING),
                ],
                unique=True,
            ),
            pymongo.IndexModel([("blockedAuthId", pymongo.ASCENDING)]),
        ]
