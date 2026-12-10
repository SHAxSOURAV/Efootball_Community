import asyncio
import math
from typing import Any

from bson import ObjectId

from src.app.module.admin.admin_model import Admin
from src.app.module.chat.chat_model import Chat
from src.app.module.chat.message_model import Message
from src.app.module.user.user_model import User
from src.app.module.user.user_social_model import UserBlock
from src.connection.socket_server import sio
from src.error.api_error import ApiError
from src.socket.emit_result import emit_result
from src.socket.presence_service import (
    has_active_sockets,
    mark_messages_delivered_for_user,
    resolve_socket_profile,
)
from src.types.auth_types import AuthUserPayload
from src.util.base_document import utcnow
from src.util.cloudinary import generate_upload_signature
from src.util.enum import EnumNotificationType, EnumSocketEvent
from src.util.fire_and_forget import fire_and_forget
from src.util.http_status import status
from src.util.post_notification import post_notification
from src.util.serialize import serialize
from src.util.validate_fields import validate_fields

PARTICIPANT_PROJECTION = {
    "authId": 1,
    "name": 1,
    "phoneNumber": 1,
    "profile_image": 1,
    "isOnline": 1,
    "lastSeenAt": 1,
}

CHAT_PHOTO_HD_TRANSFORMATION = "c_limit,w_1280,h_1280,f_auto,q_auto"
CHAT_PHOTO_MAX_BYTES = 10 * 1024 * 1024


async def get_upload_signature() -> dict[str, Any]:
    sig = generate_upload_signature(
        folder="efootball/chats",
        transformation=CHAT_PHOTO_HD_TRANSFORMATION,
    )
    sig["maxFileSizeBytes"] = CHAT_PHOTO_MAX_BYTES
    sig["assetType"] = "chat_photo"
    return sig


async def post_chat(
    user_data: AuthUserPayload, payload: dict[str, Any]
) -> dict[str, Any]:
    user_id = str(user_data["userId"])
    viewer_auth_oid = ObjectId(str(user_data["authId"]))
    receiver_auth_id = payload.get("receiverAuthId")
    receiver_id = payload.get("receiverId")

    if not receiver_auth_id and not receiver_id:
        raise ApiError(status.BAD_REQUEST, "receiverAuthId or receiverId is required")

    user_col = User.get_pymongo_collection()
    admin_col = Admin.get_pymongo_collection()
    if receiver_auth_id:
        r_auth_oid = ObjectId(str(receiver_auth_id))
        receiver = await user_col.find_one({"authId": r_auth_oid}) or await admin_col.find_one(
            {"authId": r_auth_oid}
        )
    else:
        r_oid = ObjectId(str(receiver_id))
        receiver = await user_col.find_one({"_id": r_oid}) or await admin_col.find_one(
            {"_id": r_oid}
        )

    if not receiver:
        raise ApiError(status.NOT_FOUND, "Receiver not found")

    receiver_oid = receiver["_id"]
    receiver_auth_oid = receiver["authId"]
    if str(receiver_oid) == user_id:
        raise ApiError(status.BAD_REQUEST, "Cannot start a chat with yourself")

    blocked = await UserBlock.get_pymongo_collection().find_one(
        {
            "$or": [
                {"blockerAuthId": viewer_auth_oid, "blockedAuthId": receiver_auth_oid},
                {"blockerAuthId": receiver_auth_oid, "blockedAuthId": viewer_auth_oid},
            ]
        },
        {"_id": 1},
    )
    if blocked:
        raise ApiError(status.FORBIDDEN, "Cannot message a blocked user")

    user, admin_self, existing_chat = await asyncio.gather(
        user_col.find_one({"_id": ObjectId(user_id)}),
        admin_col.find_one({"_id": ObjectId(user_id)}),
        Chat.get_pymongo_collection().find_one(
            {"participants": {"$all": [ObjectId(user_id), receiver_oid]}}
        ),
    )
    user = user or admin_self

    if not user:
        raise ApiError(status.NOT_FOUND, "User not found")
    if existing_chat:
        return serialize(existing_chat)

    new_chat = Chat(participants=[ObjectId(user_id), receiver_oid])
    await new_chat.insert()

    fire_and_forget(
        post_notification(
            "New message", "You have started a new conversation", str(receiver_oid)
        )
    )

    return serialize(new_chat.model_dump(by_alias=True))


