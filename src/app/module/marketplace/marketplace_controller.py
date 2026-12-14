from fastapi import Request

from src.app.module.marketplace import (
    marketplace_chat_service,
    marketplace_escrow_service,
    marketplace_resolution_service,
    marketplace_review_service,
    marketplace_service,
)
from src.util.catch_async import catch_async
from src.util.http_status import status
from src.util.request_body import get_body, get_user
from src.util.send_response import send_response


@catch_async
async def get_upload_signature(request: Request):
    res = await marketplace_service.get_upload_signature()
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Marketplace upload signature issued",
            "data": res,
        }
    )


@catch_async
async def get_protection_rules(request: Request):
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Marketplace protection rules retrieved",
            "data": marketplace_service.get_protection_rules(),
        }
    )


@catch_async
async def create_listing(request: Request):
    user = get_user(request)
    assert user is not None
    body = await get_body(request)
    res = await marketplace_service.create_listing(user, body)
    return send_response(
        {
            "statusCode": status.CREATED,
            "success": True,
            "message": "Listing published successfully",
            "data": res,
        }
    )


@catch_async
async def list_marketplace(request: Request):
    res = await marketplace_service.list_marketplace(dict(request.query_params))
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Marketplace listings retrieved",
            "data": res["data"],
            "meta": {**res["meta"], "engine": res.get("engine", "mongodb")},
        }
    )


@catch_async
async def get_my_listings(request: Request):
    user = get_user(request)
    assert user is not None
    res = await marketplace_service.get_my_listings(user, dict(request.query_params))
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Your listings retrieved",
            "data": res["data"],
            "meta": res["meta"],
        }
    )


@catch_async
async def get_listing_detail(request: Request):
    listing_id = request.path_params["listing_id"]
    res = await marketplace_service.get_listing_detail(listing_id)
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Listing detail retrieved",
            "data": res,
        }
    )


@catch_async
async def update_listing(request: Request):
    user = get_user(request)
    assert user is not None
    listing_id = request.path_params["listing_id"]
    body = await get_body(request)
    res = await marketplace_service.update_listing(user, listing_id, body)
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Listing updated successfully",
            "data": res,
        }
    )


@catch_async
async def start_or_get_thread(request: Request):
    user = get_user(request)
    assert user is not None
    listing_id = request.path_params["listing_id"]
    body = await get_body(request)
    res = await marketplace_chat_service.start_or_get_thread(
        user, listing_id, body.get("initialMessage")
    )
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Trade conversation ready",
            "data": res,
        }
    )


@catch_async
async def list_my_threads(request: Request):
    user = get_user(request)
    assert user is not None
    res = await marketplace_chat_service.list_my_threads(user, dict(request.query_params))
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Trade conversations retrieved",
            "data": res["data"],
            "meta": res["meta"],
        }
    )


@catch_async
async def get_thread_messages(request: Request):
    user = get_user(request)
    assert user is not None
    thread_id = request.path_params["thread_id"]
    res = await marketplace_chat_service.get_thread_messages(
        user, thread_id, dict(request.query_params)
    )
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Trade messages retrieved",
            "data": res,
        }
    )


@catch_async
async def send_trade_message(request: Request):
    user = get_user(request)
    assert user is not None
    thread_id = request.path_params["thread_id"]
    body = await get_body(request)
    res = await marketplace_chat_service.send_trade_message(user, thread_id, body)
    return send_response(
        {
            "statusCode": status.CREATED,
            "success": True,
            "message": "Message sent",
            "data": res,
        }
    )


@catch_async
async def create_offer(request: Request):
    user = get_user(request)
    assert user is not None
    thread_id = request.path_params["thread_id"]
    body = await get_body(request)
    res = await marketplace_escrow_service.create_offer(user, thread_id, body)
    return send_response(
        {
            "statusCode": status.CREATED,
            "success": True,
            "message": "Offer sent to buyer",
            "data": res,
        }
    )


@catch_async
async def edit_offer(request: Request):
    user = get_user(request)
    assert user is not None
    offer_id = request.path_params["offer_id"]
    body = await get_body(request)
    res = await marketplace_escrow_service.edit_offer(user, offer_id, body)
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Offer updated",
            "data": res,
        }
    )


