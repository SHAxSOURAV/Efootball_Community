"""HTTP Request Controllers for User & Admin Referral & Daily Bonus Endpoints."""

from fastapi import Request
from fastapi.responses import JSONResponse

from src.app.module.referral.daily_bonus_service import (
    admin_get_daily_bonus_config,
    admin_restore_user_streak,
    admin_update_daily_bonus_config,
    claim_daily_bonus,
    get_daily_bonus_status,
)
from src.app.module.referral.promo_sparks_service import (
    admin_get_promo_config_with_stats,
    admin_update_promo_config,
    get_user_promo_status,
)
from src.app.module.referral.referral_service import (
    admin_add_blocked_domain,
    admin_approve_referral,
    admin_clawback_referral,
    admin_list_blocked_domains,
    admin_list_referrals,
    admin_remove_blocked_domain,
    admin_update_referral_config,
    get_my_referral_summary,
    get_or_create_referral_config,
)
from src.app.module.wallet.wallet_service import get_trusted_client_ip
from src.util.catch_async import catch_async
from src.util.http_status import status
from src.util.request_body import get_body, get_user
from src.util.send_response import send_response
from src.util.serialize import serialize


@catch_async
async def get_referral_me(request: Request) -> JSONResponse:
    user = get_user(request)
    assert user is not None
    result = await get_my_referral_summary(user)
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Referral summary retrieved",
            "data": result,
        }
    )


@catch_async
async def get_daily_bonus(request: Request) -> JSONResponse:
    user = get_user(request)
    assert user is not None
    result = await get_daily_bonus_status(user)
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Daily bonus status retrieved",
            "data": result,
        }
    )


@catch_async
async def post_claim_daily_bonus(request: Request) -> JSONResponse:
    user = get_user(request)
    assert user is not None
    body = await get_body(request)
    ip = get_trusted_client_ip(request)
    result = await claim_daily_bonus(user, body.get("deviceId"), ip)
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": f"Claimed +{result['rewardSparks']} Sparks!",
            "data": result,
        }
    )


@catch_async
async def admin_get_referral_cfg(request: Request) -> JSONResponse:
    cfg = await get_or_create_referral_config()
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Referral config fetched",
            "data": serialize(cfg),
        }
    )


@catch_async
async def admin_patch_referral_cfg(request: Request) -> JSONResponse:
    admin = get_user(request)
    assert admin is not None
    result = await admin_update_referral_config(admin, await get_body(request))
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Referral config updated",
            "data": result,
        }
    )


@catch_async
async def admin_referrals_list(request: Request) -> JSONResponse:
    result = await admin_list_referrals(dict(request.query_params))
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Referrals fetched",
            "data": result["data"],
            "meta": result["meta"],
        }
    )


@catch_async
async def admin_referral_approve(request: Request) -> JSONResponse:
    admin = get_user(request)
    assert admin is not None
    result = await admin_approve_referral(admin, request.path_params["id"])
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Referral approved and Sparks credited",
            "data": result,
        }
    )


@catch_async
async def admin_referral_clawback(request: Request) -> JSONResponse:
    admin = get_user(request)
    assert admin is not None
    body = await get_body(request)
    result = await admin_clawback_referral(
        admin, request.path_params["id"], str(body["reason"])
    )
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Referral clawed back",
            "data": result,
        }
    )


@catch_async
async def admin_domains_list(request: Request) -> JSONResponse:
    result = await admin_list_blocked_domains()
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Disposable email blocklist fetched",
            "data": result,
        }
    )


@catch_async
async def admin_domains_add(request: Request) -> JSONResponse:
    admin = get_user(request)
    assert admin is not None
    body = await get_body(request)
    result = await admin_add_blocked_domain(admin, str(body["domain"]))
    return send_response(
        {
            "statusCode": status.CREATED,
            "success": True,
            "message": "Domain added to disposable blocklist",
            "data": result,
        }
    )


@catch_async
async def admin_domains_remove(request: Request) -> JSONResponse:
    admin = get_user(request)
    assert admin is not None
    result = await admin_remove_blocked_domain(admin, request.path_params["domain"])
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Domain removed from disposable blocklist",
            "data": result,
        }
    )


@catch_async
async def admin_get_daily_bonus_cfg(request: Request) -> JSONResponse:
    result = await admin_get_daily_bonus_config()
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Daily bonus config fetched",
            "data": result,
        }
    )


@catch_async
async def admin_patch_daily_bonus_cfg(request: Request) -> JSONResponse:
    admin = get_user(request)
    assert admin is not None
    result = await admin_update_daily_bonus_config(admin, await get_body(request))
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Daily bonus config updated",
            "data": result,
        }
    )


@catch_async
async def admin_restore_streak(request: Request) -> JSONResponse:
    admin = get_user(request)
    assert admin is not None
    result = await admin_restore_user_streak(admin, await get_body(request))
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "User daily streak updated",
            "data": result,
        }
    )


@catch_async
async def get_promo_status(request: Request) -> JSONResponse:
    user = get_user(request)
    assert user is not None
    result = await get_user_promo_status(str(user["authId"]))
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Home promo Sparks status retrieved",
            "data": result,
        }
    )


@catch_async
async def admin_get_promo_cfg(request: Request) -> JSONResponse:
    result = await admin_get_promo_config_with_stats()
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Promo Sparks config fetched",
            "data": result,
        }
    )


@catch_async
async def admin_patch_promo_cfg(request: Request) -> JSONResponse:
    admin = get_user(request)
    assert admin is not None
    result = await admin_update_promo_config(admin, await get_body(request))
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Promo Sparks config updated",
            "data": result,
        }
    )


class ReferralController:
    get_referral_me = staticmethod(get_referral_me)
    get_daily_bonus = staticmethod(get_daily_bonus)
    post_claim_daily_bonus = staticmethod(post_claim_daily_bonus)
    get_promo_status = staticmethod(get_promo_status)
    admin_get_referral_cfg = staticmethod(admin_get_referral_cfg)
    admin_patch_referral_cfg = staticmethod(admin_patch_referral_cfg)
    admin_referrals_list = staticmethod(admin_referrals_list)
    admin_referral_approve = staticmethod(admin_referral_approve)
    admin_referral_clawback = staticmethod(admin_referral_clawback)
    admin_domains_list = staticmethod(admin_domains_list)
    admin_domains_add = staticmethod(admin_domains_add)
    admin_domains_remove = staticmethod(admin_domains_remove)
    admin_get_daily_bonus_cfg = staticmethod(admin_get_daily_bonus_cfg)
    admin_patch_daily_bonus_cfg = staticmethod(admin_patch_daily_bonus_cfg)
    admin_restore_streak = staticmethod(admin_restore_streak)
    admin_get_promo_cfg = staticmethod(admin_get_promo_cfg)
    admin_patch_promo_cfg = staticmethod(admin_patch_promo_cfg)
