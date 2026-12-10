import asyncio
import json
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from beanie import PydanticObjectId
from bson import ObjectId
from httpx import AsyncClient
from pydantic import ValidationError

from src.app.module.post.post_model import PostAuthorSummary
from src.app.module.room.room_service import (
    RoomService,
)
from src.app.module.room.room_validation import CreateRoom
from src.error.api_error import ApiError
from src.util.enum import EnumSocketEvent, EnumUserRole


def _make_cursor(rows: list[dict]) -> MagicMock:
    cursor = MagicMock()
    cursor.sort = MagicMock(return_value=cursor)
    cursor.limit = MagicMock(return_value=cursor)
    cursor.to_list = AsyncMock(return_value=rows)
    return cursor


def test_create_room_validation_digits_and_enums() -> None:
    parsed = CreateRoom.model_validate(
        {
            "body": {
                "roomId": "0452 8190",
                "roomType": "1v1",
                "playType": "Golden Goal",
            }
        }
    )
    assert parsed.body.roomId == "04528190"
    assert parsed.body.roomType == "1v1"
    assert parsed.body.playType == "golden_goal"

    parsed_max = CreateRoom.model_validate(
        {
            "body": {
                "roomId": "1234567890123456",
                "roomType": "3V3",
                "playType": "STANDARD",
            }
        }
    )
    assert parsed_max.body.roomId == "1234567890123456"
    assert parsed_max.body.roomType == "3v3"
    assert parsed_max.body.playType == "standard"

    with pytest.raises(ValidationError):
        CreateRoom.model_validate(
            {
                "body": {
                    "roomId": "1234abcd",
                    "roomType": "1v1",
                    "playType": "standard",
                }
            }
        )

    with pytest.raises(ValidationError):
        CreateRoom.model_validate(
            {
                "body": {
                    "roomId": "12345678901234567",
                    "roomType": "1v1",
                    "playType": "standard",
                }
            }
        )

    with pytest.raises(ValidationError):
        CreateRoom.model_validate(
            {
                "body": {
                    "roomId": "12345678",
                    "roomType": "2v2",
                    "playType": "standard",
                }
            }
        )


@pytest.mark.asyncio
async def test_create_room_replaces_previous_active_room_and_emits_events() -> None:
    auth_oid = ObjectId()
    user_oid = ObjectId()
    old_room_oid = ObjectId()
    user_payload = {
        "authId": str(auth_oid),
        "userId": str(user_oid),
        "role": EnumUserRole.USER,
    }
    author_summary = PostAuthorSummary(
        authId=PydanticObjectId(auth_oid),
        userId=PydanticObjectId(user_oid),
        name="Striker",
        profile_image=None,
    )

    mock_room_col = MagicMock()
    mock_room_col.find = MagicMock(return_value=_make_cursor([{"_id": old_room_oid}]))
    mock_room_col.update_many = AsyncMock()
    mock_room_col.find_one = AsyncMock(return_value=None)

    mock_copy_col = MagicMock()
    mock_copy_col.delete_many = AsyncMock()

    emitted: list[tuple[str, dict]] = []
    bg_tasks: list[asyncio.Task] = []

    async def fake_emit(event: str, payload: dict) -> None:
        emitted.append((event, payload))

    def fake_fire_and_forget(coro) -> None:
        bg_tasks.append(asyncio.create_task(coro))

    class FakeMatchRoom:
        def __init__(self, **kwargs) -> None:
            self._data = {"_id": ObjectId(), **kwargs}

        async def insert(self) -> None:
            return None

        def model_dump(self, by_alias: bool = True) -> dict:
            out = dict(self._data)
            if hasattr(out.get("author"), "model_dump"):
                out["author"] = out["author"].model_dump()
            return out

    FakeMatchRoom.get_pymongo_collection = staticmethod(lambda: mock_room_col)

    with (
        patch(
            "src.app.module.room.room_service._resolve_author_summary",
            new=AsyncMock(return_value=author_summary),
        ),
        patch(
            "src.app.module.room.room_service.MatchRoom",
            FakeMatchRoom,
        ),
        patch(
            "src.app.module.room.room_service.RoomCopy.get_pymongo_collection",
            return_value=mock_copy_col,
        ),
        patch(
            "src.app.module.room.room_service._invalidate_active_rooms_cache",
            new=AsyncMock(),
        ) as mock_invalidate,
        patch(
            "src.app.module.room.room_service._emit_room_event",
            side_effect=fake_emit,
        ),
        patch(
            "src.app.module.room.room_service._notify_room_followers",
            new=AsyncMock(),
        ),
        patch(
            "src.app.module.room.room_service.fire_and_forget",
            side_effect=fake_fire_and_forget,
        ),
    ):
        created = await RoomService.create_room(
            user_payload,  # type: ignore[arg-type]
            {"roomId": "04528190", "roomType": "1v1", "playType": "golden_goal"},
        )
        await asyncio.gather(*bg_tasks)

    mock_room_col.update_many.assert_awaited_once()
    mock_copy_col.delete_many.assert_awaited_once_with(
        {"roomDocId": {"$in": [old_room_oid]}}
    )
    mock_invalidate.assert_awaited_once()
    assert created["roomId"] == "04528190"
    assert created["roomType"] == "1v1"
    assert created["playType"] == "golden_goal"
    assert created["copyCount"] == 0
    assert created["isCopiedByMe"] is False
    assert emitted[0] == (EnumSocketEvent.ROOM_DELETED, {"_id": str(old_room_oid)})
    assert emitted[1][0] == EnumSocketEvent.ROOM_CREATED
    assert emitted[1][1]["roomId"] == "04528190"


