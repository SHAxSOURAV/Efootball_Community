from __future__ import annotations

from fastapi import Request
from fastapi.responses import JSONResponse

from src.app.module.release import release_service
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
async def create_upload_url(request: Request) -> JSONResponse:
    result = await release_service.create_upload_url(await get_body(request))
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Upload URL generated",
            "data": result,
        }
    )


@catch_async
async def admin_create_release(request: Request) -> JSONResponse:
    user = get_user(request)
    assert user is not None
    ip = get_trusted_client_ip(request)
    ua = request.headers.get("user-agent", "")
    result = await release_service.create_release(
        user, await get_body(request), ip=ip, user_agent=ua
    )
    return send_response(
        {
            "statusCode": status.CREATED,
            "success": True,
            "message": "Release created",
            "data": result,
        }
    )


@catch_async
async def admin_list_releases(request: Request) -> JSONResponse:
    result = await release_service.admin_list_releases(get_query(request))
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Releases retrieved",
            "meta": result["meta"],
            "data": result["releases"],
        }
    )


@catch_async
async def admin_update_release(request: Request) -> JSONResponse:
    user = get_user(request)
    assert user is not None
    release_id = str(request.path_params.get("id", ""))
    ip = get_trusted_client_ip(request)
    ua = request.headers.get("user-agent", "")
    result = await release_service.admin_update_release(
        user, release_id, await get_body(request), ip=ip, user_agent=ua
    )
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Release updated",
            "data": result,
        }
    )


@catch_async
async def admin_delete_release(request: Request) -> JSONResponse:
    user = get_user(request)
    assert user is not None
    release_id = str(request.path_params.get("id", ""))
    ip = get_trusted_client_ip(request)
    ua = request.headers.get("user-agent", "")
    await release_service.admin_delete_release(user, release_id, ip=ip, user_agent=ua)
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "Release deleted",
        }
    )


@catch_async
async def get_app_version(request: Request) -> JSONResponse:
    query = get_query(request)
    platform = str(query.get("platform") or "android")
    raw_code = query.get("versionCode")
    current_code: int | None = None
    if raw_code is not None and str(raw_code).strip() != "":
        try:
            current_code = int(str(raw_code).strip())
        except ValueError:
            current_code = None

    result = await release_service.get_latest_app_version(
        platform=platform,
        current_version_code=current_code,
    )
    return send_response(
        {
            "statusCode": status.OK,
            "success": True,
            "message": "App version checked",
            "data": result,
        }
    )
