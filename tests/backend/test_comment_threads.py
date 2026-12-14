import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from beanie import PydanticObjectId
from bson import ObjectId
from httpx import AsyncClient
from pydantic import ValidationError

from src.app.module.post.post_model import PostAuthorSummary
from src.app.module.post.post_service import PostService
from src.app.module.post.post_validation import CreateComment, ReactComment
from src.error.api_error import ApiError
from src.util.base_document import utcnow
from src.util.enum import EnumUserRole


def test_comment_and_reaction_validation() -> None:
    c = CreateComment.model_validate({"body": {"text": "Nice pass!", "parentId": "  abc123  "}})
    assert c.body.text == "Nice pass!"
    assert c.body.parentId == "abc123"

    r_like = ReactComment.model_validate({"body": {"reaction": "like"}})
    r_dislike = ReactComment.model_validate({"body": {"reaction": "dislike"}})
    assert r_like.body.reaction == "like"
    assert r_dislike.body.reaction == "dislike"

    with pytest.raises(ValidationError):
        ReactComment.model_validate({"body": {"reaction": "laugh"}})


@pytest.mark.asyncio
async def test_reply_to_reply_flattens_to_root_parent_and_increments_counts() -> None:
    post_oid = ObjectId()
    post_author_oid = ObjectId()
    root_comment_oid = ObjectId()
    reply_target_oid = ObjectId()
    reply_target_author_oid = ObjectId()
    commenter_auth_oid = ObjectId()
    commenter_user_oid = ObjectId()

    user_payload = {
        "authId": str(commenter_auth_oid),
        "userId": str(commenter_user_oid),
        "role": EnumUserRole.USER,
    }
    author_summary = PostAuthorSummary(
        authId=PydanticObjectId(commenter_auth_oid),
        userId=PydanticObjectId(commenter_user_oid),
        name="Nafis",
        profile_image=None,
    )

    mock_post_col = MagicMock()
    mock_post_col.find_one = AsyncMock(
        return_value={"_id": post_oid, "authorId": post_author_oid, "tags": []}
    )
    mock_post_col.update_one = AsyncMock()

    mock_comment_col = MagicMock()
    mock_comment_col.find_one = AsyncMock(
        return_value={
            "_id": reply_target_oid,
            "parentId": root_comment_oid,
            "authorId": reply_target_author_oid,
            "authorName": "OldName",
        }
    )
    mock_comment_col.update_one = AsyncMock()

    class FakePostComment:
        def __init__(self, **kwargs) -> None:
            self.id = ObjectId()
            self._data = {"_id": self.id, "createdAt": utcnow(), **kwargs}
            for k, v in self._data.items():
                setattr(self, k, v)

        async def insert(self) -> None:
            return None

        def model_dump(self, by_alias: bool = True) -> dict:
            return dict(self._data)

    FakePostComment.get_pymongo_collection = staticmethod(lambda: mock_comment_col)

    bg_tasks: list[asyncio.Task] = []

    with (
        patch("src.app.module.post.post_service.Post.get_pymongo_collection", return_value=mock_post_col),
        patch("src.app.module.post.post_service.PostComment", FakePostComment),
        patch(
            "src.app.module.post.post_service.get_live_author_summaries",
            new=AsyncMock(return_value={str(reply_target_author_oid): {"name": "Arif"}}),
        ),
        patch(
            "src.app.module.post.post_service._resolve_author_summary",
            new=AsyncMock(return_value=author_summary),
        ),
        patch(
            "src.app.module.post.post_service._notify_post_comment",
            new=AsyncMock(),
        ) as mock_notify,
        patch(
            "src.app.module.post.post_service.record_user_affinity",
            new=AsyncMock(),
        ),
        patch(
            "src.app.module.post.post_service.invalidate_activity_summary",
            new=AsyncMock(),
        ),
        patch(
            "src.app.module.post.post_service.award_post_comment_sparks",
            new=AsyncMock(return_value=0),
        ),
        patch(
            "src.app.module.post.post_service.fire_and_forget",
            side_effect=lambda c: bg_tasks.append(asyncio.create_task(c)),
        ),
    ):
        res = await PostService.add_comment(
            user_payload,  # type: ignore[arg-type]
            str(post_oid),
            {"text": "Agreed!", "parentId": str(reply_target_oid)},
        )
        await asyncio.gather(*bg_tasks)

    assert res["parentId"] == str(root_comment_oid)
    assert res["replyToAuthId"] == str(reply_target_author_oid)
    assert res["replyToName"] == "Arif"
    assert res["myReaction"] is None
    mock_post_col.update_one.assert_awaited_once_with(
        {"_id": post_oid}, {"$inc": {"commentCount": 1}}
    )
    mock_comment_col.update_one.assert_awaited_once()
    assert mock_comment_col.update_one.call_args[0][0] == {"_id": root_comment_oid}
    assert mock_notify.await_count == 2


