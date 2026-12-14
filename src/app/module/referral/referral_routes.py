"""FastAPI Routers for User (/api/v1/rewards) and Admin (/api/v1/admin/rewards)."""

from fastapi import APIRouter, Depends, Request

from src.app.middleware.auth import auth
from src.app.middleware.limiter import create_limiter
from src.app.middleware.validate_request import validate_request
from src.app.module.referral.referral_controller import ReferralController
from src.app.module.referral.referral_validation import ReferralValidation
from src.config import config
from src.util.request_body import get_user

router = APIRouter()
admin_router = APIRouter()


def _user_rate_key(request: Request) -> str | None:
    user = get_user(request)
    return str(user["authId"]) if user and user.get("authId") else None


daily_bonus_claim_limiter = create_limiter(
    window_ms=60 * 1000,
    limit=10,
    key_func=_user_rate_key,
    message="Too many daily bonus claim requests. Please wait a moment.",
    name="daily_bonus_claim",
)
referral_check_limiter = create_limiter(
    window_ms=60 * 1000,
    limit=30,
    key_func=_user_rate_key,
    message="Too many reward requests. Please slow down.",
    name="referral_check",
)

# User Rewards Routes (/api/v1/rewards)
router.add_api_route(
    "/referral/me",
    ReferralController.get_referral_me,
    methods=["GET"],
    dependencies=[
        Depends(auth(config.auth_level.user)),
        Depends(referral_check_limiter),
    ],
    summary="Get my referral code, campaign rules, and invited friends",
)
router.add_api_route(
    "/daily-bonus",
    ReferralController.get_daily_bonus,
    methods=["GET"],
    dependencies=[
        Depends(auth(config.auth_level.user)),
        Depends(referral_check_limiter),
    ],
    summary="Get daily bonus streak status and reward schedule",
)
router.add_api_route(
    "/daily-bonus/claim",
    ReferralController.post_claim_daily_bonus,
    methods=["POST"],
    dependencies=[
        Depends(auth(config.auth_level.user)),
        Depends(validate_request(ReferralValidation.claim_daily_bonus)),
        Depends(daily_bonus_claim_limiter),
    ],
    summary="Claim today's daily Sparks bonus",
)
router.add_api_route(
    "/promo/status",
    ReferralController.get_promo_status,
    methods=["GET"],
    dependencies=[
        Depends(auth(config.auth_level.user)),
        Depends(referral_check_limiter),
    ],
    summary="Get Home promotional Sparks config and today's progress",
)

# Admin Rewards Routes (/api/v1/admin/rewards)
admin_only = [Depends(auth(config.auth_level.admin))]

admin_router.add_api_route(
    "/referral/config",
    ReferralController.admin_get_referral_cfg,
    methods=["GET"],
    dependencies=admin_only,
    summary="Get referral campaign configuration",
)
admin_router.add_api_route(
    "/referral/config",
    ReferralController.admin_patch_referral_cfg,
    methods=["PATCH"],
    dependencies=[
        *admin_only,
        Depends(validate_request(ReferralValidation.update_referral_config)),
    ],
    summary="Update referral campaign configuration",
)
admin_router.add_api_route(
    "/referrals",
    ReferralController.admin_referrals_list,
    methods=["GET"],
    dependencies=admin_only,
    summary="List referrals and fraud review queue",
)
admin_router.add_api_route(
    "/referrals/{id}/approve",
    ReferralController.admin_referral_approve,
    methods=["POST"],
    dependencies=admin_only,
    summary="Approve a pending or flagged referral",
)
admin_router.add_api_route(
    "/referrals/{id}/clawback",
    ReferralController.admin_referral_clawback,
    methods=["POST"],
    dependencies=[
        *admin_only,
        Depends(validate_request(ReferralValidation.clawback_referral)),
    ],
    summary="Clawback referral rewards and optionally freeze shortfall",
)
admin_router.add_api_route(
    "/referral/domains",
    ReferralController.admin_domains_list,
    methods=["GET"],
    dependencies=admin_only,
    summary="List built-in and custom disposable email domain blocklist",
)
admin_router.add_api_route(
    "/referral/domains",
    ReferralController.admin_domains_add,
    methods=["POST"],
    dependencies=[
        *admin_only,
        Depends(validate_request(ReferralValidation.add_blocked_domain)),
    ],
    summary="Add domain to disposable email blocklist",
)
admin_router.add_api_route(
    "/referral/domains/{domain}",
    ReferralController.admin_domains_remove,
    methods=["DELETE"],
    dependencies=admin_only,
    summary="Remove domain from custom disposable email blocklist",
)
admin_router.add_api_route(
    "/daily-bonus/config",
    ReferralController.admin_get_daily_bonus_cfg,
    methods=["GET"],
    dependencies=admin_only,
    summary="Get daily bonus streak configuration",
)
admin_router.add_api_route(
    "/daily-bonus/config",
    ReferralController.admin_patch_daily_bonus_cfg,
    methods=["PATCH"],
    dependencies=[
        *admin_only,
        Depends(validate_request(ReferralValidation.update_daily_bonus_config)),
    ],
    summary="Update daily bonus streak configuration",
)
admin_router.add_api_route(
    "/daily-bonus/restore",
    ReferralController.admin_restore_streak,
    methods=["POST"],
    dependencies=[
        *admin_only,
        Depends(validate_request(ReferralValidation.restore_streak)),
    ],
    summary="Restore user daily streak or grant freeze credits",
)
admin_router.add_api_route(
    "/promo/config",
    ReferralController.admin_get_promo_cfg,
    methods=["GET"],
    dependencies=admin_only,
    summary="Get Home promotional Sparks configuration and today's stats",
)
admin_router.add_api_route(
    "/promo/config",
    ReferralController.admin_patch_promo_cfg,
    methods=["PATCH"],
    dependencies=[
        *admin_only,
        Depends(validate_request(ReferralValidation.update_promo_config)),
    ],
    summary="Update or toggle Home promotional Sparks configuration",
)
