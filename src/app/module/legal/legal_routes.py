from fastapi import APIRouter, Depends
from fastapi.responses import HTMLResponse

from src.app.middleware.auth import auth
from src.app.middleware.validate_request import validate_request
from src.app.module.legal.legal_controller import LegalController
from src.app.module.legal.legal_validation import LegalValidation
from src.config import config

# Mounted under /api/v1/legal
api_router = APIRouter()
api_router.add_api_route(
    "/active",
    LegalController.get_active_bundle,
    methods=["GET"],
    summary="Get both active Terms & Privacy policies in one cached call",
)
api_router.add_api_route(
    "/consent",
    LegalController.record_consent,
    methods=["POST"],
    dependencies=[
        Depends(auth(config.auth_level.user)),
        Depends(validate_request(LegalValidation.record_consent)),
    ],
    summary="Record authenticated user consent to a legal document version",
)
api_router.add_api_route(
    "/{doc_type}",
    LegalController.get_active_legal,
    methods=["GET"],
    summary="Get active legal document (public, cached)",
)

# Mounted under /api/v1/admin/legal
admin_router = APIRouter()
admin_router.add_api_route(
    "/{doc_type}",
    LegalController.publish_legal,
    methods=["POST"],
    dependencies=[
        Depends(auth(config.auth_level.super_admin)),
        Depends(validate_request(LegalValidation.publish_legal)),
    ],
    summary="Publish a new immutable legal document version (SUPER_ADMIN only)",
)
admin_router.add_api_route(
    "/{doc_type}/history",
    LegalController.get_legal_history,
    methods=["GET"],
    dependencies=[Depends(auth(config.auth_level.super_admin))],
    summary="Retrieve legal document version history (SUPER_ADMIN only)",
)

# Mounted at root for App Store / Google Play Store console HTML URLs
public_html_router = APIRouter(include_in_schema=False)
public_html_router.add_api_route(
    "/legal/{doc_type}",
    LegalController.render_legal_html,
    methods=["GET"],
    response_class=HTMLResponse,
)
public_html_router.add_api_route(
    "/privacy-policy",
    LegalController.render_privacy_policy_alias,
    methods=["GET"],
    response_class=HTMLResponse,
)
public_html_router.add_api_route(
    "/terms",
    LegalController.render_terms_alias,
    methods=["GET"],
    response_class=HTMLResponse,
)
public_html_router.add_api_route(
    "/account-deletion",
    LegalController.render_account_deletion_alias,
    methods=["GET"],
    response_class=HTMLResponse,
)
