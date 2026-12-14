from __future__ import annotations

from fastapi import Request
from fastapi.responses import JSONResponse

from src.app.module.announcement import (
    announcement_analytics_service,
    announcement_service,
    announcement_user_service,
)
from src.util.catch_async import catch_async
from src.util.http_status import status
from src.util.request_body import (
    get_body,
    get_query,
    get_trusted_client_ip,
    get_user,
)
from src.util.send_response import send_response


@catch_async
async def list_my_announcements(request: Request) -> JSONResponse:
    user = get_user(request)
    assert user is not None
    result = await announcement_user_service.get_my_announcements(
        user, get_query(request)
    )
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Announcements retrieved successfully",
            "meta": result["meta"],
            "data": result["announcements"],
        }
    )


@catch_async
async def get_my_summary(request: Request) -> JSONResponse:
    user = get_user(request)
    assert user is not None
    result = await announcement_user_service.get_user_summary(user)
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Announcement summary retrieved",
            "data": result,
        }
    )


@catch_async
async def get_blocking_queue(request: Request) -> JSONResponse:
    user = get_user(request)
    assert user is not None
    result = await announcement_user_service.get_blocking_queue(user)
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Blocking announcements retrieved",
            "data": result,
        }
    )


@catch_async
async def get_my_announcement_detail(request: Request) -> JSONResponse:
    user = get_user(request)
    assert user is not None
    aid = str(request.path_params["id"])
    result = await announcement_user_service.get_announcement_detail(user, aid)
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Announcement retrieved",
            "data": result,
        }
    )


@catch_async
async def mark_read(request: Request) -> JSONResponse:
    user = get_user(request)
    assert user is not None
    aid = str(request.path_params["id"])
    result = await announcement_user_service.mark_read(user, aid, request)
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Announcement marked as read",
            "data": result,
        }
    )


@catch_async
async def acknowledge(request: Request) -> JSONResponse:
    user = get_user(request)
    assert user is not None
    aid = str(request.path_params["id"])
    body = await get_body(request)
    result = await announcement_user_service.acknowledge(user, aid, body, request)
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Announcement acknowledged successfully",
            "data": result,
        }
    )


@catch_async
async def admin_list_announcements(request: Request) -> JSONResponse:
    result = await announcement_service.list_admin_announcements(get_query(request))
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Admin announcements retrieved",
            "meta": result["meta"],
            "data": result["announcements"],
        }
    )


@catch_async
async def admin_search_users(request: Request) -> JSONResponse:
    result = await announcement_service.search_target_users(get_query(request))
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Target users retrieved",
            "data": result,
        }
    )


@catch_async
async def admin_estimate_audience(request: Request) -> JSONResponse:
    result = await announcement_service.estimate_audience(await get_body(request))
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Audience estimated",
            "data": result,
        }
    )


@catch_async
async def admin_get_kill_switch(request: Request) -> JSONResponse:
    result = await announcement_analytics_service.get_kill_switch_status()
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Kill switch status retrieved",
            "data": result,
        }
    )


@catch_async
async def admin_set_kill_switch(request: Request) -> JSONResponse:
    user = get_user(request)
    assert user is not None
    result = await announcement_analytics_service.set_kill_switch_status(
        user,
        await get_body(request),
        ip=get_trusted_client_ip(request),
        user_agent=request.headers.get("user-agent", ""),
    )
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Kill switch updated",
            "data": result,
        }
    )


@catch_async
async def admin_create_announcement(request: Request) -> JSONResponse:
    user = get_user(request)
    assert user is not None
    result = await announcement_service.create_announcement(
        user,
        await get_body(request),
        ip=get_trusted_client_ip(request),
        user_agent=request.headers.get("user-agent", ""),
    )
    return send_response(
        {
            "statusCode": status.CREATED,
            "success": True,
            "message": "Announcement created",
            "data": result,
        }
    )


@catch_async
async def admin_get_announcement_detail(request: Request) -> JSONResponse:
    aid = str(request.path_params["id"])
    result = await announcement_service.get_admin_announcement_detail(aid)
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Announcement detail retrieved",
            "data": result,
        }
    )


