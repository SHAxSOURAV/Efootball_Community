from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from bson import ObjectId

from src.app.module.room.room_service import _notify_room_followers
from src.util.base_document import utcnow
from src.util.enum import EnumNotificationType, EnumSocketEvent
from src.util.post_notification import (
    post_notification,
    post_notification_batch,
    should_send_dedup_notification,
)


@pytest.mark.asyncio
async def test_post_notification_skips_push_when_user_is_online() -> None:
    recipient_id = str(ObjectId())
    fake_doc = SimpleNamespace(id=ObjectId(), createdAt=utcnow())
    bg_tasks = []

    class FakeNotification:
        def __init__(self, **_kwargs) -> None:
            pass

        async def insert(self):
            return fake_doc

    with (
        patch("src.util.post_notification.Notification", FakeNotification),
        patch(
            "src.util.post_notification.sio.emit",
            new=AsyncMock(),
        ) as mock_emit,
        patch(
            "src.util.post_notification.has_active_sockets",
            new=AsyncMock(return_value=True),
        ),
        patch(
            "src.util.post_notification.send_onesignal_notification",
            new=AsyncMock(),
        ) as mock_push,
        patch(
            "src.util.post_notification.fire_and_forget",
            side_effect=lambda c: bg_tasks.append(c),
        ),
    ):
        await post_notification(
            title="Arif",
            message="Pass me the room ID",
            to_id=recipient_id,
            notification_type=EnumNotificationType.CHAT,
        )

    mock_emit.assert_awaited_once()
    mock_push.assert_not_called()
    assert bg_tasks == []


@pytest.mark.asyncio
async def test_post_notification_sends_push_when_user_is_offline() -> None:
    recipient_id = str(ObjectId())
    fake_doc = SimpleNamespace(id=ObjectId(), createdAt=utcnow())
    scheduled: list = []

    class FakeNotification:
        def __init__(self, **_kwargs) -> None:
            pass

        async def insert(self):
            return fake_doc

    with (
        patch("src.util.post_notification.Notification", FakeNotification),
        patch("src.util.post_notification.sio.emit", new=AsyncMock()),
        patch(
            "src.util.post_notification.has_active_sockets",
            new=AsyncMock(return_value=False),
        ),
        patch(
            "src.util.post_notification.send_onesignal_notification",
            return_value=AsyncMock()(),
        ) as mock_push,
        patch(
            "src.util.post_notification.fire_and_forget",
            side_effect=lambda c: (scheduled.append(c), c.close()),
        ),
    ):
        await post_notification(
            title="Arif",
            message="Match ready?",
            to_id=recipient_id,
            notification_type=EnumNotificationType.CHAT,
        )

    mock_push.assert_called_once()
    assert len(scheduled) == 1


@pytest.mark.asyncio
async def test_post_notification_batch_splits_online_socket_and_offline_push() -> None:
    online_uid = str(ObjectId())
    offline_uid = str(ObjectId())
    inserted_res = SimpleNamespace(inserted_ids=[ObjectId(), ObjectId()])
    scheduled: list = []

    async def fake_has_active(uid: str) -> bool:
        return uid == online_uid

    mock_notif_col = MagicMock()
    mock_notif_col.insert_many = AsyncMock(return_value=inserted_res)

    with (
        patch(
            "src.util.post_notification.Notification.get_pymongo_collection",
            return_value=mock_notif_col,
        ),
        patch(
            "src.util.post_notification.has_active_sockets",
            side_effect=fake_has_active,
        ),
        patch(
            "src.util.post_notification.sio.emit",
            new=AsyncMock(),
        ) as mock_emit,
        patch(
            "src.util.post_notification.send_onesignal_notification",
            return_value=AsyncMock()(),
        ) as mock_push,
        patch(
            "src.util.post_notification.fire_and_forget",
            side_effect=lambda c: (scheduled.append(c), c.close()),
        ),
    ):
        count = await post_notification_batch(
            recipient_user_ids=[online_uid, offline_uid, online_uid],
            title="Arif shared a Live Room",
            message="1V1 · Golden Goal · Room ID: 04528190",
            notification_type=EnumNotificationType.ROOM,
            data={"type": "room", "roomId": "04528190"},
        )

    assert count == 2
    mock_emit.assert_awaited_once()
    assert mock_emit.call_args[0][0] == EnumSocketEvent.NOTIFICATION
    assert mock_emit.call_args[1]["room"] == online_uid
    mock_push.assert_called_once()
    assert mock_push.call_args[1]["user_id"] == [offline_uid]


@pytest.mark.asyncio
async def test_notify_room_followers_targets_only_unblocked_followers() -> None:
    creator_auth_oid = ObjectId()
    follower_auth_oid = ObjectId()
    blocked_follower_oid = ObjectId()
    follower_user_id = str(ObjectId())

    mock_cursor = MagicMock()
    mock_cursor.to_list = AsyncMock(
        return_value=[
            {"followerAuthId": follower_auth_oid},
            {"followerAuthId": blocked_follower_oid},
        ]
    )
    mock_follow_col = MagicMock()
    mock_follow_col.find = MagicMock(return_value=mock_cursor)

    with (
        patch(
            "src.app.module.room.room_service.UserFollow.get_pymongo_collection",
            return_value=mock_follow_col,
        ),
        patch(
            "src.app.module.room.room_service._get_blocked_author_oids",
            new=AsyncMock(return_value={blocked_follower_oid}),
        ),
        patch(
            "src.app.module.room.room_service.resolve_profile_user_ids",
            new=AsyncMock(return_value={str(follower_auth_oid): follower_user_id}),
        ) as mock_resolve,
        patch(
            "src.app.module.room.room_service.post_notification_batch",
            new=AsyncMock(return_value=1),
        ) as mock_batch,
    ):
        await _notify_room_followers(
            creator_auth_oid,
            "Arif",
            str(ObjectId()),
            {
                "_id": str(ObjectId()),
                "roomId": "04528190",
                "roomType": "1v1",
                "playType": "golden_goal",
            },
        )

    mock_resolve.assert_awaited_once_with([str(follower_auth_oid)])
    mock_batch.assert_awaited_once()
    assert mock_batch.call_args[1]["recipient_user_ids"] == [follower_user_id]
    assert mock_batch.call_args[1]["notification_type"] == EnumNotificationType.ROOM


@pytest.mark.asyncio
async def test_should_send_dedup_notification_uses_nx_ex() -> None:
    mock_redis = MagicMock()
    mock_redis.set = AsyncMock(side_effect=[True, False])

    with patch(
        "src.util.post_notification.get_redis_client",
        return_value=mock_redis,
    ):
        assert await should_send_dedup_notification("k1", ttl_seconds=300) is True
        assert await should_send_dedup_notification("k1", ttl_seconds=300) is False
