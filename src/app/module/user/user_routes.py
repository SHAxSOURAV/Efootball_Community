from fastapi import APIRouter, Depends

from src.app.middleware.auth import auth
from src.app.middleware.file_uploader import upload_file
from src.app.middleware.validate_request import validate_request
from src.app.module.user.user_controller import UserController
from src.app.module.user.user_validation import UserValidation
from src.config import config

router = APIRouter()

router.add_api_route(
    "/upload-signature",
    UserController.get_upload_signature,
    methods=["POST"],
    dependencies=[
        Depends(auth(config.auth_level.user)),
        Depends(validate_request(UserValidation.upload_signature)),
    ],
    summary="Generate signed Cloudinary upload params (512x512 profile / 10MB game plan)",
)
router.add_api_route(
    "/profile",
    UserController.get_profile,
    methods=["GET"],
    dependencies=[Depends(auth(config.auth_level.user))],
)
router.add_api_route(
    "/edit-profile",
    UserController.update_profile,
    methods=["PATCH"],
    dependencies=[
        Depends(auth(config.auth_level.user)),
        Depends(upload_file()),
    ],
)
router.add_api_route(
    "/delete-account",
    UserController.delete_my_account,
    methods=["DELETE"],
    dependencies=[Depends(auth(config.auth_level.user))],
)
router.add_api_route(
    "/me/activity-summary",
    UserController.get_activity_summary,
    methods=["GET"],
    dependencies=[Depends(auth(config.auth_level.user))],
    summary="Get parallel async counts for current user's posts, network, likes, and comments",
)
router.add_api_route(
    "/me/following",
    UserController.get_my_following,
    methods=["GET"],
    dependencies=[Depends(auth(config.auth_level.user))],
    summary="Get cursor-paginated list of players the current user follows",
)
router.add_api_route(
    "/me/followers",
    UserController.get_my_followers,
    methods=["GET"],
    dependencies=[Depends(auth(config.auth_level.user))],
    summary="Get cursor-paginated list of players following the current user",
)
router.add_api_route(
    "/{id}/public-profile",
    UserController.get_public_profile,
    methods=["GET"],
    dependencies=[Depends(auth(config.auth_level.user))],
    summary="Get public player profile with follower count and follow/block state",
)
router.add_api_route(
    "/{id}/follow",
    UserController.toggle_follow,
    methods=["POST"],
    dependencies=[Depends(auth(config.auth_level.user))],
    summary="Follow or unfollow a player",
)
router.add_api_route(
    "/{id}/block",
    UserController.toggle_block,
    methods=["POST"],
    dependencies=[Depends(auth(config.auth_level.user))],
    summary="Block or unblock a player",
)
