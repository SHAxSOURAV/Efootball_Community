from typing import Any

from beanie import PydanticObjectId
from fastapi import Request
from pydantic import ValidationError

from src.app.module.admin.admin_model import Admin
from src.app.module.auth.auth_model import AUTH_PUBLIC_PROJECTION, Auth
from src.app.module.user.author_sync_service import sync_author_profile_change
from src.app.module.user.user_model import User
from src.app.module.user.user_validation import UpdateProfileBody
from src.connection.connect_redis import RedisService
from src.error.api_error import ApiError
from src.types.auth_types import AuthUserPayload
from src.util.base_document import utcnow
from src.util.cloudinary import (
    generate_upload_signature,
    upload_file_to_cloudinary,
)
from src.util.enum import EnumUserRole
from src.util.fire_and_forget import fire_and_forget
from src.util.http_status import status
from src.util.media_storage import delete_media
from src.util.request_body import get_body, get_files, get_user

MAX_GAME_PLAN_BYTES = 10 * 1024 * 1024  # 10 MB


def _profile_collection(role: str | None) -> Any:
    if role in (EnumUserRole.ADMIN, EnumUserRole.SUPER_ADMIN):
        return Admin.get_pymongo_collection()
    return User.get_pymongo_collection()


async def populate_auth(doc: dict[str, Any] | None) -> dict[str, Any] | None:
    """`.populate("authId")` equivalent; the password is never included."""
    if not doc or not doc.get("authId"):
        return doc

    auth = await Auth.get_pymongo_collection().find_one(
        {"_id": doc["authId"]}, AUTH_PUBLIC_PROJECTION
    )
    if auth:
        doc["authId"] = auth
    return doc


async def get_upload_signature(
    user_data: AuthUserPayload, payload: dict[str, Any]
) -> dict[str, Any]:
    """Issues a short-lived Cloudinary signature for direct client uploads."""
    asset_type = payload["assetType"]
    auth_id = str(user_data["authId"])

    if asset_type == "profile_image":
        sig = generate_upload_signature(
            folder=f"efootball/profile_images/{auth_id}",
            transformation="c_fill,w_512,h_512,g_face,f_auto,q_auto",
            resource_type="image",
        )
        return {**sig, "maxFileSizeBytes": 5 * 1024 * 1024}

    sig = generate_upload_signature(
        folder=f"efootball/game_plans/{auth_id}",
        resource_type="image",
    )
    return {**sig, "maxFileSizeBytes": MAX_GAME_PLAN_BYTES}


async def update_profile(request: Request) -> dict[str, Any]:
    raw_data = await get_body(request)
    user_data = get_user(request)
    assert user_data is not None
    user_id = user_data["userId"]
    auth_id = user_data["authId"]
    role = user_data.get("role")

    try:
        validated = UpdateProfileBody.model_validate(raw_data)
    except ValidationError as exc:
        msg = exc.errors()[0].get("msg", "Invalid profile data")
        raise ApiError(status.BAD_REQUEST, msg) from exc

    update_data: dict[str, Any] = validated.model_dump(exclude_none=True)
    files = get_files(request)
    col = _profile_collection(role)
    existing_user = await col.find_one({"_id": _oid(user_id)})
    if not existing_user:
        raise ApiError(status.NOT_FOUND, "User not found!")

    old_profile_image = existing_user.get("profile_image")
    old_game_plan_image = existing_user.get("game_plan_image")
    replaced_profile = False
    replaced_game_plan = False

    if files.get("profile_image"):
        local_path = files["profile_image"][0]["path"]
        update_data["profile_image"] = await upload_file_to_cloudinary(
            local_path,
            folder=f"efootball/profile_images/{auth_id}",
            resource_type="image",
            transformation="c_fill,w_512,h_512,g_face,f_auto,q_auto",
        )
        replaced_profile = True
    elif "profile_image" in update_data and update_data["profile_image"] != old_profile_image:
        replaced_profile = True

    if files.get("game_plan_image"):
        file_meta = files["game_plan_image"][0]
        if int(file_meta.get("size") or 0) > MAX_GAME_PLAN_BYTES:
            raise ApiError(
                status.BAD_REQUEST, "Game plan picture must not exceed 10 MB"
            )
        update_data["game_plan_image"] = await upload_file_to_cloudinary(
            file_meta["path"],
            folder=f"efootball/game_plans/{auth_id}",
            resource_type="image",
        )
        replaced_game_plan = True
    elif "game_plan_image" in update_data and update_data["game_plan_image"] != old_game_plan_image:
        replaced_game_plan = True

    if update_data.get("name") is not None:
        await Auth.get_pymongo_collection().update_one(
            {"_id": _oid(auth_id)},
            {"$set": {"name": update_data["name"], "updatedAt": utcnow()}},
        )

    update_data["profileCompleted"] = True
    update_data["updatedAt"] = utcnow()

    user = await col.find_one_and_update(
        {"_id": _oid(user_id)},
        {"$set": update_data},
        return_document=True,
    )
    if not user:
        raise ApiError(status.NOT_FOUND, "User not found!")

    if {"name", "profile_image", "playStyle", "favoriteFormation"} & set(
        update_data.keys()
    ):
        await sync_author_profile_change(auth_id, user)

    if replaced_profile and old_profile_image:
        fire_and_forget(delete_media(old_profile_image))
    if replaced_game_plan and old_game_plan_image:
        fire_and_forget(delete_media(old_game_plan_image))

    return await populate_auth(user)  # type: ignore[return-value]


async def get_profile(user_data: AuthUserPayload) -> dict[str, Any]:
    user_id = user_data["userId"]
    auth_id = user_data["authId"]
    role = user_data.get("role")

    auth = await Auth.get_pymongo_collection().find_one({"_id": _oid(auth_id)})
    result = await _profile_collection(role).find_one({"_id": _oid(user_id)})

    if not auth or not result:
        raise ApiError(status.NOT_FOUND, "User not found")

    if auth.get("isBlocked"):
        raise ApiError(status.FORBIDDEN, "You are blocked. Contact support")

    return await populate_auth(result)  # type: ignore[return-value]


async def delete_my_account(payload: dict[str, Any]) -> None:
    email = payload.get("email")
    password = payload.get("password")

    auth = await Auth.get_pymongo_collection().find_one({"email": email})
    user = await User.get_pymongo_collection().find_one({"email": email})

    if not auth or not user:
        raise ApiError(status.NOT_FOUND, "User does not exist")
    if auth.get("password") and not await Auth.is_password_matched(
        password or "", auth["password"]
    ):
        raise ApiError(status.FORBIDDEN, "Password is incorrect")

    if user.get("profile_image"):
        fire_and_forget(delete_media(user["profile_image"]))
    if user.get("game_plan_image"):
        fire_and_forget(delete_media(user["game_plan_image"]))

    await Auth.get_pymongo_collection().delete_one({"_id": auth["_id"]})
    await User.get_pymongo_collection().delete_one({"_id": user["_id"]})
    await RedisService.ban_user(auth["_id"], 900)


def _oid(value: Any) -> PydanticObjectId:
    return PydanticObjectId(str(value))


class UserService:
    get_upload_signature = staticmethod(get_upload_signature)
    update_profile = staticmethod(update_profile)
    get_profile = staticmethod(get_profile)
    delete_my_account = staticmethod(delete_my_account)
