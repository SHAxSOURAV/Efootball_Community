from fastapi import APIRouter, Depends, Request

from src.app.middleware.auth import auth
from src.app.middleware.limiter import create_limiter
from src.app.middleware.validate_request import validate_request
from src.app.module.wallet.wallet_controller import WalletController
from src.app.module.wallet.wallet_service import get_trusted_client_ip
from src.app.module.wallet.wallet_validation import WalletValidation
from src.config import config
from src.util.request_body import get_body, get_user

router = APIRouter()
admin_router = APIRouter()


def _user_rate_key(request: Request) -> str | None:
    user = get_user(request)
    return str(user["authId"]) if user and user.get("authId") else None


async def _device_rate_key(request: Request) -> str | None:
    body = await get_body(request)
    device_id = body.get("deviceId") if isinstance(body, dict) else None
    return str(device_id).strip() if device_id else None


def _ip_rate_key(request: Request) -> str:
    return get_trusted_client_ip(request)


topup_user_limiter = create_limiter(
    window_ms=60 * 60 * 1000,
    limit=5,
    key_func=_user_rate_key,
    message="Too many top-up requests from your account. Please try again in an hour.",
    name="topup_user",
)
topup_device_limiter = create_limiter(
    window_ms=60 * 60 * 1000,
    limit=5,
    key_func=_device_rate_key,
    message="Too many top-up requests from this device. Please try again in an hour.",
    name="topup_device",
)
topup_ip_limiter = create_limiter(
    window_ms=60 * 60 * 1000,
    limit=5,
    key_func=_ip_rate_key,
    message="Too many top-up requests from this network. Please try again later.",
    name="topup_ip",
)
config_update_user_limiter = create_limiter(
    window_ms=15 * 60 * 1000,
    limit=5,
    key_func=_user_rate_key,
    message="Too many bKash config update attempts. Please try again in 15 minutes.",
    name="wallet_config_update_user",
)
config_update_ip_limiter = create_limiter(
    window_ms=15 * 60 * 1000,
    limit=10,
    key_func=_ip_rate_key,
    message="Too many bKash config update attempts from this network. Please try again later.",
    name="wallet_config_update_ip",
)
withdraw_user_limiter = create_limiter(
    window_ms=24 * 60 * 60 * 1000,
    limit=3,
    key_func=_user_rate_key,
    message="Daily withdrawal request limit reached (3/day). Please try again tomorrow.",
    name="withdraw_user",
)
withdraw_device_limiter = create_limiter(
    window_ms=24 * 60 * 60 * 1000,
    limit=3,
    key_func=_device_rate_key,
    message="Daily withdrawal request limit reached on this device (3/day).",
    name="withdraw_device",
)
withdraw_ip_limiter = create_limiter(
    window_ms=24 * 60 * 60 * 1000,
    limit=3,
    key_func=_ip_rate_key,
    message="Daily withdrawal request limit reached from this network. Please try again later.",
    name="withdraw_ip",
)

# User Wallet & bKash Top-Up Routes (/api/v1/wallet)
router.add_api_route(
    "",
    WalletController.get_my_wallet,
    methods=["GET"],
    dependencies=[Depends(auth(config.auth_level.user))],
    summary="Get current COIN & Sparks balances, pending top-ups/withdraws, and immutable ledger",
)
router.add_api_route(
    "/topup",
    WalletController.submit_topup,
    methods=["POST"],
    dependencies=[
        Depends(auth(config.auth_level.user)),
        Depends(validate_request(WalletValidation.submit_topup)),
        Depends(topup_user_limiter),
        Depends(topup_device_limiter),
        Depends(topup_ip_limiter),
    ],
    summary="Submit a manual bKash top-up request with deviceId & idempotencyKey",
)
router.add_api_route(
    "/withdraw",
    WalletController.submit_withdraw,
    methods=["POST"],
    dependencies=[
        Depends(auth(config.auth_level.user)),
        Depends(validate_request(WalletValidation.submit_withdraw)),
        Depends(withdraw_user_limiter),
        Depends(withdraw_device_limiter),
        Depends(withdraw_ip_limiter),
    ],
    summary="Submit a manual bKash withdrawal request (holds COIN immediately)",
)
router.add_api_route(
    "/withdraw/{id}/cancel",
    WalletController.cancel_withdraw,
    methods=["POST"],
    dependencies=[Depends(auth(config.auth_level.user))],
    summary="Cancel your own pending withdrawal request and refund COIN immediately",
)

# Admin Coin Management Routes (/api/v1/admin/coins)
admin_only = [Depends(auth(config.auth_level.admin))]