@pytest.mark.asyncio
async def test_toggle_comment_reaction_switch_and_undo() -> None:
    comment_oid = ObjectId()
    post_oid = ObjectId()
    author_oid = ObjectId()
    user_oid = ObjectId()
    user_payload = {"authId": str(user_oid), "userId": str(ObjectId()), "role": EnumUserRole.USER}

    mock_comment_col = MagicMock()
    mock_comment_col.find_one = AsyncMock(
        return_value={
            "_id": comment_oid,
            "postId": post_oid,
            "authorId": author_oid,
            "text": "Good tactics",
            "likeCount": 1,
            "dislikeCount": 0,
        }
    )
    mock_comment_col.find_one_and_update = AsyncMock(
        side_effect=[
            {"likeCount": 0, "dislikeCount": 1},
            {"likeCount": 0, "dislikeCount": 0},
        ]
    )

    mock_react_col = MagicMock()
    # First call: existing "like" -> switch to "dislike"
    # Second call: existing "dislike" -> tap "dislike" again -> remove
    react_doc_id = ObjectId()
    mock_react_col.find_one = AsyncMock(
        side_effect=[
            {"_id": react_doc_id, "reaction": "like"},
            {"_id": react_doc_id, "reaction": "dislike"},
        ]
    )
    mock_react_col.find_one_and_update = AsyncMock(return_value={"_id": react_doc_id})
    mock_react_col.find_one_and_delete = AsyncMock(return_value={"_id": react_doc_id})

    with (
        patch(
            "src.app.module.post.post_service.PostComment.get_pymongo_collection",
            return_value=mock_comment_col,
        ),
        patch(
            "src.app.module.post.post_service.PostCommentReaction.get_pymongo_collection",
            return_value=mock_react_col,
        ),
        patch(
            "src.app.module.post.post_service._notify_comment_like",
            new=AsyncMock(),
        ) as mock_notify_like,
    ):
        swapped = await PostService.toggle_comment_reaction(
            user_payload, str(comment_oid), "dislike"  # type: ignore[arg-type]
        )
        undone = await PostService.toggle_comment_reaction(
            user_payload, str(comment_oid), "dislike"  # type: ignore[arg-type]
        )

    assert swapped == {
        "_id": str(comment_oid),
        "myReaction": "dislike",
        "likeCount": 0,
        "dislikeCount": 1,
    }
    assert undone == {
        "_id": str(comment_oid),
        "myReaction": None,
        "likeCount": 0,
        "dislikeCount": 0,
    }
    # No notification on dislike
    mock_notify_like.assert_not_called()


@pytest.mark.asyncio
async def test_delete_comment_allows_post_owner_and_cascades_replies() -> None:
    comment_oid = ObjectId()
    post_oid = ObjectId()
    comment_author_oid = ObjectId()
    post_owner_oid = ObjectId()
    stranger_oid = ObjectId()

    mock_comment_col = MagicMock()
    mock_comment_col.find_one = AsyncMock(
        return_value={
            "_id": comment_oid,
            "postId": post_oid,
            "parentId": None,
            "authorId": comment_author_oid,
        }
    )
    mock_comment_col.update_one = AsyncMock()
    mock_comment_col.update_many = AsyncMock(return_value=MagicMock(modified_count=2))

    mock_post_col = MagicMock()
    mock_post_col.find_one = AsyncMock(return_value={"_id": post_oid, "authorId": post_owner_oid})
    mock_post_col.update_one = AsyncMock()

    with (
        patch(
            "src.app.module.post.post_service.PostComment.get_pymongo_collection",
            return_value=mock_comment_col,
        ),
        patch(
            "src.app.module.post.post_service.Post.get_pymongo_collection",
            return_value=mock_post_col,
        ),
        patch(
            "src.app.module.post.post_service.invalidate_activity_summary",
            new=AsyncMock(),
        ),
        patch(
            "src.app.module.post.post_service.award_post_comment_sparks",
            new=AsyncMock(return_value=0),
        ),
        patch(
            "src.app.module.post.post_service.fire_and_forget",
            side_effect=lambda c: c.close(),
        ),
    ):
        with pytest.raises(ApiError) as exc_info:
            await PostService.delete_comment(
                {"authId": str(stranger_oid), "role": EnumUserRole.USER},  # type: ignore[arg-type]
                str(comment_oid),
            )
        assert exc_info.value.status_code == 403

        deleted = await PostService.delete_comment(
            {"authId": str(post_owner_oid), "role": EnumUserRole.USER},  # type: ignore[arg-type]
            str(comment_oid),
        )

    assert deleted["deletedCount"] == 3


@pytest.mark.asyncio
async def test_comment_endpoints_require_auth(async_client: AsyncClient) -> None:
    cid = str(ObjectId())
    r1 = await async_client.get(f"/api/v1/post/comments/{cid}/replies")
    r2 = await async_client.post(
        f"/api/v1/post/comments/{cid}/reaction", json={"reaction": "like"}
    )
    r3 = await async_client.delete(f"/api/v1/post/comments/{cid}")
    assert r1.status_code == 401
    assert r2.status_code == 401
    assert r3.status_code == 401
