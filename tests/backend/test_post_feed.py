from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from bson import ObjectId

from src.app.module.post.post_service import get_feed
from src.util.enum import EnumUserRole


@pytest.mark.asyncio
@pytest.mark.parametrize("query_params", [{}, {"mode": ""}, {"mode": "   "}])
async def test_get_feed_defaults_to_for_you(query_params: dict[str, str]) -> None:
    viewer_id = str(ObjectId())
    viewer = {"authId": viewer_id, "role": EnumUserRole.USER}
    post_oid = ObjectId()
    author_oid = ObjectId()

    mock_post_doc = {
        "_id": post_oid,
        "authorId": author_oid,
        "author": {"authId": author_oid, "name": "Tester"},
        "headline": "Ranked post",
        "body": "Body",
        "tags": ["tactics"],
        "photos": [],
        "likeCount": 1,
        "commentCount": 0,
    }

    mock_cursor = MagicMock()
    mock_cursor.to_list = AsyncMock(return_value=[mock_post_doc])
    mock_col = MagicMock()
    mock_col.find = MagicMock(return_value=mock_cursor)

    with (
        patch(
            "src.app.module.post.post_service._get_blocked_author_oids",
            new=AsyncMock(return_value=set()),
        ),
        patch(
            "src.app.module.post.post_service.Post.get_pymongo_collection",
            return_value=mock_col,
        ),
        patch(
            "src.app.module.post.post_service.get_ranked_post_ids",
            new=AsyncMock(return_value=[str(post_oid)]),
        ) as mock_rank,
        patch(
            "src.app.module.post.post_service.hydrate_posts_authors",
            new=AsyncMock(),
        ),
        patch(
            "src.app.module.post.post_service._attach_liked_flags",
            new=AsyncMock(side_effect=lambda items, _vid: items),
        ),
        patch(
            "src.app.module.post.post_service.fire_and_forget",
            side_effect=lambda coro: coro.close(),
        ),
    ):
        result = await get_feed(query_params, viewer=viewer)  # type: ignore[arg-type]

    mock_rank.assert_awaited_once_with(
        viewer_id, EnumUserRole.USER, force_refresh=False
    )
    assert result["meta"]["mode"] == "for_you"
    assert len(result["data"]) == 1
    assert result["data"][0]["_id"] == str(post_oid)