admin_router.add_api_route(
    "/topups",
    WalletController.admin_list_topups,
    methods=["GET"],
    dependencies=admin_only,
    summary="List bKash top-up requests with status filter and fraud search",
)
admin_router.add_api_route(
    "/topups/{id}/approve",
    WalletController.admin_approve_topup,
    methods=["POST"],
    dependencies=[
        Depends(auth(config.auth_level.admin)),
        Depends(validate_request(WalletValidation.approve_topup)),
    ],
    summary="Atomically approve top-up (optionally edit coin amount) & credit ledger",
)
admin_router.add_api_route(
    "/topups/{id}/reject",
    WalletController.admin_reject_topup,
    methods=["POST"],
    dependencies=[
        Depends(auth(config.auth_level.admin)),
        Depends(validate_request(WalletValidation.reject_topup)),
    ],
    summary="Reject a pending bKash top-up request",
)
admin_router.add_api_route(
    "/topups/{id}/reopen",
    WalletController.admin_reopen_topup,
    methods=["POST"],
    dependencies=[
        Depends(auth(config.auth_level.admin)),
        Depends(validate_request(WalletValidation.reopen_topup)),
    ],
    summary="Reopen a mistakenly rejected or expired top-up request",
)
admin_router.add_api_route(
    "/topups/{id}/reverse",
    WalletController.admin_reverse_topup,
    methods=["POST"],
    dependencies=[
        Depends(auth(config.auth_level.admin)),
        Depends(validate_request(WalletValidation.reverse_topup)),
    ],
    summary="Reverse an approved top-up via immutable REVERSAL ledger entry",
)
admin_router.add_api_route(
    "/topups/{id}/reassign",
    WalletController.admin_reassign_topup,
    methods=["POST"],
    dependencies=[
        Depends(auth(config.auth_level.admin)),
        Depends(validate_request(WalletValidation.reassign_topup)),
    ],
    summary="Reassign a disputed pending TrxID to its rightful owner",
)
admin_router.add_api_route(
    "/adjust",
    WalletController.admin_adjust_balance,
    methods=["POST"],
    dependencies=[
        Depends(auth(config.auth_level.admin)),
        Depends(validate_request(WalletValidation.adjust_balance)),
    ],
    summary="Manual admin coin credit/debit adjustment with ledger audit trail",
)
admin_router.add_api_route(
    "/bans",
    WalletController.admin_list_bans,
    methods=["GET"],
    dependencies=admin_only,
    summary="List time-based and permanent fraud bans",
)
admin_router.add_api_route(
    "/bans",
    WalletController.admin_create_ban,
    methods=["POST"],
    dependencies=[
        Depends(auth(config.auth_level.admin)),
        Depends(validate_request(WalletValidation.create_ban)),
    ],
    summary="Apply a time-based or permanent fraud ban on user (and optional device_id)",
)
admin_router.add_api_route(
    "/bans/{id}/revoke",
    WalletController.admin_revoke_ban,
    methods=["POST"],
    dependencies=[
        Depends(auth(config.auth_level.admin)),
        Depends(validate_request(WalletValidation.unban)),
    ],
    summary="Revoke a fraud ban early while preserving audit history",
)
admin_router.add_api_route(
    "/reconcile",
    WalletController.admin_reconcile,
    methods=["POST"],
    dependencies=admin_only,
    summary="Verify SUM(ledger) == coinBalance and sparksBalance across all wallets",
)
admin_router.add_api_route(
    "/config",
    WalletController.admin_get_config,
    methods=["GET"],
    dependencies=admin_only,
    summary="Get active top-up bKash number & Sparks wallet settings",
)
admin_router.add_api_route(
    "/withdraws",
    WalletController.admin_list_withdraws,
    methods=["GET"],
    dependencies=admin_only,
    summary="List bKash withdraw requests with status filter and fraud search",
)
admin_router.add_api_route(
    "/withdraws/{id}/approve",
    WalletController.admin_approve_withdraw,
    methods=["POST"],
    dependencies=[
        Depends(auth(config.auth_level.admin)),
        Depends(validate_request(WalletValidation.approve_withdraw)),
    ],
    summary="Approve a pending withdraw request after sending bKash & recording unique payoutTrxId",
)
admin_router.add_api_route(
    "/withdraws/{id}/reject",
    WalletController.admin_reject_withdraw,
    methods=["POST"],
    dependencies=[
        Depends(auth(config.auth_level.admin)),
        Depends(validate_request(WalletValidation.reject_withdraw)),
    ],
    summary="Reject a pending withdraw request and refund held COIN",
)
admin_router.add_api_route(
    "/config",
    WalletController.admin_update_config,
    methods=["PATCH"],
    dependencies=[
        Depends(auth(config.auth_level.super_admin)),
        Depends(config_update_user_limiter),
        Depends(config_update_ip_limiter),
        Depends(validate_request(WalletValidation.update_config)),
    ],
    summary="Update receiving bKash number or withdraw mode from dashboard (SUPER_ADMIN only)",
)
