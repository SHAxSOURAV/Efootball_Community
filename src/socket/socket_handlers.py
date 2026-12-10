from typing import Any

from src.connection.socket_server import sio
from src.socket.chat_socket_controller import ChatSocketController
from src.socket.presence_service import (
    handle_socket_connect_presence,
    handle_socket_disconnect_presence,
    refresh_presence_heartbeat,
)
from src.socket.socket_auth import socket_auth
from src.socket.socket_controller import SocketController
from src.util.enum import EnumSocketEvent, EnumUserRole

GREEN = "\033[32m"
RED = "\033[31m"
RESET = "\033[0m"


async def _get_session_user(sid: str) -> dict[str, Any] | None:
    session = await sio.get_session(sid) or {}
    user = session.get("user")
    return user if isinstance(user, dict) else None


async def _get_session_user_id(sid: str) -> str | None:
    user = await _get_session_user(sid)
    if not user:
        return None
    user_id = user.get("userId")
    return str(user_id) if user_id else None


def register_socket_handlers() -> None:
    @sio.event
    async def connect(
        sid: str, environ: dict[str, Any], auth: dict[str, Any] | None = None
    ) -> None:
        # Authenticates the handshake; refusing here surfaces as connect_error
        user = await socket_auth(environ, auth)
        await sio.save_session(sid, {"user": user})

        # Set by socket_auth -- never trust client-supplied ids
        user_id = user["userId"]
        auth_id = user.get("authId")
        role = user.get("role")

        validated = await SocketController.validate_user(
            sid, {"userId": user_id, "role": role}
        )
        if not validated:
            return

        await sio.enter_room(sid, user_id)
        await sio.enter_room(sid, "app_users")
        if auth_id:
            await sio.enter_room(sid, str(auth_id))
        if role in [EnumUserRole.ADMIN, EnumUserRole.SUPER_ADMIN]:
            await sio.enter_room(sid, "admin")

        print(user_id, f"{GREEN}connected{RESET}")

        await handle_socket_connect_presence(sid, user_id, role=role)
        await sio.emit(
            EnumSocketEvent.ONLINE_STATUS,
            {
                "statusCode": 200,
                "success": True,
                "message": "You are online",
                "data": {"isOnline": True, "userId": user_id},
            },
            to=sid,
        )

    @sio.on(EnumSocketEvent.UPDATE_LOCATION)
    async def on_update_location(sid: str, payload: dict[str, Any]) -> None:
        user_id = await _get_session_user_id(sid)
        if not user_id:
            return
        await SocketController.update_location(
            sid, {**(payload or {}), "userId": user_id}
        )

    @sio.on(EnumSocketEvent.SEND_MESSAGE)
    async def on_send_message(
        sid: str, payload: dict[str, Any]
    ) -> dict[str, Any] | None:
        user_id = await _get_session_user_id(sid)
        if not user_id:
            return {"success": False, "message": "Unauthorized"}
        return await ChatSocketController.send_message(
            sid, {**(payload or {}), "userId": user_id}
        )

    @sio.on("typing")
    async def on_typing(sid: str, payload: dict[str, Any]) -> None:
        user_id = await _get_session_user_id(sid)
        if not user_id:
            return
        await ChatSocketController.typing(
            sid, {**(payload or {}), "userId": user_id}
        )

    @sio.on("mark-seen")
    async def on_mark_seen(
        sid: str, payload: dict[str, Any]
    ) -> dict[str, Any] | None:
        user_id = await _get_session_user_id(sid)
        if not user_id:
            return {"success": False, "message": "Unauthorized"}
        return await ChatSocketController.mark_seen(
            sid, {**(payload or {}), "userId": user_id}
        )

    @sio.on("presence-ping")
    async def on_presence_ping(sid: str) -> dict[str, Any]:
        user = await _get_session_user(sid)
        if not user or not user.get("userId"):
            return {"success": False}
        await refresh_presence_heartbeat(
            sid, str(user["userId"]), role=user.get("role")
        )
        return {"success": True}

    @sio.event
    async def disconnect(sid: str, reason: str | None = None) -> None:
        user = await _get_session_user(sid)
        if not user:
            return
        user_id = str(user.get("userId") or "")
        if not user_id:
            return

        await handle_socket_disconnect_presence(
            sid, user_id, role=user.get("role")
        )

        print(user_id, f"{RED}disconnected{RESET}")
