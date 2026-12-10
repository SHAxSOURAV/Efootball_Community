"""Real-time Multi-SID Presence & Offline-to-Delivered Sync Service."""

import asyncio
import time
from typing import Any

from bson import ObjectId
from socketio.async_pubsub_manager import AsyncPubSubManager

from src.app.module.admin.admin_model import Admin
from src.app.module.chat.chat_model import Chat
from src.app.module.chat.message_model import Message
from src.app.module.user.user_model import User
from src.connection.connect_redis import get_redis_client
from src.connection.socket_server import sio
from src.util.base_document import utcnow
from src.util.enum import EnumSocketEvent, EnumUserRole
from src.util.fire_and_forget import fire_and_forget
from src.util.logger import error_logger
from src.util.serialize import serialize

PRESENCE_SIDS_PREFIX = "presence:sids:"
PRESENCE_SID_TTL_SECONDS = 75

_presence_locks: dict[str, asyncio.Lock] = {}


def _get_presence_lock(user_id: str) -> asyncio.Lock:
    lock = _presence_locks.get(user_id)
    if lock is None:
        lock = asyncio.Lock()
        _presence_locks[user_id] = lock
    return lock


def _oid(value: Any) -> ObjectId | None:
    try:
        return ObjectId(str(value))
    except Exception:
        return None


def _is_pubsub_manager() -> bool:
    return isinstance(sio.manager, AsyncPubSubManager)


def _local_active_sids(user_id: str, *, exclude_sid: str | None = None) -> set[str]:
    active: set[str] = set()
    try:
        participants = sio.manager.get_participants("/", user_id)
        for p_sid, _ in participants:
            sid_str = str(p_sid)
            if sid_str == (exclude_sid or ""):
                continue
            if sio.manager.is_connected(sid_str, "/"):
                active.add(sid_str)
    except Exception:
        pass
    return active


async def _upsert_redis_sid(user_id: str, sid: str) -> None:
    client = get_redis_client()
    if client is None:
        return
    now_ts = time.time()
    key = f"{PRESENCE_SIDS_PREFIX}{user_id}"
    try:
        async with client.pipeline(transaction=False) as pipe:
            pipe.zremrangebyscore(key, "-inf", now_ts)
            pipe.zadd(key, {sid: now_ts + PRESENCE_SID_TTL_SECONDS})
            pipe.expire(key, PRESENCE_SID_TTL_SECONDS + 15)
            await pipe.execute()
    except Exception as exc:
        error_logger.error(f"Presence zadd error for {user_id}: {exc}")


async def _remove_redis_sid(user_id: str, sid: str) -> None:
    client = get_redis_client()
    if client is None:
        return
    now_ts = time.time()
    key = f"{PRESENCE_SIDS_PREFIX}{user_id}"
    try:
        async with client.pipeline(transaction=False) as pipe:
            pipe.zrem(key, sid)
            pipe.zremrangebyscore(key, "-inf", now_ts)
            await pipe.execute()
    except Exception as exc:
        error_logger.error(f"Presence zrem error for {user_id}: {exc}")


async def resolve_socket_profile(
    user_id: str, role: str | None = None
) -> tuple[Any, dict[str, Any] | None]:
    """Resolves a socket user from User or Admin collection without heavy hydration."""
    oid = _oid(user_id)
    if oid is None:
        return User.get_pymongo_collection(), None

    proj = {"_id": 1, "authId": 1, "name": 1, "isOnline": 1, "lastSeenAt": 1}
    if role in (EnumUserRole.ADMIN, EnumUserRole.SUPER_ADMIN):
        col = Admin.get_pymongo_collection()
        return col, await col.find_one({"_id": oid}, proj)

    user_col = User.get_pymongo_collection()
    doc = await user_col.find_one({"_id": oid}, proj)
    if doc is not None:
        return user_col, doc

    admin_col = Admin.get_pymongo_collection()
    admin_doc = await admin_col.find_one({"_id": oid}, proj)
    if admin_doc is not None:
        return admin_col, admin_doc
    return user_col, None


