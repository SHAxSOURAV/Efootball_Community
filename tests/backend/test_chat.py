from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from bson import ObjectId
from httpx import AsyncClient

from src.app.module.chat.chat_service import ChatService
from src.config import config
from src.connection.connect_redis import RedisService
from src.error.api_error import ApiError
from src.util.enum import EnumUserRole
from src.util.jwt_helpers import jwt_helpers


def _make_cursor(rows: list[dict]) -> MagicMock:
    cursor = MagicMock()
    cursor.to_list = AsyncMock(return_value=rows)
    return cursor


@pytest.mark.asyncio
async def test_get_unread_count_returns_zero_when_empty() -> None:
    user_oid = ObjectId()
    user_payload = {
        "userId": str(user_oid),
        "authId": str(ObjectId()),
        "role": EnumUserRole.USER,
    }
    mock_collection = MagicMock()
    mock_collection.aggregate = AsyncMock(return_value=_make_cursor([]))

    with patch(
        "src.app.module.chat.chat_service.Message.get_pymongo_collection",
        return_value=mock_collection,
    ):
        result = await ChatService.get_unread_count(user_payload)  # type: ignore[arg-type]

    assert result == {"unreadCount": 0}
    pipeline = mock_collection.aggregate.call_args[0][0]
    assert pipeline[0] == {"$match": {"receiver": user_oid, "isRead": False}}
    assert pipeline[1] == {"$group": {"_id": "$chatId"}}
    assert pipeline[-1] == {"$count": "unreadCount"}


@pytest.mark.asyncio
async def test_get_unread_count_returns_conversation_count() -> None:
    user_oid = ObjectId()
    user_payload = {
        "userId": str(user_oid),
        "authId": str(ObjectId()),
        "role": EnumUserRole.USER,
    }
    mock_collection = MagicMock()
    mock_collection.aggregate = AsyncMock(return_value=_make_cursor([{"unreadCount": 3}]))

    with patch(
        "src.app.module.chat.chat_service.Message.get_pymongo_collection",
        return_value=mock_collection,
    ):
        result = await ChatService.get_unread_count(user_payload)  # type: ignore[arg-type]

    assert result == {"unreadCount": 3}


@pytest.mark.asyncio
async def test_get_unread_count_endpoint_requires_auth(async_client: AsyncClient) -> None:
    resp = await async_client.get("/api/v1/chat/unread-count")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_get_unread_count_endpoint_returns_only_count(
    async_client: AsyncClient,
) -> None:
    user_id = str(ObjectId())
    auth_id = str(ObjectId())
    token = jwt_helpers.create_token(
        {
            "userId": user_id,
            "authId": auth_id,
            "role": EnumUserRole.USER,
            "email": "player@example.com",
            "jti": "test-jti",
            "isBlocked": False,
            "isActive": True,
        },
        config.jwt.secret,
        "15m",
    )

    with (
        patch.object(
            RedisService,
            "is_revoked",
            new=AsyncMock(return_value=(False, False)),
        ),
        patch.object(
            ChatService,
            "get_unread_count",
            new=AsyncMock(return_value={"unreadCount": 2}),
        ) as mock_svc,
    ):
        resp = await async_client.get(
            "/api/v1/chat/unread-count",
            headers={"Authorization": f"Bearer {token}"},
        )

    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True
    assert body["data"] == {"unreadCount": 2}
    mock_svc.assert_awaited_once()


@pytest.mark.asyncio
async def test_get_all_chats_returns_list() -> None:
    user_oid = ObjectId()
    user_payload = {
        "userId": str(user_oid),
        "authId": str(ObjectId()),
        "role": EnumUserRole.USER,
    }
    sample_chats = [
        {"_id": ObjectId(), "participants": [], "unreadCount": 1, "lastMessage": None}
    ]
    mock_collection = MagicMock()
    mock_collection.aggregate = AsyncMock(return_value=_make_cursor(sample_chats))

    with patch(
        "src.app.module.chat.chat_service.Chat.get_pymongo_collection",
        return_value=mock_collection,
    ):
        result = await ChatService.get_all_chats(user_payload)  # type: ignore[arg-type]

    assert isinstance(result, list)
    assert len(result) == 1
    assert result[0]["unreadCount"] == 1


@pytest.mark.asyncio
async def test_get_chat_messages_rejects_invalid_chat_id() -> None:
    user_payload = {
        "userId": str(ObjectId()),
        "authId": str(ObjectId()),
        "role": EnumUserRole.USER,
    }
    with pytest.raises(ApiError) as exc_info:
        await ChatService.get_chat_messages(
            user_payload,  # type: ignore[arg-type]
            {"chatId": "not-an-object-id"},
        )
    assert exc_info.value.status_code == 400


