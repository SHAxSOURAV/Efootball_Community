"""HTTP Request Controllers for User & Admin Giveaway Endpoints."""

from fastapi import Request
from fastapi.responses import JSONResponse, Response

from src.app.module.giveaway.giveaway_draw_service import (
    draw_giveaway_winners,
    revoke_and_redraw_winner,
)
from src.app.module.giveaway.giveaway_entry_service import (
    claim_giveaway_prize,
    enter_giveaway,
    get_user_giveaway_detail,
    list_user_giveaways,
)
from src.app.module.giveaway.giveaway_service import (
    cancel_giveaway_and_refund,
    create_giveaway,
    end_giveaway,
    export_giveaway_entries_csv,
    get_admin_giveaway_detail,
    get_gameplan_upload_signature,
    get_giveaway_fraud_flags,
    list_admin_giveaways,
    list_giveaway_entries,
    mark_prize_delivered,
    publish_giveaway,
    retry_winner_notify,
    send_winner_chat_message,
    update_giveaway,
)
from src.app.module.wallet.wallet_service import get_trusted_client_ip
from src.util.catch_async import catch_async
from src.util.http_status import status
from src.util.request_body import get_body, get_user
from src.util.send_response import send_response


@catch_async
async def list_giveaways(request: Request) -> JSONResponse:
    user = get_user(request)
    assert user is not None
    result = await list_user_giveaways(user, dict(request.query_params))
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Giveaways retrieved successfully",
            "data": result["data"],
            "meta": result["meta"],
        }
    )


@catch_async
async def get_giveaway_detail(request: Request) -> JSONResponse:
    user = get_user(request)
    assert user is not None
    result = await get_user_giveaway_detail(user, request.path_params["id"])
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Giveaway details retrieved",
            "data": result,
        }
    )


@catch_async
async def enter(request: Request) -> JSONResponse:
    user = get_user(request)
    assert user is not None
    ip = get_trusted_client_ip(request)
    ua = request.headers.get("user-agent", "")
    result = await enter_giveaway(
        user, request.path_params["id"], await get_body(request), ip, ua
    )
    return send_response(
        {
            "statusCode": status.CREATED if not result.get("replayed") else status.OK,
            "success": True,
            "message": "Giveaway entry confirmed",
            "data": result,
        }
    )


@catch_async
async def claim_prize(request: Request) -> JSONResponse:
    user = get_user(request)
    assert user is not None
    result = await claim_giveaway_prize(
        user, request.path_params["id"], await get_body(request)
    )
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Prize claim confirmed",
            "data": result,
        }
    )


@catch_async
async def admin_upload_signature(request: Request) -> JSONResponse:
    result = await get_gameplan_upload_signature()
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Upload signature generated",
            "data": result,
        }
    )


@catch_async
async def admin_list(request: Request) -> JSONResponse:
    result = await list_admin_giveaways(dict(request.query_params))
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Giveaways fetched",
            "data": result["data"],
            "meta": result["meta"],
        }
    )


@catch_async
async def admin_detail(request: Request) -> JSONResponse:
    result = await get_admin_giveaway_detail(request.path_params["id"])
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Giveaway analytics fetched",
            "data": result,
        }
    )


@catch_async
async def admin_create(request: Request) -> JSONResponse:
    admin = get_user(request)
    assert admin is not None
    result = await create_giveaway(admin, await get_body(request))
    return send_response(
        {
            "statusCode": status.CREATED,
            "success": True,
            "message": "Giveaway created",
            "data": result,
        }
    )


@catch_async
async def admin_update(request: Request) -> JSONResponse:
    admin = get_user(request)
    assert admin is not None
    result = await update_giveaway(
        admin, request.path_params["id"], await get_body(request)
    )
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Giveaway updated",
            "data": result,
        }
    )


@catch_async
async def admin_publish(request: Request) -> JSONResponse:
    admin = get_user(request)
    assert admin is not None
    result = await publish_giveaway(admin, request.path_params["id"])
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Giveaway published",
            "data": result,
        }
    )


