import asyncio
from typing import Any

from bson import ObjectId

from src.app.module.admin.admin_model import Admin
from src.app.module.notification.admin_notification_model import AdminNotification
from src.app.module.notification.notification_model import Notification
from src.app.module.user.user_model import User
from src.connection.connect_redis import get_redis_client
from src.connection.socket_server import sio
from src.socket.presence_service import has_active_sockets
from src.util.base_document import utcnow
from src.util.enum import EnumNotificationType, EnumSocketEvent
from src.util.fire_and_forget import fire_and_forget
from src.util.logger import logger
from src.util.onesignal import send_onesignal_notification
from src.util.serialize import serialize


def _to_oid(raw: str) -> ObjectId | None:
    try:
        return ObjectId(str(raw))
    except Exception:
        return None


async def resolve_profile_user_ids(auth_ids: list[str]) -> dict[str, str]:
    """Batch-resolves Auth._id strings -> profile User._id / Admin._id strings."""
    oids: list[ObjectId] = []
    seen: set[str] = set()
    for raw in auth_ids:
        sid = str(raw or "").strip()
        if not sid or sid in seen:
            continue
        oid = _to_oid(sid)
        if oid is not None:
            seen.add(sid)
            oids.append(oid)

    if not oids:
        return {}

    user_rows, admin_rows = await asyncio.gather(
        User.get_pymongo_collection()
        .find({"authId": {"$in": oids}}, {"_id": 1, "authId": 1})
        .to_list(length=len(oids)),
        Admin.get_pymongo_collection()
        .find({"authId": {"$in": oids}}, {"_id": 1, "authId": 1})
        .to_list(length=len(oids)),
    )

    mapping: dict[str, str] = {}
    for row in [*admin_rows, *user_rows]:
        mapping[str(row["authId"])] = str(row["_id"])
    return mapping


async def should_send_dedup_notification(
    dedup_key: str, ttl_seconds: int = 300
) -> bool:
    """Prevents notification spam (e.g. rapid like/unlike or follow/unfollow) via Redis NX+EX."""
    client = get_redis_client()
    if client is None:
        return True
    try:
        acquired = await client.set(
            f"cache:notif_dedup:{dedup_key}", "1", nx=True, ex=max(1, ttl_seconds)
        )
        return bool(acquired)
    except Exception:
        return True


async def post_notification(
    title: str,
    message: str,
    to_id: str | None = None,
    sender_id: str | None = None,
    notification_type: str = EnumNotificationType.SYSTEM,
    data: dict[str, Any] | None = None,
    url: str | None = None,
    image: str | None = None,
    send_push: bool = True,
    emit_socket: bool = True,
    skip_push_if_online: bool = True,
) -> Notification | AdminNotification | None:
    """Universal notification dispatcher for the entire backend.

    1. Persists to MongoDB In-App feed (30-day TTL).
    2. Emits live WebSocket event to the recipient's personal room via Socket.IO.
    3. Sends OneSignal push ONLY when the recipient is NOT active/online in the app.
    """
    if not title or not message:
        raise ValueError("Missing required fields: title or message")

    try:
        created_doc: Notification | AdminNotification
        if not to_id:
            created_doc = await AdminNotification(
                title=title,
                message=message,
                type=notification_type,
                data=data or {},
                link=url,
                image=image,
            ).insert()
        else:
            created_doc = await Notification(
                toId=ObjectId(str(to_id)),
                senderId=ObjectId(str(sender_id)) if sender_id else None,
                title=title,
                message=message,
                type=notification_type,
                data=data or {},
                link=url,
                image=image,
            ).insert()

        notification_payload = serialize(
            {
                "id": str(created_doc.id),
                "title": title,
                "message": message,
                "type": notification_type,
                "data": data or {},
                "link": url,
                "image": image,
                "isRead": False,
                "createdAt": created_doc.createdAt,
            }
        )

        if emit_socket:
            try:
                target_room = str(to_id) if to_id else "admin"
                await sio.emit(
                    EnumSocketEvent.NOTIFICATION,
                    notification_payload,
                    room=target_room,
                )
            except Exception as sock_err:
                logger.warning(f"Socket.IO live notification emit failed: {sock_err}")

        if send_push:
            is_online = False
            if to_id and skip_push_if_online:
                try:
                    is_online = await has_active_sockets(str(to_id))
                except Exception:
                    is_online = False

            if not is_online:
                push_data = {**(data or {}), "type": notification_type}
                fire_and_forget(
                    send_onesignal_notification(
                        title=title,
                        message=message,
                        user_id=to_id,
                        segments=None if to_id else ["Admins"],
                        data=push_data,
                        url=url,
                    )
                )

        return created_doc

    except Exception as error:
        logger.error(f"Failed to post notification: {error}")
        return None