@catch_async
async def admin_update_announcement(request: Request) -> JSONResponse:
    user = get_user(request)
    assert user is not None
    aid = str(request.path_params["id"])
    result = await announcement_service.update_announcement(
        user,
        aid,
        await get_body(request),
        ip=get_trusted_client_ip(request),
        user_agent=request.headers.get("user-agent", ""),
    )
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Announcement updated",
            "data": result,
        }
    )


@catch_async
async def admin_publish_announcement(request: Request) -> JSONResponse:
    user = get_user(request)
    assert user is not None
    aid = str(request.path_params["id"])
    result = await announcement_service.publish_announcement(
        user,
        aid,
        ip=get_trusted_client_ip(request),
        user_agent=request.headers.get("user-agent", ""),
    )
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Announcement published",
            "data": result,
        }
    )


@catch_async
async def admin_archive_announcement(request: Request) -> JSONResponse:
    user = get_user(request)
    assert user is not None
    aid = str(request.path_params["id"])
    result = await announcement_service.archive_announcement(
        user,
        aid,
        ip=get_trusted_client_ip(request),
        user_agent=request.headers.get("user-agent", ""),
    )
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Announcement archived",
            "data": result,
        }
    )


@catch_async
async def admin_restore_announcement(request: Request) -> JSONResponse:
    user = get_user(request)
    assert user is not None
    aid = str(request.path_params["id"])
    result = await announcement_service.restore_announcement(
        user,
        aid,
        ip=get_trusted_client_ip(request),
        user_agent=request.headers.get("user-agent", ""),
    )
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Announcement restored",
            "data": result,
        }
    )


@catch_async
async def admin_soft_delete_announcement(request: Request) -> JSONResponse:
    user = get_user(request)
    assert user is not None
    aid = str(request.path_params["id"])
    result = await announcement_service.soft_delete_announcement(
        user,
        aid,
        ip=get_trusted_client_ip(request),
        user_agent=request.headers.get("user-agent", ""),
    )
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Announcement deleted",
            "data": result,
        }
    )


@catch_async
async def admin_get_acknowledgements(request: Request) -> JSONResponse:
    aid = str(request.path_params["id"])
    result = await announcement_analytics_service.get_acknowledgements_list(
        aid, get_query(request)
    )
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Acknowledgements retrieved",
            "meta": result["meta"],
            "data": result["records"],
        }
    )


@catch_async
async def admin_send_reminder(request: Request) -> JSONResponse:
    user = get_user(request)
    assert user is not None
    aid = str(request.path_params["id"])
    result = await announcement_analytics_service.send_reminder(
        user,
        aid,
        ip=get_trusted_client_ip(request),
        user_agent=request.headers.get("user-agent", ""),
    )
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Reminder dispatch queued",
            "data": result,
        }
    )


class AnnouncementController:
    list_my_announcements = staticmethod(list_my_announcements)
    get_my_summary = staticmethod(get_my_summary)
    get_blocking_queue = staticmethod(get_blocking_queue)
    get_my_announcement_detail = staticmethod(get_my_announcement_detail)
    mark_read = staticmethod(mark_read)
    acknowledge = staticmethod(acknowledge)
    admin_list_announcements = staticmethod(admin_list_announcements)
    admin_search_users = staticmethod(admin_search_users)
    admin_estimate_audience = staticmethod(admin_estimate_audience)
    admin_get_kill_switch = staticmethod(admin_get_kill_switch)
    admin_set_kill_switch = staticmethod(admin_set_kill_switch)
    admin_create_announcement = staticmethod(admin_create_announcement)
    admin_get_announcement_detail = staticmethod(admin_get_announcement_detail)
    admin_update_announcement = staticmethod(admin_update_announcement)
    admin_publish_announcement = staticmethod(admin_publish_announcement)
    admin_archive_announcement = staticmethod(admin_archive_announcement)
    admin_restore_announcement = staticmethod(admin_restore_announcement)
    admin_soft_delete_announcement = staticmethod(admin_soft_delete_announcement)
    admin_get_acknowledgements = staticmethod(admin_get_acknowledgements)
    admin_send_reminder = staticmethod(admin_send_reminder)