def _normalize_participant_doc(participant: dict[str, Any]) -> dict[str, Any]:
    return {
        **participant,
        "isOnline": bool(participant.get("isOnline", False)),
        "lastSeenAt": participant.get("lastSeenAt"),
    }


def _normalize_message_doc(msg: dict[str, Any]) -> dict[str, Any]:
    is_read = bool(msg.get("isRead", False))
    msg_status = msg.get("status")
    if msg_status not in ("sent", "delivered", "read"):
        msg_status = (
            "read"
            if is_read
            else ("delivered" if msg.get("deliveredAt") is not None else "sent")
        )
    if msg_status == "read":
        is_read = True
    return {
        **msg,
        "status": msg_status,
        "isRead": is_read,
        "deliveredAt": msg.get("deliveredAt"),
        "readAt": msg.get("readAt"),
    }


def _parse_object_id(value: Any, field_name: str = "id") -> ObjectId:
    raw = str(value or "").strip()
    if not ObjectId.is_valid(raw):
        raise ApiError(status.BAD_REQUEST, f"Invalid {field_name}")
    return ObjectId(raw)


async def get_chat_messages(
    user_data: AuthUserPayload, query: dict[str, Any]
) -> dict[str, Any]:
    """Paginates ONLY the messages while keeping the existing response format.

    Accepts optional `page` & `limit` query params (default 1 & 10).
    """
    validate_fields(query, ["chatId"])
    user_oid = _parse_object_id(user_data["userId"], "userId")
    chat_oid = _parse_object_id(query["chatId"], "chatId")

    page = _positive(query.get("page"), 1)
    limit = _positive(query.get("limit"), 10)
    skip = (page - 1) * limit

    chat = await Chat.get_pymongo_collection().find_one(
        {"_id": chat_oid, "participants": user_oid}
    )

    if not chat:
        raise ApiError(status.NOT_FOUND, "Chat not found")

    # Promote any pending 'sent' messages addressed to the viewer as 'delivered'
    await mark_messages_delivered_for_user(user_oid, chat_oid=chat_oid)

    participant_ids = chat.get("participants", [])
    user_parts, admin_parts = await asyncio.gather(
        User.get_pymongo_collection()
        .find({"_id": {"$in": participant_ids}}, PARTICIPANT_PROJECTION)
        .to_list(length=len(participant_ids)),
        Admin.get_pymongo_collection()
        .find({"_id": {"$in": participant_ids}}, PARTICIPANT_PROJECTION)
        .to_list(length=len(participant_ids)),
    )
    parts_by_id = {p["_id"]: _normalize_participant_doc(p) for p in [*admin_parts, *user_parts]}
    chat["participants"] = [parts_by_id[pid] for pid in participant_ids if pid in parts_by_id]

    total, messages = await asyncio.gather(
        Message.get_pymongo_collection().count_documents({"chatId": chat["_id"]}),
        Message.get_pymongo_collection()
        .find({"chatId": chat["_id"]})
        .sort([("createdAt", -1)])  # newest first; adjust as needed
        .skip(skip)
        .limit(limit)
        .to_list(length=limit),
    )

    return {
        "meta": {
            "page": page,
            "limit": limit,
            "total": total,
            "totalPage": math.ceil(total / limit) or 1,
        },
        **chat,
        "messages": [_normalize_message_doc(m) for m in messages],
    }


