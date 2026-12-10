from typing import Literal

import pymongo
from beanie import PydanticObjectId

from src.util.base_document import TimestampedDocument


class PostLike(TimestampedDocument):
    postId: PydanticObjectId
    userAuthId: PydanticObjectId

    class Settings:
        name = "post_likes"
        indexes = [
            pymongo.IndexModel(
                [("postId", pymongo.ASCENDING), ("userAuthId", pymongo.ASCENDING)],
                unique=True,
            ),
            pymongo.IndexModel(
                [("userAuthId", pymongo.ASCENDING), ("_id", pymongo.DESCENDING)]
            ),
        ]


class PostComment(TimestampedDocument):
    postId: PydanticObjectId
    parentId: PydanticObjectId | None = None
    replyToAuthId: PydanticObjectId | None = None
    replyToName: str | None = None
    authorId: PydanticObjectId
    authorName: str
    authorImage: str | None = None
    authorBadge: str | None = None
    text: str
    replyCount: int = 0
    likeCount: int = 0
    dislikeCount: int = 0
    isDeleted: bool = False

    class Settings:
        name = "post_comments"
        indexes = [
            pymongo.IndexModel(
                [
                    ("postId", pymongo.ASCENDING),
                    ("parentId", pymongo.ASCENDING),
                    ("isDeleted", pymongo.ASCENDING),
                    ("_id", pymongo.DESCENDING),
                ]
            ),
            pymongo.IndexModel(
                [
                    ("parentId", pymongo.ASCENDING),
                    ("isDeleted", pymongo.ASCENDING),
                    ("_id", pymongo.ASCENDING),
                ]
            ),
            pymongo.IndexModel(
                [
                    ("postId", pymongo.ASCENDING),
                    ("isDeleted", pymongo.ASCENDING),
                    ("_id", pymongo.DESCENDING),
                ]
            ),
            pymongo.IndexModel(
                [
                    ("authorId", pymongo.ASCENDING),
                    ("isDeleted", pymongo.ASCENDING),
                    ("_id", pymongo.DESCENDING),
                ]
            ),
        ]


class PostCommentReaction(TimestampedDocument):
    commentId: PydanticObjectId
    userAuthId: PydanticObjectId
    reaction: Literal["like", "dislike"]

    class Settings:
        name = "post_comment_reactions"
        indexes = [
            pymongo.IndexModel(
                [("commentId", pymongo.ASCENDING), ("userAuthId", pymongo.ASCENDING)],
                unique=True,
            ),
            pymongo.IndexModel(
                [("userAuthId", pymongo.ASCENDING), ("_id", pymongo.DESCENDING)]
            ),
        ]
