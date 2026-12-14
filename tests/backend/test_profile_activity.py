from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from bson import ObjectId

from src.app.module.post.post_service import (
    _parse_limit as parse_post_limit,
)
from src.app.module.post.post_service import (
    _serialize_post,
)
from src.app.module.user.user_social_service import (
    _parse_limit as parse_social_limit,
)
from src.app.module.user.user_social_service import (
    get_activity_summary,
    invalidate_activity_summary,
)
from src.error.api_error import ApiError


def test_serialize_post_hides_moderation_fields_by_default() -> None:
    oid = ObjectId()
    author_oid = ObjectId()
    user_oid = ObjectId()
    doc = {
        "_id": oid,
        "authorId": author_oid,
        "author": {
            "authId": author_oid,
            "userId": user_oid,
            "name": "Tester",
            "profile_image": None,
            "playStyle": "QUICK_COUNTER",
            "favoriteFormation": "4-3-3",
        },
        "headline": "Formation tips",
        "body": "Use 4-3-3 counter",
        "tags": ["tactics"],
        "photos": [],
        "likeCount": 5,
        "commentCount": 2,
        "reportCount": 3,
        "lastReportedAt": "2026-12-08T00:00:00Z",
        "isDeleted": False,
        "deletedAt": None,
        "createdAt": "2026-12-08T00:00:00Z",
        "updatedAt": "2026-12-08T00:00:00Z",
    }

    public_payload = _serialize_post(doc)
    assert public_payload["_id"] == str(oid)
    assert public_payload["likeCount"] == 5
    assert "reportCount" not in public_payload
    assert "lastReportedAt" not in public_payload
    assert "isDeleted" not in public_payload
    assert "deletedAt" not in public_payload

    admin_payload = _serialize_post(doc, include_moderation=True)
    assert admin_payload["reportCount"] == 3
    assert admin_payload["isDeleted"] is False


def test_parse_limit_validation_and_clamping() -> None:
    assert parse_post_limit(None, default=10) == 10
    assert parse_post_limit("100", default=10) == 50
    assert parse_post_limit("0", default=10) == 1
    assert parse_social_limit("25", default=20) == 25

    with pytest.raises(ApiError) as exc_info:
        parse_post_limit("abc")
    assert exc_info.value.status_code == 400

    with pytest.raises(ApiError) as exc_info2:
        parse_social_limit("xyz")
    assert exc_info2.value.status_code == 400


@pytest.mark.asyncio
async def test_invalidate_activity_summary_uses_unlink() -> None:
    mock_redis = MagicMock()
    mock_redis.unlink = AsyncMock()
    auth_id = str(ObjectId())

    with patch(
        "src.app.module.user.user_social_service.get_redis_client",
        return_value=mock_redis,
    ):
        await invalidate_activity_summary(auth_id)

    mock_redis.unlink.assert_awaited_once_with(
        f"cache:user:activity_summary:{auth_id}"
    )


@pytest.mark.asyncio
async def test_get_activity_summary_uses_cache_and_computes_counts() -> None:
    viewer_id = str(ObjectId())
    viewer = SimpleNamespace(authId=viewer_id)

    expected = {
        "postsCount": 4,
        "followingCount": 3,
        "followersCount": 7,
        "likedPostsCount": 9,
        "commentedPostsCount": 2,
    }

    with (
        patch(
            "src.app.module.user.user_social_service._get_blocked_peer_oids",
            new=AsyncMock(return_value=set()),
        ),
        patch(
            "src.app.module.user.user_social_service.Post.get_pymongo_collection",
            return_value=MagicMock(count_documents=AsyncMock(return_value=4)),
        ),
        patch(
            "src.app.module.user.user_social_service._count_active_follows",
            new=AsyncMock(side_effect=[3, 7]),
        ),
        patch(
            "src.app.module.user.user_social_service._count_active_liked_posts",
            new=AsyncMock(return_value=9),
        ),
        patch(
            "src.app.module.user.user_social_service._count_active_commented_posts",
            new=AsyncMock(return_value=2),
        ),
        patch(
            "src.util.cache_helpers.get_redis_client",
            return_value=None,
        ),
    ):
        result = await get_activity_summary({"authId": viewer.authId})

    assert result == expected