async def post_notification_batch(
    recipient_user_ids: list[str],
    title: str,
    message: str,
    sender_id: str | None = None,
    notification_type: str = EnumNotificationType.SYSTEM,
    data: dict[str, Any] | None = None,
    url: str | None = None,
    image: str | None = None,
    send_push: bool = True,
    emit_socket: bool = True,
    skip_push_if_online: bool = True,
) -> int:
    """Dispatches a notification to many specific users with 1 insert_many & 1 batched push."""
    unique_ids: list[str] = []
    seen: set[str] = set()
    for raw in recipient_user_ids:
        uid = str(raw or "").strip()
        if uid and uid not in seen and _to_oid(uid) is not None:
            seen.add(uid)
            unique_ids.append(uid)

    if not unique_ids or not title or not message:
        return 0

    now = utcnow()
    sender_oid = _to_oid(sender_id) if sender_id else None
    raw_docs = [
        {
            "toId": ObjectId(uid),
            "senderId": sender_oid,
            "title": title,
            "message": message,
            "type": notification_type,
            "data": data or {},
            "link": url,
            "image": image,
            "isRead": False,
            "readAt": None,
            "isDeleted": False,
            "deletedAt": None,
            "createdAt": now,
            "updatedAt": now,
        }
        for uid in unique_ids
    ]

    try:
        inserted = await Notification.get_pymongo_collection().insert_many(raw_docs)
        inserted_ids = [str(x) for x in inserted.inserted_ids]
    except Exception as error:
        logger.error(f"Batch notification insert_many failed: {error}")
        return 0

    online_flags: list[bool]
    if skip_push_if_online:
        online_flags = list(
            await asyncio.gather(
                *(has_active_sockets(uid) for uid in unique_ids),
                return_exceptions=False,
            )
        )
    else:
        online_flags = [False] * len(unique_ids)

    offline_ids: list[str] = []
    emit_tasks = []
    for idx, uid in enumerate(unique_ids):
        is_online = bool(online_flags[idx])
        if not is_online:
            offline_ids.append(uid)
        if emit_socket and is_online:
            payload = serialize(
                {
                    "id": inserted_ids[idx] if idx < len(inserted_ids) else "",
                    "title": title,
                    "message": message,
                    "type": notification_type,
                    "data": data or {},
                    "link": url,
                    "image": image,
                    "isRead": False,
                    "createdAt": now,
                }
            )
            emit_tasks.append(
                sio.emit(EnumSocketEvent.NOTIFICATION, payload, room=uid)
            )

    if emit_tasks:
        await asyncio.gather(*emit_tasks, return_exceptions=True)

    if send_push and offline_ids:
        push_data = {**(data or {}), "type": notification_type}
        fire_and_forget(
            send_onesignal_notification(
                title=title,
                message=message,
                user_id=offline_ids,
                data=push_data,
                url=url,
            )
        )

    return len(unique_ids)


async def broadcast_active_players_notification(
    *,
    title: str,
    message: str,
    notification_type: str = EnumNotificationType.SYSTEM,
    data: dict[str, Any] | None = None,
    url: str | None = None,
    image: str | None = None,
    send_push: bool = True,
    emit_socket: bool = True,
    auth_filter: dict[str, Any] | None = None,
    batch_size: int = 500,
) -> int:
    """Streams active players in batches and dispatches in-app + socket + push."""
    from src.app.module.auth.auth_model import Auth
    from src.util.enum import EnumUserRole

    query = auth_filter or {
        "role": EnumUserRole.USER,
        "isDeleted": {"$ne": True},
        "isBlocked": {"$ne": True},
        "isActive": True,
        "status": "ACTIVE",
    }
    cursor = Auth.get_pymongo_collection().find(query, {"_id": 1}).batch_size(batch_size)
    sent_count = 0
    batch: list[str] = []

    async for auth_doc in cursor:
        batch.append(str(auth_doc["_id"]))
        if len(batch) >= batch_size:
            user_map = await resolve_profile_user_ids(batch)
            profile_ids = [user_map[aid] for aid in batch if aid in user_map]
            if profile_ids:
                sent_count += await post_notification_batch(
                    recipient_user_ids=profile_ids,
                    title=title,
                    message=message,
                    notification_type=notification_type,
                    data=data,
                    url=url,
                    image=image,
                    send_push=send_push,
                    emit_socket=emit_socket,
                )
            batch = []

    if batch:
        user_map = await resolve_profile_user_ids(batch)
        profile_ids = [user_map[aid] for aid in batch if aid in user_map]
        if profile_ids:
            sent_count += await post_notification_batch(
                recipient_user_ids=profile_ids,
                title=title,
                message=message,
                notification_type=notification_type,
                data=data,
                url=url,
                image=image,
                send_push=send_push,
                emit_socket=emit_socket,
            )

    return sent_count
