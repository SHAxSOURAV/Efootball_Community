from fastapi import Request
from fastapi.responses import JSONResponse

from src.app.module.wallet.wallet_service import (
    WalletService,
    get_trusted_client_ip,
)
from src.error.api_error import ApiError
from src.util.catch_async import catch_async
from src.util.http_status import status
from src.util.request_body import get_body, get_user
from src.util.send_response import send_response


@catch_async
async def get_my_wallet(request: Request) -> JSONResponse:
    user = get_user(request)
    if not user:
        raise ApiError(status.UNAUTHORIZED, "Unauthorized")
    currency_filter = request.query_params.get("currency")
    result = await WalletService.get_my_wallet(user, currency_filter=currency_filter)
    return send_response(
        {
            "statusCode": 200,
            "success": True,
            "message": "Wallet retrieved successfully",
            "data": result,
        }
    )


@catch_async
async def submit_topup(request: Request) -> JSONResponse:
    user = get_user(request)
    if not user:
        raise ApiError(status.UNAUTHORIZED, "Unauthorized")
    ip_address = get_trusted_client_ip(request)
    result = await WalletService.submit_topup(user, await get_body(request), ip_address)
    return send_response(
        {
            "statusCode": 201,
            "success": True,
            "message": "bKash top-up request submitted for review",
            "data": result,
        }
    )


@catch_async
async def admin_list_topups(request: Request) -> JSONResponse:
    result = await WalletService.admin_list_topups(dict(request.query_params))
    return send_response(
        {
            "statusCode": 200,
            "success": True,
            "message": "Top-up requests retrieved successfully",
            "data": result["data"],
            "meta": result["meta"],
        }
    )


@catch_async
async def admin_approve_topup(request: Request) -> JSONResponse:
    admin = get_user(request)
    if not admin:
        raise ApiError(status.UNAUTHORIZED, "Unauthorized")
    req_id = request.path_params.get("id", "")
    result = await WalletService.admin_approve_topup(
        admin, req_id, await get_body(request)
    )
    return send_response(
        {
            "statusCode": 200,
            "success": True,
            "message": "Top-up approved and wallet credited",
            "data": result,
        }
    )


@catch_async
async def admin_reject_topup(request: Request) -> JSONResponse:
    admin = get_user(request)
    if not admin:
        raise ApiError(status.UNAUTHORIZED, "Unauthorized")
    req_id = request.path_params.get("id", "")
    result = await WalletService.admin_reject_topup(
        admin, req_id, await get_body(request)
    )
    return send_response(
        {
            "statusCode": 200,
            "success": True,
            "message": "Top-up request rejected",
            "data": result,
        }
    )


@catch_async
async def admin_reopen_topup(request: Request) -> JSONResponse:
    admin = get_user(request)
    if not admin:
        raise ApiError(status.UNAUTHORIZED, "Unauthorized")
    req_id = request.path_params.get("id", "")
    result = await WalletService.admin_reopen_topup(
        admin, req_id, await get_body(request)
    )
    return send_response(
        {
            "statusCode": 200,
            "success": True,
            "message": "Top-up request reopened",
            "data": result,
        }
    )


@catch_async
async def admin_reverse_topup(request: Request) -> JSONResponse:
    admin = get_user(request)
    if not admin:
        raise ApiError(status.UNAUTHORIZED, "Unauthorized")
    req_id = request.path_params.get("id", "")
    result = await WalletService.admin_reverse_topup(
        admin, req_id, await get_body(request)
    )
    return send_response(
        {
            "statusCode": 200,
            "success": True,
            "message": "Top-up reversed",
            "data": result,
        }
    )


@catch_async
async def admin_reassign_topup(request: Request) -> JSONResponse:
    admin = get_user(request)
    if not admin:
        raise ApiError(status.UNAUTHORIZED, "Unauthorized")
    req_id = request.path_params.get("id", "")
    result = await WalletService.admin_reassign_topup(
        admin, req_id, await get_body(request)
    )
    return send_response(
        {
            "statusCode": 200,
            "success": True,
            "message": "Top-up request reassigned",
            "data": result,
        }
    )


@catch_async
async def admin_adjust_balance(request: Request) -> JSONResponse:
    admin = get_user(request)
    if not admin:
        raise ApiError(status.UNAUTHORIZED, "Unauthorized")
    result = await WalletService.admin_adjust_balance(admin, await get_body(request))
    return send_response(
        {
            "statusCode": 200,
            "success": True,
            "message": "Wallet balance adjusted",
            "data": result,
        }
    )


@catch_async
async def admin_list_bans(request: Request) -> JSONResponse:
    result = await WalletService.admin_list_bans(dict(request.query_params))
    return send_response(
        {
            "statusCode": 200,
            "success": True,
            "message": "Coin bans retrieved successfully",
            "data": result["data"],
            "meta": result["meta"],
        }
    )


@catch_async
async def admin_create_ban(request: Request) -> JSONResponse:
    admin = get_user(request)
    if not admin:
        raise ApiError(status.UNAUTHORIZED, "Unauthorized")
    result = await WalletService.admin_create_ban(admin, await get_body(request))
    return send_response(
        {
            "statusCode": 201,
            "success": True,
            "message": "Fraud ban applied",
            "data": result,
        }
    )


