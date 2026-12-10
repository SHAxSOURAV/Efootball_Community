from fastapi import APIRouter, Depends, Request

from src.app.middleware.auth import auth
from src.app.middleware.limiter import create_limiter
from src.app.middleware.validate_request import validate_request
from src.app.module.room.room_controller import RoomController
from src.app.module.room.room_validation import RoomValidation
from src.config import config
from src.util.request_body import get_user

router = APIRouter()


def _room_rate_key(request: Request) -> str | None:
    user = get_user(request)
    return str(user["authId"]) if user and user.get("authId") else None


room_create_limiter = create_limiter(
    window_ms=10 * 60 * 1000,
    limit=10,
    key_func=_room_rate_key,
    message="Too many rooms created recently. Please wait a few minutes.",
    name="room_create",
)

router.add_api_route(
    "",
    RoomController.create_room,
    methods=["POST"],
    dependencies=[
        Depends(auth(config.auth_level.user)),
        Depends(room_create_limiter),
        Depends(validate_request(RoomValidation.create_room)),
    ],
    summary="Create and broadcast a 10-minute eFootball match room",
)
router.add_api_route(
    "",
    RoomController.get_active_rooms,
    methods=["GET"],
    dependencies=[Depends(auth(config.auth_level.user))],
    summary="List active match rooms created in the last 10 minutes (latest first)",
)
router.add_api_route(
    "/{id}/copy",
    RoomController.copy_room,
    methods=["POST"],
    dependencies=[Depends(auth(config.auth_level.user))],
    summary="Track unique room ID copy (switching rooms updates previous room count)",
)
router.add_api_route(
    "/{id}",
    RoomController.delete_room,
    methods=["DELETE"],
    dependencies=[Depends(auth(config.auth_level.user))],
    summary="Delete own match room",
)