@catch_async
async def admin_end(request: Request) -> JSONResponse:
    admin = get_user(request)
    assert admin is not None
    result = await end_giveaway(admin, request.path_params["id"])
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Giveaway ended",
            "data": result,
        }
    )


@catch_async
async def admin_cancel(request: Request) -> JSONResponse:
    admin = get_user(request)
    assert admin is not None
    result = await cancel_giveaway_and_refund(
        admin, request.path_params["id"], await get_body(request)
    )
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Giveaway cancelled and Sparks refunded",
            "data": result,
        }
    )


@catch_async
async def admin_draw(request: Request) -> JSONResponse:
    admin = get_user(request)
    assert admin is not None
    result = await draw_giveaway_winners(admin, request.path_params["id"])
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Winner draw completed",
            "data": result,
        }
    )


@catch_async
async def admin_deliver(request: Request) -> JSONResponse:
    admin = get_user(request)
    assert admin is not None
    result = await mark_prize_delivered(
        admin,
        request.path_params["id"],
        request.path_params["winnerId"],
        await get_body(request),
    )
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Prize marked as delivered",
            "data": result,
        }
    )


@catch_async
async def admin_revoke_redraw(request: Request) -> JSONResponse:
    admin = get_user(request)
    assert admin is not None
    result = await revoke_and_redraw_winner(
        admin,
        request.path_params["id"],
        request.path_params["winnerId"],
        await get_body(request),
    )
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Winner revoked",
            "data": result,
        }
    )


@catch_async
async def admin_retry_notify(request: Request) -> JSONResponse:
    admin = get_user(request)
    assert admin is not None
    result = await retry_winner_notify(
        admin, request.path_params["id"], request.path_params["winnerId"]
    )
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Winner notifications retried",
            "data": result,
        }
    )


@catch_async
async def admin_winner_chat(request: Request) -> JSONResponse:
    admin = get_user(request)
    assert admin is not None
    result = await send_winner_chat_message(
        admin,
        request.path_params["id"],
        request.path_params["winnerId"],
        await get_body(request),
    )
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Message sent to winner",
            "data": result,
        }
    )


@catch_async
async def admin_entries(request: Request) -> JSONResponse:
    result = await list_giveaway_entries(
        request.path_params["id"], dict(request.query_params)
    )
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Giveaway entries fetched",
            "data": result["data"],
            "meta": result["meta"],
        }
    )


@catch_async
async def admin_fraud_flags(request: Request) -> JSONResponse:
    result = await get_giveaway_fraud_flags(request.path_params["id"])
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Fraud flags computed",
            "data": result,
        }
    )


@catch_async
async def admin_export_csv(request: Request) -> Response:
    gid = request.path_params["id"]
    csv_body = await export_giveaway_entries_csv(gid)
    return Response(
        content=csv_body,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="giveaway-{gid}-entries.csv"'
        },
    )


class GiveawayController:
    list_giveaways = staticmethod(list_giveaways)
    get_giveaway_detail = staticmethod(get_giveaway_detail)
    enter = staticmethod(enter)
    claim_prize = staticmethod(claim_prize)
    admin_upload_signature = staticmethod(admin_upload_signature)
    admin_list = staticmethod(admin_list)
    admin_detail = staticmethod(admin_detail)
    admin_create = staticmethod(admin_create)
    admin_update = staticmethod(admin_update)
    admin_publish = staticmethod(admin_publish)
    admin_end = staticmethod(admin_end)
    admin_cancel = staticmethod(admin_cancel)
    admin_draw = staticmethod(admin_draw)
    admin_deliver = staticmethod(admin_deliver)
    admin_revoke_redraw = staticmethod(admin_revoke_redraw)
    admin_retry_notify = staticmethod(admin_retry_notify)
    admin_winner_chat = staticmethod(admin_winner_chat)
    admin_entries = staticmethod(admin_entries)
    admin_fraud_flags = staticmethod(admin_fraud_flags)
    admin_export_csv = staticmethod(admin_export_csv)
