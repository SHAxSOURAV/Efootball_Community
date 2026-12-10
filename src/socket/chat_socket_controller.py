from typing import Any

from bson import ObjectId

from src.app.module.chat.chat_model import Chat
from src.app.module.chat.chat_service import ChatService
from src.app.module.chat.message_model import Message
from src.app.module.user.user_social_model import UserBlock
from src.connection.socket_server import sio
from src.socket.emit_error import emit_error
from src.socket.emit_result import emit_result
from src.socket.presence_service import has_active_sockets, resolve_socket_profile
from src.util.base_document import utcnow
from src.util.enum import EnumNotificationType, EnumSocketEvent
from src.util.fire_and_forget import fire_and_forget
from src.util.http_status import status
from src.util.post_notification import post_notification
from src.util.serialize import serialize
from src.util.socket_catch_async import socket_catch_async
from src.util.validate_socket_fields import validate_socket_fields


@socket_catch_async
async def send_message(sid: str, payload: dict[str, Any]) -> dict[str, Any]:
    await validate_socket_fields(sid, payload, ["receiverId", "chatId"])
    user_id = str(payload["userId"])
    receiver_id = str(payload["receiverId"])
    chat_id = str(payload["chatId"])
    message = str(payload.get("message") or "").strip()
    photos = payload.get("photos") or []
    client_temp_id = (
        str(payload["clientTempId"]).strip()[:64]
        if payload.get("clientTempId")
        else None
    )

    if (
        not ObjectId.is_valid(user_id)
        or not ObjectId.is_valid(receiver_id)
        or not ObjectId.is_valid(chat_id)
    ):
        await emit_error(sid, status.BAD_REQUEST, "Invalid chatId or receiverId")
        return {"success": False, "message": "Invalid chatId or receiverId"}

    user_oid = ObjectId(user_id)
    receiver_oid = ObjectId(receiver_id)
    chat_oid = ObjectId(chat_id)

    if not isinstance(photos, list) or len(photos) > 2:
        await emit_error(sid, status.BAD_REQUEST, "At most 2 photos allowed")
        return {"success": False, "message": "At most 2 photos allowed"}
    if not message and not photos:
        await emit_error(sid, status.BAD_REQUEST, "Message or photo is required")
        return {"success": False, "message": "Message or photo is required"}

    existing_chat = await Chat.find_one(
        {
            "_id": chat_oid,
            "participants": {"$all": [user_oid, receiver_oid]},
        }
    )

    if not existing_chat:
        err_msg = "Chat not found. Make sure chatId, senderId, receiverId are valid"
        await emit_error(sid, status.NOT_FOUND, err_msg)
        return {"success": False, "message": err_msg}

    # Enforce UserBlock check across User and Admin profiles
    (_, sender_doc), (_, recv_doc) = (
        await resolve_socket_profile(user_id),
        await resolve_socket_profile(receiver_id),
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
            await emit_error(sid, status.FORBIDDEN, "Cannot message a blocked user")
            return {"success": False, "message": "Cannot message a blocked user"}

    # Idempotency check for flaky mobile reconnect retries
    if client_temp_id:
        existing_msg = await Message.find_one(
            {
                "chatId": chat_oid,
                "sender": user_oid,
                "clientTempId": client_temp_id,
            }
        )
        if existing_msg is not None:
            msg_data = serialize(existing_msg.model_dump(by_alias=True))
            return {"success": True, "data": msg_data}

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

    # Non-blocking notification (in-app alert if online, OneSignal push only if offline)
    preview = (message[:117] + "...") if len(message) > 120 else (message or "Sent a photo")
    sender_name = (sender_doc or {}).get("name") or "New message"
    fire_and_forget(
        post_notification(
            title=sender_name,
            message=preview,
            to_id=receiver_id,
            sender_id=user_id,
            notification_type=EnumNotificationType.CHAT,
            data={"type": "chat", "chatId": chat_id, "senderId": user_id},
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

    await sio.emit(EnumSocketEvent.SEND_MESSAGE, envelope, room=user_id)
    await sio.emit(EnumSocketEvent.SEND_MESSAGE, envelope, room=receiver_id)

    return {"success": True, "data": msg_data}


@socket_catch_async
async def typing(sid: str, payload: dict[str, Any]) -> None:
    await validate_socket_fields(sid, payload, ["receiverId", "chatId"])
    user_id = str(payload["userId"])
    receiver_id = str(payload["receiverId"])
    chat_id = str(payload["chatId"])
    is_typing = bool(payload.get("isTyping", False))
    await sio.emit(
        "typing",
        {"chatId": chat_id, "senderId": user_id, "isTyping": is_typing},
        room=receiver_id,
    )


@socket_catch_async
async def mark_seen(sid: str, payload: dict[str, Any]) -> dict[str, Any]:
    await validate_socket_fields(sid, payload, ["chatId"])
    user_id = str(payload["userId"])
    chat_id = str(payload["chatId"])
    try:
        result = await ChatService.mark_chat_as_seen_by_user(user_id, chat_id)
        return {"success": True, **result}
    except Exception as exc:
        await emit_error(sid, status.BAD_REQUEST, str(exc))
        return {"success": False, "message": str(exc)}


class ChatSocketController:
    send_message = staticmethod(send_message)
    typing = staticmethod(typing)
    mark_seen = staticmethod(mark_seen)