async def has_active_sockets(user_id: str, *, exclude_sid: str | None = None) -> bool:
    """Checks whether a user currently has any live Socket.IO session."""
    local_sids = _local_active_sids(user_id, exclude_sid=exclude_sid)
    if local_sids:
        return True

    # Single-instance AsyncManager holds the authoritative socket table in memory;
    # purge any stale Redis SIDs left behind by silent drops or restarts.
    client = get_redis_client()
    if not _is_pubsub_manager():
        if client is not None and not exclude_sid:
            try:
                await client.unlink(f"{PRESENCE_SIDS_PREFIX}{user_id}")
            except Exception:
                pass
        return False

    if client is not None:
        key = f"{PRESENCE_SIDS_PREFIX}{user_id}"
        now_ts = time.time()
        try:
            async with client.pipeline(transaction=False) as pipe:
                pipe.zremrangebyscore(key, "-inf", now_ts)
                pipe.zrange(key, 0, -1)
                results = await pipe.execute()
            members = results[1] or []
            active = {str(m) for m in members if str(m) != (exclude_sid or "")}
            if active:
                return True
        except Exception as exc:
            error_logger.error(f"Presence zrange error for {user_id}: {exc}")

    return False


async def _get_chat_peer_ids(user_oid: ObjectId) -> list[str]:
    chats = (
        await Chat.get_pymongo_collection()
        .find({"participants": user_oid}, {"participants": 1})
        .to_list(length=500)
    )
    peers: set[str] = set()
    me = str(user_oid)
    for chat in chats:
        for pid in chat.get("participants") or []:
            spid = str(pid)
            if spid and spid != me:
                peers.add(spid)
    return list(peers)


async def _broadcast_presence_to_peers(
    user_oid: ObjectId,
    *,
    auth_id: str | None = None,
    is_online: bool,
    last_seen_iso: str | None,
) -> None:
    try:
        peer_ids = await _get_chat_peer_ids(user_oid)
        payload: dict[str, Any] = {
            "userId": str(user_oid),
            "isOnline": is_online,
            "lastSeenAt": last_seen_iso,
        }
        if auth_id:
            payload["authId"] = auth_id
        await asyncio.gather(
            *(
                sio.emit(EnumSocketEvent.PRESENCE_UPDATE, payload, room=pid)
                for pid in [*peer_ids, str(user_oid)]
            )
        )
    except Exception as exc:
        error_logger.error(f"Presence broadcast error for {user_oid}: {exc}")


async def mark_messages_delivered_for_user(
    receiver_oid: ObjectId, *, chat_oid: ObjectId | None = None
) -> int:
    """Marks pending 'sent' messages addressed to receiver_oid as 'delivered'."""
    receiver_id = str(receiver_oid)
    match_filter: dict[str, Any] = {
        "receiver": receiver_oid,
        "$or": [
            {"status": "sent"},
            {"status": {"$exists": False}, "isRead": {"$ne": True}},
        ],
    }
    if chat_oid is not None:
        match_filter["chatId"] = chat_oid

    try:
        msg_col = Message.get_pymongo_collection()
        cursor = await msg_col.aggregate(
            [
                {"$match": match_filter},
                {
                    "$group": {
                        "_id": {"chatId": "$chatId", "sender": "$sender"},
                    }
                },
            ]
        )
        pairs = await cursor.to_list(length=500)
        if not pairs:
            return 0

        now = utcnow()
        result = await msg_col.update_many(
            match_filter,
            {
                "$set": {
                    "status": "delivered",
                    "deliveredAt": now,
                    "updatedAt": now,
                }
            },
        )
        if result.modified_count > 0:
            delivered_iso = str(serialize(now))
            await asyncio.gather(
                *(
                    sio.emit(
                        EnumSocketEvent.MESSAGES_DELIVERED,
                        {
                            "chatId": str(row["_id"]["chatId"]),
                            "deliveredTo": receiver_id,
                            "deliveredAt": delivered_iso,
                        },
                        room=str(row["_id"]["sender"]),
                    )
                    for row in pairs
                )
            )
        return int(result.modified_count)
    except Exception as exc:
        error_logger.error(f"Auto-deliver error for {receiver_id}: {exc}")
        return 0