@catch_async
async def admin_revoke_ban(request: Request) -> JSONResponse:
    admin = get_user(request)
    if not admin:
        raise ApiError(status.UNAUTHORIZED, "Unauthorized")
    ban_id = request.path_params.get("id", "")
    result = await WalletService.admin_revoke_ban(
        admin, ban_id, await get_body(request)
    )
    return send_response(
        {
            "statusCode": 200,
            "success": True,
            "message": "Ban revoked",
            "data": result,
        }
    )


@catch_async
async def admin_reconcile(request: Request) -> JSONResponse:
    result = await WalletService.reconcile_wallets_and_ledgers()
    return send_response(
        {
            "statusCode": 200,
            "success": True,
            "message": "Wallet reconciliation completed",
            "data": result,
        }
    )


@catch_async
async def admin_get_config(request: Request) -> JSONResponse:
    result = await WalletService.admin_get_config()
    return send_response(
        {
            "statusCode": 200,
            "success": True,
            "message": "Wallet config retrieved successfully",
            "data": result,
        }
    )


@catch_async
async def submit_withdraw(request: Request) -> JSONResponse:
    user = get_user(request)
    if not user:
        raise ApiError(status.UNAUTHORIZED, "Unauthorized")
    ip_address = get_trusted_client_ip(request)
    result = await WalletService.submit_withdraw(user, await get_body(request), ip_address)
    return send_response(
        {
            "statusCode": 201,
            "success": True,
            "message": "bKash withdrawal request submitted",
            "data": result,
        }
    )


@catch_async
async def cancel_withdraw(request: Request) -> JSONResponse:
    user = get_user(request)
    if not user:
        raise ApiError(status.UNAUTHORIZED, "Unauthorized")
    req_id = request.path_params.get("id", "")
    result = await WalletService.cancel_withdraw(user, req_id)
    return send_response(
        {
            "statusCode": 200,
            "success": True,
            "message": "Withdrawal request cancelled and refunded",
            "data": result,
        }
    )


@catch_async
async def admin_list_withdraws(request: Request) -> JSONResponse:
    result = await WalletService.admin_list_withdraws(dict(request.query_params))
    return send_response(
        {
            "statusCode": 200,
            "success": True,
            "message": "Withdraw requests retrieved successfully",
            "data": result["data"],
            "meta": result["meta"],
        }
    )


@catch_async
async def admin_approve_withdraw(request: Request) -> JSONResponse:
    admin = get_user(request)
    if not admin:
        raise ApiError(status.UNAUTHORIZED, "Unauthorized")
    req_id = request.path_params.get("id", "")
    result = await WalletService.admin_approve_withdraw(
        admin, req_id, await get_body(request)
    )
    return send_response(
        {
            "statusCode": 200,
            "success": True,
            "message": "Withdraw request approved",
            "data": result,
        }
    )


@catch_async
async def admin_reject_withdraw(request: Request) -> JSONResponse:
    admin = get_user(request)
    if not admin:
        raise ApiError(status.UNAUTHORIZED, "Unauthorized")
    req_id = request.path_params.get("id", "")
    result = await WalletService.admin_reject_withdraw(
        admin, req_id, await get_body(request)
    )
    return send_response(
        {
            "statusCode": 200,
            "success": True,
            "message": "Withdraw request rejected and refunded",
            "data": result,
        }
    )


@catch_async
async def admin_update_config(request: Request) -> JSONResponse:
    admin = get_user(request)
    if not admin:
        raise ApiError(status.UNAUTHORIZED, "Unauthorized")
    ip_address = get_trusted_client_ip(request)
    user_agent = request.headers.get("user-agent", "")[:512]
    result = await WalletService.admin_update_config(
        admin,
        await get_body(request),
        ip_address=ip_address,
        user_agent=user_agent,
    )
    return send_response(
        {
            "statusCode": 200,
            "success": True,
            "message": "Wallet configuration updated",
            "data": result,
        }
    )


class WalletController:
    get_my_wallet = staticmethod(get_my_wallet)
    submit_topup = staticmethod(submit_topup)
    submit_withdraw = staticmethod(submit_withdraw)
    cancel_withdraw = staticmethod(cancel_withdraw)
    admin_list_topups = staticmethod(admin_list_topups)
    admin_approve_topup = staticmethod(admin_approve_topup)
    admin_reject_topup = staticmethod(admin_reject_topup)
    admin_reopen_topup = staticmethod(admin_reopen_topup)
    admin_reverse_topup = staticmethod(admin_reverse_topup)
    admin_reassign_topup = staticmethod(admin_reassign_topup)
    admin_list_withdraws = staticmethod(admin_list_withdraws)
    admin_approve_withdraw = staticmethod(admin_approve_withdraw)
    admin_reject_withdraw = staticmethod(admin_reject_withdraw)
    admin_adjust_balance = staticmethod(admin_adjust_balance)
    admin_list_bans = staticmethod(admin_list_bans)
    admin_create_ban = staticmethod(admin_create_ban)
    admin_revoke_ban = staticmethod(admin_revoke_ban)
    admin_reconcile = staticmethod(admin_reconcile)
    admin_get_config = staticmethod(admin_get_config)
    admin_update_config = staticmethod(admin_update_config)
