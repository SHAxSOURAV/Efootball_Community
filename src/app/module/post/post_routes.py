from fastapi import APIRouter, Depends

from src.app.middleware.auth import auth
from src.app.middleware.validate_request import validate_request
from src.app.module.post.post_controller import PostController
from src.app.module.post.post_validation import PostValidation
from src.config import config

router = APIRouter()

router.add_api_route(
    "/upload-signature",
    PostController.get_upload_signature,
    methods=["POST"],
    dependencies=[
        Depends(auth(config.auth_level.user)),
        Depends(validate_request(PostValidation.upload_signature)),
    ],
    summary="Generate signed Cloudinary upload params for HD post photos",
)
router.add_api_route(
    "",
    PostController.create_post,
    methods=["POST"],
    dependencies=[
        Depends(auth(config.auth_level.user)),
        Depends(validate_request(PostValidation.create_post)),
    ],
    summary="Create a new community post",
)
router.add_api_route(
    "",
    PostController.get_feed,
    methods=["GET"],
    dependencies=[Depends(auth(config.auth_level.user))],
    summary="Retrieve paginated community posts with search and tag filters",
)
router.add_api_route(
    "/me/posts",
    PostController.get_my_posts,
    methods=["GET"],
    dependencies=[Depends(auth(config.auth_level.user))],
    summary="Get cursor-paginated posts authored by the current user",
)
router.add_api_route(
    "/me/liked",
    PostController.get_liked_posts,
    methods=["GET"],
    dependencies=[Depends(auth(config.auth_level.user))],
    summary="Get cursor-paginated posts liked by the current user",
)
router.add_api_route(
    "/me/commented",
    PostController.get_commented_posts,
    methods=["GET"],
    dependencies=[Depends(auth(config.auth_level.user))],
    summary="Get cursor-paginated unique posts commented on by the current user",
)
router.add_api_route(
    "/comments/{commentId}/replies",
    PostController.get_comment_replies,
    methods=["GET"],
    dependencies=[Depends(auth(config.auth_level.user))],
    summary="Get paginated replies for a top-level comment",
)
router.add_api_route(
    "/comments/{commentId}/reaction",
    PostController.toggle_comment_reaction,
    methods=["POST"],
    dependencies=[
        Depends(auth(config.auth_level.user)),
        Depends(validate_request(PostValidation.react_comment)),
    ],
    summary="Toggle like or dislike reaction on a comment",
)
router.add_api_route(
    "/comments/{commentId}",
    PostController.delete_comment,
    methods=["DELETE"],
    dependencies=[Depends(auth(config.auth_level.user))],
    summary="Soft-delete a comment (by comment author, post owner, or moderator)",
)
router.add_api_route(
    "/{id}",
    PostController.get_post_by_id,
    methods=["GET"],
    dependencies=[Depends(auth(config.auth_level.user))],
    summary="Get a single post by ID",
)
router.add_api_route(
    "/{id}",
    PostController.update_post,
    methods=["PATCH"],
    dependencies=[
        Depends(auth(config.auth_level.user)),
        Depends(validate_request(PostValidation.update_post)),
    ],
    summary="Edit own post",
)
router.add_api_route(
    "/{id}",
    PostController.delete_post,
    methods=["DELETE"],
    dependencies=[Depends(auth(config.auth_level.user))],
    summary="Soft-delete a post",
)
router.add_api_route(
    "/{id}/report",
    PostController.report_post,
    methods=["POST"],
    dependencies=[
        Depends(auth(config.auth_level.user)),
        Depends(validate_request(PostValidation.report_post)),
    ],
    summary="Report a post for moderation",
)
router.add_api_route(
    "/{id}/like",
    PostController.toggle_like,
    methods=["POST"],
    dependencies=[Depends(auth(config.auth_level.user))],
    summary="Toggle like on a post",
)
router.add_api_route(
    "/{id}/comments",
    PostController.get_comments,
    methods=["GET"],
    dependencies=[Depends(auth(config.auth_level.user))],
    summary="Get paginated comments for a post",
)
router.add_api_route(
    "/{id}/comments",
    PostController.add_comment,
    methods=["POST"],
    dependencies=[
        Depends(auth(config.auth_level.user)),
        Depends(validate_request(PostValidation.create_comment)),
    ],
    summary="Add a comment to a post",
)
