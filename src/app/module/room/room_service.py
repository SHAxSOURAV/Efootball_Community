"""Service layer for 10-minute live eFootball Match Rooms."""

import json
from datetime import UTC, datetime, timedelta
from typing import Any

from bson import ObjectId
from pymongo import ReturnDocument

from src.app.module.post.post_service import (
    _get_blocked_author_oids,
    _oid,
    _parse_limit,
    _resolve_author_summary,
)
from src.app.module.room.room_model import MatchRoom, RoomCopy
from src.app.module.user.author_sync_service import hydrate_posts_authors
from src.app.module.user.user_social_model import UserFollow
from src.connection.connect_redis import get_redis_client
from src.connection.socket_server import sio
from src.error.api_error import ApiError
from src.types.auth_types import AuthUserPayload
from src.util.base_document import utcnow
from src.util.cache_helpers import add_ttl_jitter
from src.util.enum import EnumNotificationType, EnumSocketEvent, EnumUserRole
from src.util.fire_and_forget import fire_and_forget
from src.util.http_status import status
from src.util.logger import error_logger
from src.util.post_notification import (
    post_notification_batch,
    resolve_profile_user_ids,
)
from src.util.serialize import serialize

ROOM_TTL_MINUTES = 10
ROOM_CACHE_KEY = "cache:rooms:active"
ROOM_CACHE_TTL_SECONDS = 30
APP_USERS_SOCKET_ROOM = "app_users"


def _parse_iso_utc(raw: Any) -> datetime | None:
    if isinstance(raw, datetime):
        return raw.replace(tzinfo=UTC) if raw.tzinfo is None else raw.astimezone(UTC)
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        dt = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
        return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)
    except ValueError:
        return None


def _serialize_room(doc: dict[str, Any]) -> dict[str, Any]:
    raw_author = doc.get("author") or {}
    author = raw_author.model_dump() if hasattr(raw_author, "model_dump") else raw_author
    return serialize(
        {
            "_id": doc["_id"],
            "authorId": doc["authorId"],
            "author": {
                "authId": author.get("authId", ""),
                "userId": author.get("userId", ""),
                "name": author.get("name", "Player"),
                "profile_image": author.get("profile_image"),
                "playStyle": author.get("playStyle"),
                "favoriteFormation": author.get("favoriteFormation"),
            },
            "roomId": doc.get("roomId", ""),
            "roomType": doc.get("roomType", "1v1"),
            "playType": doc.get("playType", "standard"),
            "copyCount": int(doc.get("copyCount") or 0),
            "expiresAt": doc.get("expiresAt"),
            "createdAt": doc.get("createdAt"),
            "updatedAt": doc.get("updatedAt"),
        }
    )


async def _invalidate_active_rooms_cache() -> None:
    client = get_redis_client()
    if client is None:
        return
    try:
        await client.unlink(ROOM_CACHE_KEY)
    except Exception as exc:
        error_logger.error(f"Room cache unlink error: {exc}")


async def _emit_room_event(event: str, payload: dict[str, Any]) -> None:
    try:
        await sio.emit(event, serialize(payload), to=APP_USERS_SOCKET_ROOM)
    except Exception as exc:
        error_logger.error(f"Socket emit failed for {event}: {exc}")


async def _notify_room_followers(
    creator_auth_oid: ObjectId,
    creator_name: str,
    creator_user_id: str,
    room_payload: dict[str, Any],
) -> None:
    """Sends Live Room alert/push exclusively to users following the room creator."""
    try:
        follower_docs = (
            await UserFollow.get_pymongo_collection()
            .find(
                {"followingAuthId": creator_auth_oid},
                {"followerAuthId": 1},
            )
            .to_list(length=5000)
        )
        if not follower_docs:
            return

        blocked_oids = await _get_blocked_author_oids(str(creator_auth_oid))
        follower_auth_ids = [
            str(d["followerAuthId"])
            for d in follower_docs
            if d.get("followerAuthId") and d["followerAuthId"] not in blocked_oids
        ]
        if not follower_auth_ids:
            return

        id_map = await resolve_profile_user_ids(follower_auth_ids)
        recipient_user_ids = list(id_map.values())
        if not recipient_user_ids:
            return

        play_label = (
            "Golden Goal"
            if room_payload.get("playType") == "golden_goal"
            else "Standard"
        )
        room_type_label = str(room_payload.get("roomType") or "1v1").upper()
        await post_notification_batch(
            recipient_user_ids=recipient_user_ids,
            title=f"{creator_name} shared a Live Room",
            message=f"{room_type_label} · {play_label} · Room ID: {room_payload.get('roomId', '')}",
            sender_id=creator_user_id,
            notification_type=EnumNotificationType.ROOM,
            data={
                "type": "room",
                "roomDocId": str(room_payload.get("_id", "")),
                "roomId": str(room_payload.get("roomId", "")),
                "roomType": room_payload.get("roomType", "1v1"),
                "playType": room_payload.get("playType", "standard"),
                "authorAuthId": str(creator_auth_oid),
            },
        )
    except Exception as exc:
        error_logger.error(f"Room follower notification error: {exc}")