@pytest.mark.asyncio
async def test_copy_room_unique_and_switches_count_between_rooms() -> None:
    user_oid = ObjectId()
    room_a_oid = ObjectId()
    room_b_oid = ObjectId()
    user_payload = {"authId": str(user_oid), "userId": str(ObjectId()), "role": EnumUserRole.USER}
    future_exp = datetime.now(UTC) + timedelta(minutes=8)

    mock_room_col = MagicMock()
    mock_copy_col = MagicMock()

    # 1. User taps Copy on Room A again -> already copied Room A, no increment
    mock_room_col.find_one = AsyncMock(
        return_value={"_id": room_a_oid, "copyCount": 1, "expiresAt": future_exp}
    )
    mock_copy_col.find_one_and_update = AsyncMock(
        return_value={"roomDocId": room_a_oid, "expiresAt": future_exp}
    )

    with (
        patch(
            "src.app.module.room.room_service.MatchRoom.get_pymongo_collection",
            return_value=mock_room_col,
        ),
        patch(
            "src.app.module.room.room_service.RoomCopy.get_pymongo_collection",
            return_value=mock_copy_col,
        ),
    ):
        same_res = await RoomService.copy_room(user_payload, str(room_a_oid))  # type: ignore[arg-type]

    assert same_res == {"_id": str(room_a_oid), "copyCount": 1, "isCopiedByMe": True}
    mock_room_col.find_one_and_update.assert_not_called()

    # 2. User now copies Room B -> decrements Room A (1->0) and increments Room B (0->1)
    mock_room_col.find_one = AsyncMock(
        return_value={"_id": room_b_oid, "copyCount": 0, "expiresAt": future_exp}
    )
    mock_copy_col.find_one_and_update = AsyncMock(
        return_value={"roomDocId": room_a_oid, "expiresAt": future_exp}
    )
    mock_room_col.find_one_and_update = AsyncMock(
        side_effect=[
            {"_id": room_a_oid, "copyCount": 0},
            {"_id": room_b_oid, "copyCount": 1},
        ]
    )
    emitted: list[tuple[str, dict]] = []
    bg_tasks: list[asyncio.Task] = []

    async def fake_emit(event: str, payload: dict) -> None:
        emitted.append((event, payload))

    with (
        patch(
            "src.app.module.room.room_service.MatchRoom.get_pymongo_collection",
            return_value=mock_room_col,
        ),
        patch(
            "src.app.module.room.room_service.RoomCopy.get_pymongo_collection",
            return_value=mock_copy_col,
        ),
        patch(
            "src.app.module.room.room_service._invalidate_active_rooms_cache",
            new=AsyncMock(),
        ),
        patch(
            "src.app.module.room.room_service._emit_room_event",
            side_effect=fake_emit,
        ),
        patch(
            "src.app.module.room.room_service._notify_room_followers",
            new=AsyncMock(),
        ),
        patch(
            "src.app.module.room.room_service.fire_and_forget",
            side_effect=lambda c: bg_tasks.append(asyncio.create_task(c)),
        ),
    ):
        switch_res = await RoomService.copy_room(user_payload, str(room_b_oid))  # type: ignore[arg-type]
        await asyncio.gather(*bg_tasks)

    assert switch_res == {"_id": str(room_b_oid), "copyCount": 1, "isCopiedByMe": True}
    assert emitted == [
        (EnumSocketEvent.ROOM_COPIED, {"_id": str(room_a_oid), "copyCount": 0}),
        (EnumSocketEvent.ROOM_COPIED, {"_id": str(room_b_oid), "copyCount": 1}),
    ]