async def deliver_pending_messages_for_user(receiver_id: str) -> None:
    """Marks all 'sent' messages for a newly-online receiver as 'delivered'."""
    receiver_oid = _oid(receiver_id)
    if receiver_oid is None:
        return
    await mark_messages_delivered_for_user(receiver_oid)


async def handle_socket_connect_presence(
    sid: str, user_id: str, role: str | None = None
) -> None:
    user_oid = _oid(user_id)
    if user_oid is None:
        return

    async with _get_presence_lock(user_id):
        await _upsert_redis_sid(user_id, sid)
        col, doc = await resolve_socket_profile(user_id, role)
        now = utcnow()
        await col.update_one(
            {"_id": user_oid},
            {"$set": {"isOnline": True, "updatedAt": now}},
        )

    auth_id = str(doc["authId"]) if doc and doc.get("authId") else None
    fire_and_forget(
        _broadcast_presence_to_peers(
            user_oid, auth_id=auth_id, is_online=True, last_seen_iso=None
        )
    )
    fire_and_forget(deliver_pending_messages_for_user(user_id))


async def handle_socket_disconnect_presence(
    sid: str, user_id: str, role: str | None = None
) -> None:
    user_oid = _oid(user_id)
    if user_oid is None:
        return

    async with _get_presence_lock(user_id):
        await _remove_redis_sid(user_id, sid)

        if await has_active_sockets(user_id, exclude_sid=sid):
            return

        col, doc = await resolve_socket_profile(user_id, role)
        # Re-check after DB call in case a new socket reconnected concurrently
        if await has_active_sockets(user_id, exclude_sid=sid):
            return

        now = utcnow()
        await col.update_one(
            {"_id": user_oid},
            {"$set": {"isOnline": False, "lastSeenAt": now, "updatedAt": now}},
        )

    auth_id = str(doc["authId"]) if doc and doc.get("authId") else None
    fire_and_forget(
        _broadcast_presence_to_peers(
            user_oid,
            auth_id=auth_id,
            is_online=False,
            last_seen_iso=str(serialize(now)),
        )
    )


async def refresh_presence_heartbeat(
    sid: str, user_id: str, role: str | None = None
) -> None:
    user_oid = _oid(user_id)
    if user_oid is None:
        return

    await _upsert_redis_sid(user_id, sid)
    col, doc = await resolve_socket_profile(user_id, role)
    if doc is not None and not doc.get("isOnline"):
        now = utcnow()
        await col.update_one(
            {"_id": user_oid},
            {"$set": {"isOnline": True, "updatedAt": now}},
        )
        auth_id = str(doc["authId"]) if doc.get("authId") else None
        fire_and_forget(
            _broadcast_presence_to_peers(
                user_oid, auth_id=auth_id, is_online=True, last_seen_iso=None
            )
        )


async def reset_stale_presence_on_startup() -> None:
    """Clears stale isOnline=True flags & Redis SID sets left over from a crash/restart."""
    now = utcnow()
    try:
        await asyncio.gather(
            User.get_pymongo_collection().update_many(
                {"isOnline": True},
                {"$set": {"isOnline": False, "lastSeenAt": now, "updatedAt": now}},
            ),
            Admin.get_pymongo_collection().update_many(
                {"isOnline": True},
                {"$set": {"isOnline": False, "lastSeenAt": now, "updatedAt": now}},
            ),
        )
    except Exception as exc:
        error_logger.error(f"Startup presence DB reset error: {exc}")

    client = get_redis_client()
    if client is not None:
        try:
            stale_keys: list[str] = []
            async for key in client.scan_iter(
                match=f"{PRESENCE_SIDS_PREFIX}*", count=100
            ):
                stale_keys.append(str(key))
            if stale_keys:
                await client.unlink(*stale_keys)
        except Exception as exc:
            error_logger.error(f"Startup presence Redis reset error: {exc}")