async def get_all_chats(user_data: AuthUserPayload) -> list[dict[str, Any]]:
    user_id = _parse_object_id(user_data["userId"], "userId")

    pipeline: list[dict[str, Any]] = [
        {"$match": {"participants": {"$in": [user_id]}}},
        {
            "$lookup": {
                "from": "messages",
                "let": {"chatId": "$_id"},
                "pipeline": [
                    {
                        "$match": {
                            "$expr": {
                                "$and": [
                                    {"$eq": ["$chatId", "$$chatId"]},
                                    {"$eq": ["$receiver", user_id]},
                                    {"$eq": ["$isRead", False]},
                                ]
                            }
                        }
                    },
                    {"$count": "count"},
                ],
                "as": "unreadMeta",
            }
        },
        {
            "$lookup": {
                "from": "messages",
                "let": {"chatId": "$_id"},
                "pipeline": [
                    {"$match": {"$expr": {"$eq": ["$chatId", "$$chatId"]}}},
                    {"$sort": {"createdAt": -1}},
                    {"$limit": 1},
                ],
                "as": "lastMessageArr",
            }
        },
        {
            "$addFields": {
                "participantIds": "$participants",
                "unreadCount": {
                    "$ifNull": [{"$arrayElemAt": ["$unreadMeta.count", 0]}, 0]
                },
                "lastMessage": {"$arrayElemAt": ["$lastMessageArr", 0]},
            }
        },
        {
            "$addFields": {
                "sortAt": {"$ifNull": ["$lastMessage.createdAt", "$updatedAt"]}
            }
        },
        {"$sort": {"sortAt": -1}},
        {
            "$lookup": {
                "from": "users",
                "let": {"participantIds": "$participants"},
                "pipeline": [
                    {"$match": {"$expr": {"$in": ["$_id", "$$participantIds"]}}},
                    {"$project": PARTICIPANT_PROJECTION},
                ],
                "as": "participants",
            }
        },
        {"$project": {"unreadMeta": 0, "lastMessageArr": 0, "sortAt": 0}},
    ]

    cursor = await Chat.get_pymongo_collection().aggregate(pipeline)
    chats = await cursor.to_list(length=None)

    # Hydrate any Admin participants missing from the users $lookup (even when lastMessage is None)
    missing_admin_ids: set[ObjectId] = set()
    for c in chats:
        found_ids = {p["_id"] for p in c.get("participants") or []}
        for pid in c.get("participantIds") or []:
            if isinstance(pid, ObjectId) and pid not in found_ids:
                missing_admin_ids.add(pid)
        if len(found_ids) < 2 and c.get("lastMessage"):
            lm = c["lastMessage"]
            for candidate in (lm.get("sender"), lm.get("receiver")):
                if isinstance(candidate, ObjectId) and candidate not in found_ids:
                    missing_admin_ids.add(candidate)
    if missing_admin_ids:
        admin_docs = (
            await Admin.get_pymongo_collection()
            .find({"_id": {"$in": list(missing_admin_ids)}}, PARTICIPANT_PROJECTION)
            .to_list(length=len(missing_admin_ids))
        )
        admin_map = {a["_id"]: a for a in admin_docs}
        for c in chats:
            existing_ids = {p["_id"] for p in c.get("participants") or []}
            raw_pids = set(c.get("participantIds") or [])
            lm = c.get("lastMessage") or {}
            for aid, adoc in admin_map.items():
                if aid not in existing_ids and (
                    aid in raw_pids or aid in (lm.get("sender"), lm.get("receiver"))
                ):
                    c.setdefault("participants", []).append(adoc)

    for c in chats:
        c.pop("participantIds", None)
        c["participants"] = [
            _normalize_participant_doc(p) for p in c.get("participants") or []
        ]
        if c.get("lastMessage"):
            c["lastMessage"] = _normalize_message_doc(c["lastMessage"])

    fire_and_forget(mark_messages_delivered_for_user(user_id))

    return chats


