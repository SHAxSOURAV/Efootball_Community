from fastapi import Request
from fastapi.responses import JSONResponse

from src.app.module.user.user_service import UserService
from src.app.module.user.user_social_service import UserSocialService
from src.error.api_error import ApiError
from src.util.catch_async import catch_async
from src.util.http_status import status
from src.util.request_body import get_body, get_user
from src.util.send_response import send_response


@catch_async
async def get_upload_signature(request: Request) -> JSONResponse:
    user = get_user(request)
    if not user:
        raise ApiError(status.UNAUTHORIZED, "Unauthorized")

    result = await UserService.get_upload_signature(user, await get_body(request))
    return send_response(
        {
            "statusCode": 200,
            "success": True,
            "message": "Cloudinary upload signature generated",
            "data": result,
        }
    )


@catch_async
async def update_profile(request: Request) -> JSONResponse:
    result = await UserService.update_profile(request)

    return send_response(
        {
            "statusCode": 200,
            "success": True,
            "message": "Profile updated successfully",
            "data": result,
        }
    )


@catch_async
async def get_profile(request: Request) -> JSONResponse:
    user = get_user(request)
    if not user:
        raise ApiError(status.UNAUTHORIZED, "Unauthorized")

    result = await UserService.get_profile(user)
    return send_response(
        {
            "statusCode": 200,
            "success": True,
            "message": "User retrieved successfully",
            "data": result,
        }
    )


@catch_async
async def delete_my_account(request: Request) -> JSONResponse:
    await UserService.delete_my_account(await get_body(request))
    return send_response(
        {"statusCode": 200, "success": True, "message": "Account deleted!"}
    )


@catch_async
async def get_public_profile(request: Request) -> JSONResponse:
    user = get_user(request)
    if not user:
        raise ApiError(status.UNAUTHORIZED, "Unauthorized")

    target_id = request.path_params.get("id", "")
    result = await UserSocialService.get_public_profile(user, target_id)
    return send_response(
        {
            "statusCode": 200,
            "success": True,
            "message": "Public profile retrieved",
            "data": result,
        }
    )


@catch_async
async def toggle_follow(request: Request) -> JSONResponse:
    user = get_user(request)
    if not user:
        raise ApiError(status.UNAUTHORIZED, "Unauthorized")

    target_id = request.path_params.get("id", "")
    result = await UserSocialService.toggle_follow(user, target_id)
    return send_response(
        {
            "statusCode": 200,
            "success": True,
            "message": "Followed user" if result["following"] else "Unfollowed user",
            "data": result,
        }
    )


@catch_async
async def toggle_block(request: Request) -> JSONResponse:
    user = get_user(request)
    if not user:
        raise ApiError(status.UNAUTHORIZED, "Unauthorized")

    target_id = request.path_params.get("id", "")
    result = await UserSocialService.toggle_block(user, target_id)
    return send_response(
        {
            "statusCode": 200,
            "success": True,
            "message": "User blocked" if result["blocked"] else "User unblocked",
            "data": result,
        }
    )


@catch_async
async def get_activity_summary(request: Request) -> JSONResponse:
    user = get_user(request)
    if not user:
        raise ApiError(status.UNAUTHORIZED, "Unauthorized")

    result = await UserSocialService.get_activity_summary(user)
    return send_response(
        {
            "statusCode": 200,
            "success": True,
            "message": "Activity summary retrieved",
            "data": result,
        }
    )


@catch_async
async def get_my_following(request: Request) -> JSONResponse:
    user = get_user(request)
    if not user:
        raise ApiError(status.UNAUTHORIZED, "Unauthorized")

    result = await UserSocialService.get_my_following(user, dict(request.query_params))
    return send_response(
        {
            "statusCode": 200,
            "success": True,
            "message": "Following list retrieved",
            "data": result["data"],
            "meta": result["meta"],
        }
    )


@catch_async
async def get_my_followers(request: Request) -> JSONResponse:
    user = get_user(request)
    if not user:
        raise ApiError(status.UNAUTHORIZED, "Unauthorized")

    result = await UserSocialService.get_my_followers(user, dict(request.query_params))
    return send_response(
        {
            "statusCode": 200,
            "success": True,
            "message": "Followers list retrieved",
            "data": result["data"],
            "meta": result["meta"],
        }
    )


class UserController:
    get_upload_signature = staticmethod(get_upload_signature)
    delete_my_account = staticmethod(delete_my_account)
    get_profile = staticmethod(get_profile)
    update_profile = staticmethod(update_profile)
    get_public_profile = staticmethod(get_public_profile)
    toggle_follow = staticmethod(toggle_follow)
    toggle_block = staticmethod(toggle_block)
    get_activity_summary = staticmethod(get_activity_summary)
    get_my_following = staticmethod(get_my_following)
    get_my_followers = staticmethod(get_my_followers)
