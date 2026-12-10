import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from bson import ObjectId

from src.app.module.user.author_sync_service import (
    AUTHOR_CACHE_PREFIX,
    hydrate_comments_authors,
    hydrate_posts_authors,
    propagate_author_snapshots,
    sync_author_profile_change,
)


def _mock_find_cursor(rows: list[dict]) -> MagicMock:
    cursor = MagicMock()
    cursor.to_list = AsyncMock(return_value=rows)
    return cursor


@pytest.mark.asyncio
async def test_hydrate_posts_authors_uses_mget_and_in_fallback() -> None:
    cached_id = str(ObjectId())
    missed_oid = ObjectId()
    missed_id = str(missed_oid)

    posts = [
        {
            "_id": str(ObjectId()),
            "authorId": cached_id,
            "author": {
                "authId": cached_id,
                "name": "Old Cached",
                "profile_image": "https://old.example/1.jpg",
                "playStyle": "LONG_BALL",
                "favoriteFormation": "4-4-2",
            },
        },
        {
            "_id": str(ObjectId()),
            "authorId": missed_id,
            "author": {
                "authId": missed_id,
                "name": "Old DB",
                "profile_image": "https://old.example/2.jpg",
                "playStyle": "OUT_WIDE",
                "favoriteFormation": "3-5-2",
            },
        },
    ]

    mock_pipe = MagicMock()
    mock_pipe.set = MagicMock(return_value=mock_pipe)
    mock_pipe.execute = AsyncMock(return_value=[True])
    mock_pipe_cm = MagicMock()
    mock_pipe_cm.__aenter__ = AsyncMock(return_value=mock_pipe)
    mock_pipe_cm.__aexit__ = AsyncMock(return_value=False)

    mock_redis = MagicMock()
    mock_redis.mget = AsyncMock(
        return_value=[
            json.dumps(
                {
                    "name": "New Cached",
                    "profile_image": "https://new.example/1.jpg",
                    "playStyle": "QUICK_COUNTER",
                    "favoriteFormation": "4-3-3",
                }
            ),
            None,
        ]
    )
    mock_redis.pipeline = MagicMock(return_value=mock_pipe_cm)

    user_col = MagicMock()
    user_col.find = MagicMock(
        return_value=_mock_find_cursor(
            [
                {
                    "authId": missed_oid,
                    "name": "New DB",
                    "profile_image": "https://new.example/2.jpg",
                    "playStyle": "POSSESSION_GAME",
                    "favoriteFormation": "4-2-3-1",
                }
            ]
        )
    )
    admin_col = MagicMock()
    admin_col.find = MagicMock(return_value=_mock_find_cursor([]))

    with (
        patch(
            "src.app.module.user.author_sync_service.get_redis_client",
            return_value=mock_redis,
        ),
        patch(
            "src.app.module.user.author_sync_service.User.get_pymongo_collection",
            return_value=user_col,
        ),
        patch(
            "src.app.module.user.author_sync_service.Admin.get_pymongo_collection",
            return_value=admin_col,
        ),
    ):
        await hydrate_posts_authors(posts)

    assert posts[0]["author"]["name"] == "New Cached"
    assert posts[0]["author"]["profile_image"] == "https://new.example/1.jpg"
    assert posts[1]["author"]["name"] == "New DB"
    assert posts[1]["author"]["profile_image"] == "https://new.example/2.jpg"
    assert posts[1]["author"]["favoriteFormation"] == "4-2-3-1"
    # Verify non-deprecated SET with ex= is used on pipeline instead of SETEX
    mock_pipe.set.assert_called_once()
    assert mock_pipe.set.call_args.kwargs["ex"] >= 1


@pytest.mark.asyncio
async def test_hydrate_comments_authors_overlays_live_avatar() -> None:
    auth_oid = ObjectId()
    comments = [
        {
            "_id": str(ObjectId()),
            "authorId": str(auth_oid),
            "authorName": "Stale Name",
            "authorImage": "https://stale.example/a.jpg",
            "text": "Nice goal!",
        }
    ]

    with patch(
        "src.app.module.user.author_sync_service.get_live_author_summaries",
        new=AsyncMock(
            return_value={
                str(auth_oid): {
                    "name": "Fresh Name",
                    "profile_image": "https://fresh.example/a.jpg",
                    "playStyle": None,
                    "favoriteFormation": None,
                }
            }
        ),
    ):
        await hydrate_comments_authors(comments)

    assert comments[0]["authorName"] == "Fresh Name"
    assert comments[0]["authorImage"] == "https://fresh.example/a.jpg"


@pytest.mark.asyncio
async def test_propagate_author_snapshots_updates_posts_and_comments() -> None:
    auth_oid = ObjectId()
    post_col = MagicMock()
    post_col.update_many = AsyncMock()
    comment_col = MagicMock()
    comment_col.update_many = AsyncMock()

    with (
        patch(
            "src.app.module.user.author_sync_service.Post.get_pymongo_collection",
            return_value=post_col,
        ),
        patch(
            "src.app.module.user.author_sync_service.PostComment.get_pymongo_collection",
            return_value=comment_col,
        ),
    ):
        await propagate_author_snapshots(
            auth_oid,
            {
                "name": "x2",
                "profile_image": "https://cdn.example/new_avatar.jpg",
                "playStyle": "QUICK_COUNTER",
                "favoriteFormation": "4-3-3",
            },
        )

    post_col.update_many.assert_awaited_once_with(
        {"authorId": auth_oid},
        {
            "$set": {
                "author.name": "x2",
                "author.profile_image": "https://cdn.example/new_avatar.jpg",
                "author.playStyle": "QUICK_COUNTER",
                "author.favoriteFormation": "4-3-3",
            }
        },
    )
    comment_col.update_many.assert_awaited_once_with(
        {"authorId": auth_oid},
        {
            "$set": {
                "authorName": "x2",
                "authorImage": "https://cdn.example/new_avatar.jpg",
            }
        },
    )


@pytest.mark.asyncio
async def test_sync_author_profile_change_unlinks_and_dispatches() -> None:
    auth_id = str(ObjectId())
    mock_redis = MagicMock()
    mock_redis.unlink = AsyncMock()

    dispatched: list[object] = []

    def _capture(coro: object) -> None:
        dispatched.append(coro)
        if hasattr(coro, "close"):
            coro.close()

    with (
        patch(
            "src.app.module.user.author_sync_service.get_redis_client",
            return_value=mock_redis,
        ),
        patch(
            "src.app.module.user.author_sync_service.fire_and_forget",
            side_effect=_capture,
        ),
    ):
        await sync_author_profile_change(
            auth_id,
            {
                "name": "x2",
                "profile_image": "https://cdn.example/new.jpg",
                "playStyle": None,
                "favoriteFormation": None,
            },
        )

    mock_redis.unlink.assert_awaited_once_with(f"{AUTHOR_CACHE_PREFIX}{auth_id}")
    assert len(dispatched) == 1