@pytest.mark.asyncio
async def test_mark_chat_as_seen_updates_status_and_emits_seen_by() -> None:
    user_oid = ObjectId()
    peer_oid = ObjectId()
    chat_oid = ObjectId()

    mock_chat_col = MagicMock()
    mock_chat_col.find_one = AsyncMock(
        return_value={"_id": chat_oid, "participants": [user_oid, peer_oid]}
    )

    update_result = MagicMock(acknowledged=True, matched_count=2, modified_count=2)
    mock_msg_col = MagicMock()
    mock_msg_col.update_many = AsyncMock(return_value=update_result)

    with (
        patch(
            "src.app.module.chat.chat_service.Chat.get_pymongo_collection",
            return_value=mock_chat_col,
        ),
        patch(
            "src.app.module.chat.chat_service.Message.get_pymongo_collection",
            return_value=mock_msg_col,
        ),
        patch(
            "src.app.module.chat.chat_service.sio.emit",
            new=AsyncMock(),
        ) as mock_emit,
    ):
        result = await ChatService.mark_chat_as_seen_by_user(
            str(user_oid), str(chat_oid)
        )

    assert result["chatId"] == str(chat_oid)
    assert result["seenBy"] == str(user_oid)
    assert result["modifiedCount"] == 2
    assert str(result["readAt"]).endswith("Z")

    filter_arg, update_arg = mock_msg_col.update_many.call_args[0]
    assert filter_arg["chatId"] == chat_oid
    assert filter_arg["receiver"] == user_oid
    assert isinstance(update_arg, list)
    assert update_arg[0]["$set"]["isRead"] is True
    assert update_arg[0]["$set"]["status"] == "read"

    assert mock_emit.await_count == 2
    emitted_payload = mock_emit.await_args_list[0][0][1]
    assert emitted_payload["chatId"] == str(chat_oid)
    assert emitted_payload["seenBy"] == str(user_oid)
    assert emitted_payload["modifiedCount"] == 2


@pytest.mark.asyncio
async def test_get_all_chats_hydrates_admin_without_last_message_and_normalizes() -> None:
    user_oid = ObjectId()
    admin_oid = ObjectId()
    chat_oid = ObjectId()
    user_payload = {
        "userId": str(user_oid),
        "authId": str(ObjectId()),
        "role": EnumUserRole.USER,
    }
    sample_chats = [
        {
            "_id": chat_oid,
            "participants": [{"_id": user_oid, "name": "Player"}],
            "participantIds": [user_oid, admin_oid],
            "unreadCount": 0,
            "lastMessage": None,
        }
    ]
    mock_chat_col = MagicMock()
    mock_chat_col.aggregate = AsyncMock(return_value=_make_cursor(sample_chats))

    mock_admin_cursor = MagicMock()
    mock_admin_cursor.to_list = AsyncMock(
        return_value=[{"_id": admin_oid, "name": "Admin", "isOnline": True}]
    )
    mock_admin_col = MagicMock()
    mock_admin_col.find = MagicMock(return_value=mock_admin_cursor)

    with (
        patch(
            "src.app.module.chat.chat_service.Chat.get_pymongo_collection",
            return_value=mock_chat_col,
        ),
        patch(
            "src.app.module.chat.chat_service.Admin.get_pymongo_collection",
            return_value=mock_admin_col,
        ),
        patch(
            "src.app.module.chat.chat_service.mark_messages_delivered_for_user",
            new=AsyncMock(return_value=0),
        ),
    ):
        result = await ChatService.get_all_chats(user_payload)  # type: ignore[arg-type]

    assert len(result) == 1
    assert "participantIds" not in result[0]
    assert len(result[0]["participants"]) == 2
    admin_part = next(p for p in result[0]["participants"] if p["_id"] == admin_oid)
    assert admin_part["isOnline"] is True
    assert "lastSeenAt" in admin_part


@pytest.mark.asyncio
async def test_presence_has_active_sockets_and_delivery_sync() -> None:
    from src.socket.presence_service import (
        has_active_sockets,
        mark_messages_delivered_for_user,
    )

    user_oid = ObjectId()
    sender_oid = ObjectId()
    chat_oid = ObjectId()

    with (
        patch(
            "src.socket.presence_service.sio.manager.get_participants",
            return_value=[("sid-1", "eio-1")],
        ),
        patch(
            "src.socket.presence_service.sio.manager.is_connected",
            return_value=True,
        ),
        patch(
            "src.socket.presence_service.get_redis_client",
            return_value=None,
        ),
    ):
        assert await has_active_sockets(str(user_oid)) is True
        assert await has_active_sockets(str(user_oid), exclude_sid="sid-1") is False

    mock_msg_col = MagicMock()
    mock_msg_col.aggregate = AsyncMock(
        return_value=_make_cursor([{"_id": {"chatId": chat_oid, "sender": sender_oid}}])
    )
    mock_msg_col.update_many = AsyncMock(return_value=MagicMock(modified_count=3))

    with (
        patch(
            "src.socket.presence_service.Message.get_pymongo_collection",
            return_value=mock_msg_col,
        ),
        patch(
            "src.socket.presence_service.sio.emit",
            new=AsyncMock(),
        ) as mock_emit,
    ):
        count = await mark_messages_delivered_for_user(user_oid)

    assert count == 3
    mock_emit.assert_awaited_once()
    args, kwargs = mock_emit.await_args
    assert args[0] == "messages-delivered"
    assert args[1]["chatId"] == str(chat_oid)
    assert args[1]["deliveredTo"] == str(user_oid)
    assert kwargs["room"] == str(sender_oid)


@pytest.mark.asyncio
async def test_normalize_legacy_message_doc_sets_status() -> None:
    from src.app.module.chat.chat_service import _normalize_message_doc

    legacy_read = _normalize_message_doc(
        {"_id": ObjectId(), "message": "Hi", "isRead": True}
    )
    assert legacy_read["status"] == "read"
    assert legacy_read["isRead"] is True

    legacy_unread = _normalize_message_doc(
        {"_id": ObjectId(), "message": "Yo", "isRead": False}
    )
    assert legacy_unread["status"] == "sent"
    assert legacy_unread["isRead"] is False