async def get_unread_count(user_data: AuthUserPayload) -> dict[str, int]:
    """Returns the total number of unread conversations in the user's inbox."""
    user_id = _parse_object_id(user_data["userId"], "userId")

    pipeline: list[dict[str, Any]] = [
        {"$match": {"receiver": user_id, "isRead": False}},
        {"$group": {"_id": "$chatId"}},
        {
            "$lookup": {
                "from": "chats",
                "let": {"chatId": "$_id"},
                "pipeline": [
                    {
                        "$match": {
                            "$expr": {
                                "$and": [
                                    {"$eq": ["$_id", "$$chatId"]},
                                    {"$in": [user_id, "$participants"]},
                                ]
                            }
                        }
                    },
                    {"$project": {"_id": 1}},
                ],
                "as": "chat",
            }
        },
        {"$match": {"chat.0": {"$exists": True}}},
        {"$count": "unreadCount"},
    ]

    cursor = await Message.get_pymongo_collection().aggregate(pipeline)
    result = await cursor.to_list(length=1)
    count = int(result[0]["unreadCount"]) if result else 0
    return {"unreadCount": count}


async def mark_chat_as_seen_by_user(
    user_id: str, chat_id: str
) -> dict[str, Any]:
    """Marks every unread message in a chat as read and emits messages-seen."""
    user_oid = _parse_object_id(user_id, "userId")
    chat_oid = _parse_object_id(chat_id, "chatId")

    chat = await Chat.get_pymongo_collection().find_one(
        {"_id": chat_oid, "participants": user_oid}
    )
    if not chat:
        raise ApiError(status.NOT_FOUND, "Chat not found")

    now = utcnow()
    read_iso = str(serialize(now))
    msg_col = Message.get_pymongo_collection()
    result = await msg_col.update_many(
        {
            "chatId": chat["_id"],
            "receiver": user_oid,
            "$or": [{"isRead": False}, {"status": {"$ne": "read"}}],
        },
        [
            {
                "$set": {
                    "isRead": True,
                    "status": "read",
                    "readAt": {"$ifNull": ["$readAt", now]},
                    "deliveredAt": {"$ifNull": ["$deliveredAt", now]},
                    "updatedAt": now,
                }
            }
        ],
    )

    if result.modified_count > 0:
        target_rooms = [str(pid) for pid in chat.get("participants") or []]
        try:
            await asyncio.gather(
                *(
                    sio.emit(
                        EnumSocketEvent.MESSAGES_SEEN,
                        {
                            "chatId": str(chat_oid),
                            "seenBy": str(user_oid),
                            "readAt": read_iso,
                            "modifiedCount": result.modified_count,
                        },
                        room=room_id,
                    )
                    for room_id in target_rooms
                )
            )
        except Exception:
            pass

    return {
        "chatId": str(chat_oid),
        "seenBy": str(user_oid),
        "acknowledged": result.acknowledged,
        "matchedCount": result.matched_count,
        "modifiedCount": result.modified_count,
        "readAt": read_iso,
    }


async def update_message_as_seen(
    user_data: AuthUserPayload, payload: dict[str, Any]
) -> dict[str, Any]:
    """Marks every unread message in a chat as seen for the logged-in user,
    i.e. the messages where the logged-in user is the receiver."""
    validate_fields(payload, ["chatId"])
    return await mark_chat_as_seen_by_user(
        str(user_data["userId"]), str(payload["chatId"])
    )


