"""FastAPI Routers for User (/api/v1/giveaways) and Admin (/api/v1/admin/giveaways)."""

from fastapi import APIRouter, Depends, Request

from src.app.middleware.auth import auth
from src.app.middleware.limiter import create_limiter
from src.app.middleware.validate_request import validate_request
from src.app.module.giveaway.giveaway_controller import GiveawayController
from src.app.module.giveaway.giveaway_validation import GiveawayValidation
from src.config import config
from src.util.request_body import get_user

router = APIRouter()
admin_router = APIRouter()


def _user_rate_key(request: Request) -> str | None:
    user = get_user(request)
    return str(user["authId"]) if user and user.get("authId") else None


giveaway_enter_limiter = create_limiter(
    window_ms=60 * 1000,
    limit=15,
    key_func=_user_rate_key,
    message="Too many giveaway entry attempts. Please wait a moment.",
    name="giveaway_enter_user",
)

# User Giveaway Routes (/api/v1/giveaways)
router.add_api_route(
    "",
    GiveawayController.list_giveaways,
    methods=["GET"],
    dependencies=[Depends(auth(config.auth_level.user))],
    summary="List active, scheduled, and recent giveaways",
)
router.add_api_route(
    "/{id}",
    GiveawayController.get_giveaway_detail,
    methods=["GET"],
    dependencies=[Depends(auth(config.auth_level.user))],
    summary="Get giveaway detail, my entries, and winner card",
)
router.add_api_route(
    "/{id}/enter",
    GiveawayController.enter,
    methods=["POST"],
    dependencies=[
        Depends(auth(config.auth_level.user)),
        Depends(validate_request(GiveawayValidation.enter_giveaway)),
        Depends(giveaway_enter_limiter),
    ],
    summary="Atomically enter a giveaway using Sparks",
)
router.add_api_route(
    "/{id}/claim",
    GiveawayController.claim_prize,
    methods=["POST"],
    dependencies=[
        Depends(auth(config.auth_level.user)),
        Depends(validate_request(GiveawayValidation.claim_prize)),
    ],
    summary="Confirm receiving eFootball ID after winning a giveaway",
)

# Admin Giveaway Routes (/api/v1/admin/giveaways)
admin_only = [Depends(auth(config.auth_level.admin))]
super_admin_only = [Depends(auth(config.auth_level.super_admin))]

admin_router.add_api_route(
    "",
    GiveawayController.admin_list,
    methods=["GET"],
    dependencies=admin_only,
    summary="List all giveaways for admin dashboard",
)
admin_router.add_api_route(
    "/upload-signature",
    GiveawayController.admin_upload_signature,
    methods=["POST"],
    dependencies=admin_only,
    summary="Generate signed Cloudinary upload params for giveaway gameplan screenshots",
)
admin_router.add_api_route(
    "",
    GiveawayController.admin_create,
    methods=["POST"],
    dependencies=[
        *admin_only,
        Depends(validate_request(GiveawayValidation.create_giveaway)),
    ],
    summary="Create a new giveaway",
)
admin_router.add_api_route(
    "/{id}",
    GiveawayController.admin_detail,
    methods=["GET"],
    dependencies=admin_only,
    summary="Get giveaway analytics, top participants, and winner records",
)
admin_router.add_api_route(
    "/{id}",
    GiveawayController.admin_update,
    methods=["PATCH"],
    dependencies=[
        *admin_only,
        Depends(validate_request(GiveawayValidation.update_giveaway)),
    ],
    summary="Update giveaway details",
)
admin_router.add_api_route(
    "/{id}/publish",
    GiveawayController.admin_publish,
    methods=["POST"],
    dependencies=admin_only,
    summary="Publish draft giveaway to scheduled or active",
)
admin_router.add_api_route(
    "/{id}/end",
    GiveawayController.admin_end,
    methods=["POST"],
    dependencies=admin_only,
    summary="End an active giveaway early",
)
admin_router.add_api_route(
    "/{id}/cancel",
    GiveawayController.admin_cancel,
    methods=["POST"],
    dependencies=[
        *admin_only,
        Depends(validate_request(GiveawayValidation.cancel_giveaway)),
    ],
    summary="Cancel giveaway and atomically refund all Sparks",
)
admin_router.add_api_route(
    "/{id}/draw",
    GiveawayController.admin_draw,
    methods=["POST"],
    dependencies=admin_only,
    summary="Run CSPRNG winner draw for an ended giveaway",
)
admin_router.add_api_route(
    "/{id}/winners/{winnerId}/deliver",
    GiveawayController.admin_deliver,
    methods=["POST"],
    dependencies=[
        *admin_only,
        Depends(validate_request(GiveawayValidation.deliver_prize)),
    ],
    summary="Mark giveaway prize as delivered",
)
admin_router.add_api_route(
    "/{id}/winners/{winnerId}/revoke-redraw",
    GiveawayController.admin_revoke_redraw,
    methods=["POST"],
    dependencies=[
        *super_admin_only,
        Depends(validate_request(GiveawayValidation.revoke_winner)),
    ],
    summary="Revoke winner (Super Admin) and optionally draw replacement",
)
admin_router.add_api_route(
    "/{id}/winners/{winnerId}/retry-notify",
    GiveawayController.admin_retry_notify,
    methods=["POST"],
    dependencies=admin_only,
    summary="Retry winner badge, push, email, and chat delivery",
)
admin_router.add_api_route(
    "/{id}/winners/{winnerId}/chat",
    GiveawayController.admin_winner_chat,
    methods=["POST"],
    dependencies=[
        *admin_only,
        Depends(validate_request(GiveawayValidation.winner_chat)),
    ],
    summary="Send direct 1-to-1 message to giveaway winner",
)
admin_router.add_api_route(
    "/{id}/entries",
    GiveawayController.admin_entries,
    methods=["GET"],
    dependencies=admin_only,
    summary="List paginated giveaway entries",
)
admin_router.add_api_route(
    "/{id}/fraud-flags",
    GiveawayController.admin_fraud_flags,
    methods=["GET"],
    dependencies=admin_only,
    summary="List shared IP and shared device clusters for a giveaway",
)
admin_router.add_api_route(
    "/{id}/export.csv",
    GiveawayController.admin_export_csv,
    methods=["GET"],
    dependencies=admin_only,
    summary="Export giveaway entries as CSV",
)
