from fastapi import Request, Response
from fastapi.responses import HTMLResponse, JSONResponse

from src.app.module.legal.legal_service import LegalService
from src.app.module.legal.legal_utils import (
    render_account_deletion_html,
    render_legal_page_html,
)
from src.error.api_error import ApiError
from src.util.catch_async import catch_async
from src.util.http_status import status
from src.util.request_body import get_body, get_client_ip, get_query, get_user
from src.util.send_response import send_response

PUBLIC_CACHE_HEADER = "public, max-age=60, must-revalidate"


@catch_async
async def get_active_bundle(request: Request) -> Response:
    result = await LegalService.get_active_bundle()
    terms_v = result["terms_and_conditions"]["version"]
    privacy_v = result["privacy_policy"]["version"]
    etag = f'"bundle:{terms_v}:{privacy_v}"'

    if request.headers.get("if-none-match") == etag:
        return Response(
            status_code=304,
            headers={"ETag": etag, "Cache-Control": PUBLIC_CACHE_HEADER},
        )

    response = send_response(
        {
            "statusCode": 200,
            "success": True,
            "message": "Active legal documents retrieved successfully",
            "data": result,
        }
    )
    response.headers["ETag"] = etag
    response.headers["Cache-Control"] = PUBLIC_CACHE_HEADER
    return response


@catch_async
async def get_active_legal(request: Request) -> Response:
    doc_type = request.path_params.get("doc_type", "")
    result = await LegalService.get_active_legal(doc_type, fallback_to_default=True)
    etag = f'"{result["doc_type"]}:{result["version"]}"'

    if request.headers.get("if-none-match") == etag:
        return Response(
            status_code=304,
            headers={"ETag": etag, "Cache-Control": PUBLIC_CACHE_HEADER},
        )

    response = send_response(
        {
            "statusCode": 200,
            "success": True,
            "message": "Legal document retrieved successfully",
            "data": result,
        }
    )
    response.headers["ETag"] = etag
    response.headers["Cache-Control"] = PUBLIC_CACHE_HEADER
    return response


@catch_async
async def render_legal_html(request: Request) -> HTMLResponse:
    doc_type = request.path_params.get("doc_type", "")
    if doc_type.strip().lower() in ("account-deletion", "account_deletion"):
        return HTMLResponse(
            content=render_account_deletion_html(),
            status_code=200,
            headers={"Cache-Control": PUBLIC_CACHE_HEADER},
        )

    doc = await LegalService.get_active_legal(doc_type, fallback_to_default=True)
    html_content = render_legal_page_html(
        title=str(doc["title"]),
        markdown_content=str(doc["content"]),
        version=str(doc["version"]),
        effective_date=str(doc.get("effective_date", "")),
    )
    return HTMLResponse(
        content=html_content,
        status_code=200,
        headers={
            "ETag": f'"{doc["doc_type"]}:{doc["version"]}"',
            "Cache-Control": PUBLIC_CACHE_HEADER,
        },
    )


async def render_privacy_policy_alias(request: Request) -> HTMLResponse:
    request.path_params["doc_type"] = "privacy_policy"
    return await render_legal_html(request)


async def render_terms_alias(request: Request) -> HTMLResponse:
    request.path_params["doc_type"] = "terms_and_conditions"
    return await render_legal_html(request)


async def render_account_deletion_alias(request: Request) -> HTMLResponse:
    request.path_params["doc_type"] = "account-deletion"
    return await render_legal_html(request)


@catch_async
async def publish_legal(request: Request) -> JSONResponse:
    admin_user = get_user(request)
    if not admin_user:
        raise ApiError(status.UNAUTHORIZED, "Unauthorized")

    doc_type = request.path_params.get("doc_type", "")
    payload = await get_body(request)
    result = await LegalService.publish_legal(
        raw_type=doc_type,
        payload=payload,
        admin_user=admin_user,
        ip=get_client_ip(request),
        user_agent=request.headers.get("user-agent", ""),
    )
    return send_response(
        {
            "statusCode": 201,
            "success": True,
            "message": f"Legal document v{result['version']} published successfully",
            "data": result,
        }
    )


@catch_async
async def get_legal_history(request: Request) -> JSONResponse:
    doc_type = request.path_params.get("doc_type", "")
    result = await LegalService.get_legal_history(doc_type, get_query(request))
    return send_response(
        {
            "statusCode": 200,
            "success": True,
            "message": "Legal document history retrieved successfully",
            "meta": result["meta"],
            "data": result["data"],
        }
    )


@catch_async
async def record_consent(request: Request) -> JSONResponse:
    user = get_user(request)
    if not user:
        raise ApiError(status.UNAUTHORIZED, "Unauthorized")

    result = await LegalService.record_consent(
        user,
        await get_body(request),
        ip=get_client_ip(request),
        user_agent=request.headers.get("user-agent", ""),
    )
    return send_response(
        {
            "statusCode": 200,
            "success": True,
            "message": "Legal consent recorded successfully",
            "data": result,
        }
    )


class LegalController:
    get_active_bundle = staticmethod(get_active_bundle)
    get_active_legal = staticmethod(get_active_legal)
    render_legal_html = staticmethod(render_legal_html)
    render_privacy_policy_alias = staticmethod(render_privacy_policy_alias)
    render_terms_alias = staticmethod(render_terms_alias)
    render_account_deletion_alias = staticmethod(render_account_deletion_alias)
    publish_legal = staticmethod(publish_legal)
    get_legal_history = staticmethod(get_legal_history)
    record_consent = staticmethod(record_consent)