async def send_message(
    user_data: AuthUserPayload, payload: dict[str, Any]
) -> dict[str, Any]:
    """Sends a 1-to-1 chat message via REST and emits real-time Socket.IO events."""
    validate_fields(payload, ["chatId"])
    user_id = str(user_data["userId"])
    user_oid = _parse_object_id(user_id, "userId")
    chat_oid = _parse_object_id(payload["chatId"], "chatId")

    existing_chat = await Chat.get_pymongo_collection().find_one(
        {"_id": chat_oid, "participants": user_oid}
    )
    if not existing_chat:
        raise ApiError(status.NOT_FOUND, "Chat not found")

    participants = existing_chat.get("participants") or []
    raw_receiver = payload.get("receiverId")
    if raw_receiver:
        receiver_oid = _parse_object_id(raw_receiver, "receiverId")
        if receiver_oid not in participants:
            raise ApiError(status.BAD_REQUEST, "Receiver is not a participant in this chat")
    else:
        other = [p for p in participants if p != user_oid]
        if not other:
            raise ApiError(status.BAD_REQUEST, "receiverId is required")
        receiver_oid = other[0]

    receiver_id = str(receiver_oid)
    message = str(payload.get("message") or "").strip()
    photos = payload.get("photos") or []
    if not isinstance(photos, list) or len(photos) > 2:
        raise ApiError(status.BAD_REQUEST, "At most 2 photos allowed")
    if not message and not photos:
        raise ApiError(status.BAD_REQUEST, "Message or photo is required")

    client_temp_id = (
        str(payload["clientTempId"]).strip()[:64]
        if payload.get("clientTempId")
        else None
    )

    (_, sender_doc), (_, recv_doc) = await asyncio.gather(
        resolve_socket_profile(user_id),
        resolve_socket_profile(receiver_id),
    )
    if sender_doc and recv_doc:
        blocked = await UserBlock.get_pymongo_collection().find_one(
            {
                "$or": [
                    {
                        "blockerAuthId": sender_doc["authId"],
                        "blockedAuthId": recv_doc["authId"],
                    },
                    {
                        "blockerAuthId": recv_doc["authId"],
                        "blockedAuthId": sender_doc["authId"],
                    },
                ]
            },
            {"_id": 1},
        )
        if blocked:
            raise ApiError(status.FORBIDDEN, "Cannot message a blocked user")

    if client_temp_id:
        existing_msg = await Message.find_one(
            {
                "chatId": chat_oid,
                "sender": user_oid,
                "clientTempId": client_temp_id,
            }
        )
        if existing_msg is not None:
            return serialize(existing_msg.model_dump(by_alias=True))

    receiver_online = await has_active_sockets(receiver_id)
    now = utcnow()
    msg_status = "delivered" if receiver_online else "sent"

    new_message = Message(
        chatId=chat_oid,
        sender=user_oid,
        receiver=receiver_oid,
        message=message,
        photos=[str(p) for p in photos[:2]],
        status=msg_status,
        deliveredAt=now if receiver_online else None,
        clientTempId=client_temp_id,
    )
    await new_message.insert()

    await Chat.get_pymongo_collection().update_one(
        {"_id": chat_oid},
        {"$set": {"updatedAt": now}},
    )

    preview = (message[:117] + "...") if len(message) > 120 else (message or "Sent a photo")
    sender_name = (sender_doc or {}).get("name") or "New message"
    fire_and_forget(
        post_notification(
            title=sender_name,
            message=preview,
            to_id=receiver_id,
            sender_id=user_id,
            notification_type=EnumNotificationType.CHAT,
            data={"type": "chat", "chatId": str(chat_oid), "senderId": user_id},
        )
    )

    msg_data = serialize(new_message.model_dump(by_alias=True))
    envelope = emit_result(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Message sent successfully",
            "data": msg_data,
        }
    )
    try:
        await sio.emit(EnumSocketEvent.SEND_MESSAGE, envelope, room=user_id)
        await sio.emit(EnumSocketEvent.SEND_MESSAGE, envelope, room=receiver_id)
    except Exception:
        pass

    return msg_data


def _positive(value: Any, fallback: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return fallback
    return parsed if parsed > 0 else fallback


class ChatService:
    get_upload_signature = staticmethod(get_upload_signature)
    post_chat = staticmethod(post_chat)
    get_chat_messages = staticmethod(get_chat_messages)
    get_all_chats = staticmethod(get_all_chats)
    get_unread_count = staticmethod(get_unread_count)
    update_message_as_seen = staticmethod(update_message_as_seen)
    mark_chat_as_seen_by_user = staticmethod(mark_chat_as_seen_by_user)
    send_message = staticmethod(send_message)