@pytest.mark.asyncio
async def test_get_active_rooms_filters_expired_and_blocked_and_marks_copied() -> None:
    viewer_oid = ObjectId()
    blocked_oid = ObjectId()
    active_oid = ObjectId()
    expired_oid = ObjectId()
    now = datetime.now(UTC)

    cached_rooms = [
        {
            "_id": str(active_oid),
            "authorId": str(ObjectId()),
            "author": {"authId": str(ObjectId()), "name": "ActiveHost"},
            "roomId": "99887766",
            "roomType": "3v3",
            "playType": "standard",
            "copyCount": 2,
            "expiresAt": (now + timedelta(minutes=5)).isoformat().replace("+00:00", "Z"),
            "createdAt": now.isoformat().replace("+00:00", "Z"),
        },
        {
            "_id": str(ObjectId()),
            "authorId": str(blocked_oid),
            "author": {"authId": str(blocked_oid), "name": "BlockedHost"},
            "roomId": "11112222",
            "roomType": "1v1",
            "playType": "golden_goal",
            "copyCount": 0,
            "expiresAt": (now + timedelta(minutes=5)).isoformat().replace("+00:00", "Z"),
            "createdAt": now.isoformat().replace("+00:00", "Z"),
        },
        {
            "_id": str(expired_oid),
            "authorId": str(ObjectId()),
            "author": {"authId": str(ObjectId()), "name": "OldHost"},
            "roomId": "00001111",
            "roomType": "1v1",
            "playType": "standard",
            "copyCount": 1,
            "expiresAt": (now - timedelta(seconds=10)).isoformat().replace("+00:00", "Z"),
            "createdAt": (now - timedelta(minutes=11)).isoformat().replace("+00:00", "Z"),
        },
    ]

    mock_redis = MagicMock()
    mock_redis.get = AsyncMock(return_value=json.dumps(cached_rooms))

    mock_copy_col = MagicMock()
    mock_copy_col.find_one = AsyncMock(return_value={"roomDocId": active_oid})

    with (
        patch(
            "src.app.module.room.room_service.get_redis_client",
            return_value=mock_redis,
        ),
        patch(
            "src.app.module.room.room_service._get_blocked_author_oids",
            new=AsyncMock(return_value={blocked_oid}),
        ),
        patch(
            "src.app.module.room.room_service.hydrate_posts_authors",
            new=AsyncMock(),
        ),
        patch(
            "src.app.module.room.room_service.RoomCopy.get_pymongo_collection",
            return_value=mock_copy_col,
        ),
    ):
        res = await RoomService.get_active_rooms(
            {}, viewer={"authId": str(viewer_oid), "role": EnumUserRole.USER}  # type: ignore[arg-type]
        )

    assert len(res["data"]) == 1
    assert res["data"][0]["_id"] == str(active_oid)
    assert res["data"][0]["isCopiedByMe"] is True


@pytest.mark.asyncio
async def test_delete_room_enforces_creator_ownership() -> None:
    room_oid = ObjectId()
    owner_oid = ObjectId()
    other_oid = ObjectId()

    mock_room_col = MagicMock()
    mock_room_col.find_one = AsyncMock(
        return_value={"_id": room_oid, "authorId": owner_oid}
    )

    with patch(
        "src.app.module.room.room_service.MatchRoom.get_pymongo_collection",
        return_value=mock_room_col,
    ):
        with pytest.raises(ApiError) as exc_info:
            await RoomService.delete_room(
                {"authId": str(other_oid), "role": EnumUserRole.USER},  # type: ignore[arg-type]
                str(room_oid),
            )
        assert exc_info.value.status_code == 403


@pytest.mark.asyncio
async def test_room_endpoints_require_auth(async_client: AsyncClient) -> None:
    resp_get = await async_client.get("/api/v1/room")
    resp_post = await async_client.post(
        "/api/v1/room",
        json={"roomId": "12345678", "roomType": "1v1", "playType": "standard"},
    )
    assert resp_get.status_code == 401
    assert resp_post.status_code == 401