@catch_async
async def accept_offer(request: Request):
    user = get_user(request)
    assert user is not None
    offer_id = request.path_params["offer_id"]
    body = await get_body(request)
    res = await marketplace_escrow_service.accept_offer(user, offer_id, body)
    return send_response(
        {
            "statusCode": status.CREATED,
            "success": True,
            "message": "Offer accepted and coins held in escrow",
            "data": res,
        }
    )


@catch_async
async def deliver_order(request: Request):
    user = get_user(request)
    assert user is not None
    order_id = request.path_params["order_id"]
    body = await get_body(request)
    res = await marketplace_escrow_service.mark_order_delivered(user, order_id, body)
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Order marked delivered. 10-hour confirmation window started.",
            "data": res,
        }
    )


@catch_async
async def confirm_order(request: Request):
    user = get_user(request)
    assert user is not None
    order_id = request.path_params["order_id"]
    res = await marketplace_escrow_service.confirm_order_delivery(user, order_id)
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Escrow released to seller",
            "data": res,
        }
    )


@catch_async
async def dispute_order(request: Request):
    user = get_user(request)
    assert user is not None
    order_id = request.path_params["order_id"]
    body = await get_body(request)
    res = await marketplace_resolution_service.dispute_order(user, order_id, body["reason"])
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Dispute opened and auto-release paused. Admin notified.",
            "data": res,
        }
    )


@catch_async
async def upsert_review(request: Request):
    user = get_user(request)
    assert user is not None
    target_auth_id = request.path_params["target_auth_id"]
    body = await get_body(request)
    res = await marketplace_review_service.upsert_lifetime_review(
        user, target_auth_id, body
    )
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Review updated" if res.get("wasEdited") else "Review submitted",
            "data": res,
        }
    )


@catch_async
async def get_user_reviews(request: Request):
    user = get_user(request)
    target_auth_id = request.path_params["target_auth_id"]
    page = int(request.query_params.get("page") or 1)
    limit = int(request.query_params.get("limit") or 20)
    res = await marketplace_review_service.get_reviews_for_user(
        target_auth_id,
        viewer_auth_id=str(user["authId"]) if user else None,
        page=page,
        limit=limit,
    )
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Marketplace reviews retrieved",
            "data": res,
        }
    )


@catch_async
async def admin_list_threads(request: Request):
    res = await marketplace_chat_service.admin_list_threads(dict(request.query_params))
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Admin marketplace threads retrieved",
            "data": res["data"],
            "meta": res["meta"],
        }
    )


@catch_async
async def admin_resolve_order(request: Request):
    admin = get_user(request)
    assert admin is not None
    order_id = request.path_params["order_id"]
    body = await get_body(request)
    res = await marketplace_resolution_service.admin_resolve_order(admin, order_id, body)
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Escrow order resolved by admin",
            "data": res,
        }
    )


class MarketplaceController:
    get_upload_signature = staticmethod(get_upload_signature)
    get_protection_rules = staticmethod(get_protection_rules)
    create_listing = staticmethod(create_listing)
    list_marketplace = staticmethod(list_marketplace)
    get_my_listings = staticmethod(get_my_listings)
    get_listing_detail = staticmethod(get_listing_detail)
    update_listing = staticmethod(update_listing)
    start_or_get_thread = staticmethod(start_or_get_thread)
    list_my_threads = staticmethod(list_my_threads)
    get_thread_messages = staticmethod(get_thread_messages)
    send_trade_message = staticmethod(send_trade_message)
    create_offer = staticmethod(create_offer)
    edit_offer = staticmethod(edit_offer)
    accept_offer = staticmethod(accept_offer)
    deliver_order = staticmethod(deliver_order)
    confirm_order = staticmethod(confirm_order)
    dispute_order = staticmethod(dispute_order)
    upsert_review = staticmethod(upsert_review)
    get_user_reviews = staticmethod(get_user_reviews)
    admin_list_threads = staticmethod(admin_list_threads)
    admin_resolve_order = staticmethod(admin_resolve_order)
