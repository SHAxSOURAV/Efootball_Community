from fastapi import Request
from fastapi.responses import JSONResponse

from src.app.module.room.room_service import RoomService
from src.error.api_error import ApiError
from src.util.catch_async import catch_async
from src.util.http_status import status
from src.util.request_body import get_body, get_user
from src.util.send_response import send_response


@catch_async
async def create_room(request: Request) -> JSONResponse:
    user = get_user(request)
    if not user:
        raise ApiError(status.UNAUTHORIZED, "Unauthorized")

    result = await RoomService.create_room(user, await get_body(request))
    return send_response(
        {
            "statusCode": 201,
            "success": True,
            "message": "Match room shared successfully",
            "data": result,
        }
    )


@catch_async
async def get_active_rooms(request: Request) -> JSONResponse:
    viewer = get_user(request)
    result = await RoomService.get_active_rooms(dict(request.query_params), viewer=viewer)
    return send_response(
        {
            "statusCode": 200,
            "success": True,
            "message": "Active match rooms retrieved successfully",
            "data": result["data"],
            "meta": result["meta"],
        }
    )


@catch_async
async def copy_room(request: Request) -> JSONResponse:
    user = get_user(request)
    if not user:
        raise ApiError(status.UNAUTHORIZED, "Unauthorized")

    room_doc_id = request.path_params.get("id", "")
    result = await RoomService.copy_room(user, room_doc_id)
    return send_response(
        {
            "statusCode": 200,
            "success": True,
            "message": "Room ID copied",
            "data": result,
        }
    )


@catch_async
async def delete_room(request: Request) -> JSONResponse:
    user = get_user(request)
    if not user:
        raise ApiError(status.UNAUTHORIZED, "Unauthorized")

    room_doc_id = request.path_params.get("id", "")
    await RoomService.delete_room(user, room_doc_id)
    return send_response(
        {
            "statusCode": 200,
            "success": True,
            "message": "Match room deleted successfully",
        }
    )


class RoomController:
    create_room = staticmethod(create_room)
    get_active_rooms = staticmethod(get_active_rooms)
    copy_room = staticmethod(copy_room)
    delete_room = staticmethod(delete_room)