async def create_room(
    user_data: AuthUserPayload, payload: dict[str, Any]
) -> dict[str, Any]:
    """Creates a 10-minute room, replacing any previous active room by the same creator."""
    now = utcnow()
    expires_at = now + timedelta(minutes=ROOM_TTL_MINUTES)
    author_summary = await _resolve_author_summary(user_data)
    author_oid = ObjectId(str(author_summary.authId))

    room_col = MatchRoom.get_pymongo_collection()
    copy_col = RoomCopy.get_pymongo_collection()

    # 1. Soft-delete any previous active room created by this user (max 1 active room/user)
    old_rooms = await room_col.find(
        {
            "authorId": author_oid,
            "isDeleted": {"$ne": True},
            "expiresAt": {"$gt": now},
        },
        {"_id": 1},
    ).to_list(length=20)
    old_oids = [doc["_id"] for doc in old_rooms]

    if old_oids:
        await room_col.update_many(
            {"_id": {"$in": old_oids}},
            {"$set": {"isDeleted": True, "deletedAt": now, "updatedAt": now}},
        )
        await copy_col.delete_many({"roomDocId": {"$in": old_oids}})

    # 2. Prevent another player from holding an active room with the same Room ID
    duplicate = await room_col.find_one(
        {
            "roomId": payload["roomId"],
            "isDeleted": {"$ne": True},
            "expiresAt": {"$gt": now},
        },
        {"_id": 1},
    )
    if duplicate:
        raise ApiError(
            status.CONFLICT,
            "This Room ID is already shared and active right now",
        )

    room = MatchRoom(
        authorId=author_summary.authId,
        author=author_summary,
        roomId=payload["roomId"],
        roomType=payload["roomType"],
        playType=payload["playType"],
        copyCount=0,
        expiresAt=expires_at,
        createdAt=now,
        updatedAt=now,
    )
    await room.insert()

    await _invalidate_active_rooms_cache()

    res = _serialize_room(room.model_dump(by_alias=True))
    res["isCopiedByMe"] = False

    for old_oid in old_oids:
        fire_and_forget(
            _emit_room_event(EnumSocketEvent.ROOM_DELETED, {"_id": str(old_oid)})
        )
    fire_and_forget(_emit_room_event(EnumSocketEvent.ROOM_CREATED, res))
    fire_and_forget(
        _notify_room_followers(
            author_oid,
            author_summary.name,
            str(author_summary.userId),
            res,
        )
    )
    return res


async def get_active_rooms(
    query_params: dict[str, Any],
    viewer: AuthUserPayload | None = None,
) -> dict[str, Any]:
    """Returns non-deleted rooms from the last 10 minutes in latest-first order."""
    limit = _parse_limit(query_params.get("limit"), default=50, max_limit=50)
    now = utcnow()
    viewer_auth_id = str(viewer["authId"]) if viewer else ""

    raw_rooms: list[dict[str, Any]] | None = None
    client = get_redis_client()
    if client is not None:
        try:
            cached = await client.get(ROOM_CACHE_KEY)
            if cached:
                parsed = json.loads(cached)
                if isinstance(parsed, list):
                    raw_rooms = parsed
        except Exception as exc:
            error_logger.error(f"Room cache read error: {exc}")

    if raw_rooms is None:
        docs = (
            await MatchRoom.get_pymongo_collection()
            .find(
                {
                    "isDeleted": {"$ne": True},
                    "expiresAt": {"$gt": now},
                }
            )
            .sort([("_id", -1)])
            .limit(50)
            .to_list(length=50)
        )
        raw_rooms = [_serialize_room(d) for d in docs]
        if client is not None:
            try:
                await client.set(
                    ROOM_CACHE_KEY,
                    json.dumps(raw_rooms),
                    ex=max(1, add_ttl_jitter(ROOM_CACHE_TTL_SECONDS)),
                )
            except Exception as exc:
                error_logger.error(f"Room cache write error: {exc}")

    blocked_oids = await _get_blocked_author_oids(viewer_auth_id)
    blocked_ids = {str(oid) for oid in blocked_oids}

    active_items: list[dict[str, Any]] = []
    for item in raw_rooms:
        exp = _parse_iso_utc(item.get("expiresAt"))
        if exp is None or exp <= now:
            continue
        if str(item.get("authorId", "")) in blocked_ids:
            continue
        active_items.append(dict(item))
        if len(active_items) >= limit:
            break

    await hydrate_posts_authors(active_items)

    copied_room_id: str | None = None
    if viewer_auth_id and active_items:
        copy_doc = await RoomCopy.get_pymongo_collection().find_one(
            {
                "userAuthId": _oid(viewer_auth_id),
                "expiresAt": {"$gt": now},
            },
            {"roomDocId": 1},
        )
        if copy_doc and copy_doc.get("roomDocId"):
            copied_room_id = str(copy_doc["roomDocId"])

    for item in active_items:
        item["isCopiedByMe"] = bool(copied_room_id and item["_id"] == copied_room_id)

    return {
        "data": active_items,
        "meta": {
            "total": len(active_items),
            "limit": limit,
            "ttlMinutes": ROOM_TTL_MINUTES,
        },
    }


