from fastapi import APIRouter, Depends

from src.app.middleware.auth import auth
from src.app.module.feedback.feedback_controller import FeedbackController
from src.config import config

router = APIRouter()

user_only = [Depends(auth(config.auth_level.user))]
admin_only = [Depends(auth(config.auth_level.admin))]

router.add_api_route(
    "/flow",
    FeedbackController.get_feedback_flow,
    methods=["GET"],
    dependencies=user_only,
)
router.add_api_route(
    "/upload-signature",
    FeedbackController.get_upload_signature,
    methods=["POST"],
    dependencies=user_only,
)
router.add_api_route(
    "/post-feedback",
    FeedbackController.post_feedback,
    methods=["POST"],
    dependencies=[Depends(auth(config.auth_level.user, False))],
)
router.add_api_route(
    "/public",
    FeedbackController.list_public_feedbacks,
    methods=["GET"],
    dependencies=user_only,
)
router.add_api_route(
    "/my",
    FeedbackController.get_my_feedback,
    methods=["GET"],
    dependencies=user_only,
)
router.add_api_route(
    "/get-feedback",
    FeedbackController.get_feedback,
    methods=["GET"],
    dependencies=user_only,
)
router.add_api_route(
    "/get-all-feedbacks",
    FeedbackController.get_all_feedbacks,
    methods=["GET"],
    dependencies=user_only,
)
router.add_api_route(
    "/{feedback_id}/vote",
    FeedbackController.toggle_vote,
    methods=["POST"],
    dependencies=user_only,
)
router.add_api_route(
    "/update-feedback-with-reply",
    FeedbackController.update_feedback_with_reply,
    methods=["PATCH"],
    dependencies=admin_only,
)
router.add_api_route(
    "/delete-feedback",
    FeedbackController.delete_feedback,
    methods=["DELETE"],
    dependencies=user_only,
)