async def copy_room(
    user_data: AuthUserPayload, room_doc_id: str
) -> dict[str, Any]:
    """Marks a room as copied by the user, moving any prior copy from another room."""
    target_oid = _oid(room_doc_id)
    user_oid = _oid(user_data["authId"])
    now = utcnow()

    room_col = MatchRoom.get_pymongo_collection()
    copy_col = RoomCopy.get_pymongo_collection()

    target = await room_col.find_one(
        {
            "_id": target_oid,
            "isDeleted": {"$ne": True},
            "expiresAt": {"$gt": now},
        },
        {"_id": 1, "copyCount": 1, "expiresAt": 1},
    )
    if not target:
        raise ApiError(status.NOT_FOUND, "Room not found or has expired")

    prev_copy = await copy_col.find_one_and_update(
        {"userAuthId": user_oid},
        {
            "$set": {
                "roomDocId": target_oid,
                "expiresAt": target["expiresAt"],
                "updatedAt": now,
            },
            "$setOnInsert": {
                "userAuthId": user_oid,
                "createdAt": now,
                "isDeleted": False,
                "deletedAt": None,
            },
        },
        upsert=True,
        return_document=ReturnDocument.BEFORE,
    )

    if prev_copy is not None and prev_copy.get("roomDocId") == target_oid:
        prev_exp = _parse_iso_utc(prev_copy.get("expiresAt"))
        if prev_exp is not None and prev_exp > now:
            return {
                "_id": str(target_oid),
                "copyCount": int(target.get("copyCount") or 0),
                "isCopiedByMe": True,
            }

    if prev_copy is not None and prev_copy.get("roomDocId") != target_oid:
        prev_room_oid = prev_copy.get("roomDocId")
        prev_exp = _parse_iso_utc(prev_copy.get("expiresAt"))
        if prev_room_oid and prev_exp is not None and prev_exp > now:
            prev_updated = await room_col.find_one_and_update(
                {
                    "_id": prev_room_oid,
                    "isDeleted": {"$ne": True},
                    "expiresAt": {"$gt": now},
                    "copyCount": {"$gt": 0},
                },
                {"$inc": {"copyCount": -1}, "$set": {"updatedAt": now}},
                return_document=ReturnDocument.AFTER,
                projection={"_id": 1, "copyCount": 1},
            )
            if prev_updated:
                fire_and_forget(
                    _emit_room_event(
                        EnumSocketEvent.ROOM_COPIED,
                        {
                            "_id": str(prev_room_oid),
                            "copyCount": int(prev_updated.get("copyCount") or 0),
                        },
                    )
                )

    updated_target = await room_col.find_one_and_update(
        {
            "_id": target_oid,
            "isDeleted": {"$ne": True},
            "expiresAt": {"$gt": now},
        },
        {"$inc": {"copyCount": 1}, "$set": {"updatedAt": now}},
        return_document=ReturnDocument.AFTER,
        projection={"_id": 1, "copyCount": 1},
    )
    if not updated_target:
        raise ApiError(status.NOT_FOUND, "Room not found or has expired")

    new_count = int(updated_target.get("copyCount") or 0)
    await _invalidate_active_rooms_cache()
    fire_and_forget(
        _emit_room_event(
            EnumSocketEvent.ROOM_COPIED,
            {"_id": str(target_oid), "copyCount": new_count},
        )
    )

    return {
        "_id": str(target_oid),
        "copyCount": new_count,
        "isCopiedByMe": True,
    }


async def delete_room(user_data: AuthUserPayload, room_doc_id: str) -> None:
    """Soft-deletes a room if requested by its creator (or an admin)."""
    room_oid = _oid(room_doc_id)
    now = utcnow()
    room_col = MatchRoom.get_pymongo_collection()

    existing = await room_col.find_one(
        {"_id": room_oid, "isDeleted": {"$ne": True}},
        {"_id": 1, "authorId": 1},
    )
    if not existing:
        raise ApiError(status.NOT_FOUND, "Room not found")

    role = user_data.get("role", EnumUserRole.USER)
    is_owner = str(existing["authorId"]) == str(user_data["authId"])
    is_moderator = role in (EnumUserRole.ADMIN, EnumUserRole.SUPER_ADMIN)
    if not is_owner and not is_moderator:
        raise ApiError(status.FORBIDDEN, "You can only delete your own room")

    await room_col.update_one(
        {"_id": room_oid},
        {"$set": {"isDeleted": True, "deletedAt": now, "updatedAt": now}},
    )
    await RoomCopy.get_pymongo_collection().delete_many({"roomDocId": room_oid})
    await _invalidate_active_rooms_cache()

    fire_and_forget(
        _emit_room_event(EnumSocketEvent.ROOM_DELETED, {"_id": str(room_oid)})
    )


class RoomService:
    create_room = staticmethod(create_room)
    get_active_rooms = staticmethod(get_active_rooms)
    copy_room = staticmethod(copy_room)
    delete_room = staticmethod(delete_room)
