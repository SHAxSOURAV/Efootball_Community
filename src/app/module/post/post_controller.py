from fastapi import Request
from fastapi.responses import JSONResponse

from src.app.module.post.post_service import PostService
from src.error.api_error import ApiError
from src.util.catch_async import catch_async
from src.util.http_status import status
from src.util.request_body import get_body, get_trusted_client_ip, get_user
from src.util.send_response import send_response


@catch_async
async def get_upload_signature(request: Request) -> JSONResponse:
    user = get_user(request)
    if not user:
        raise ApiError(status.UNAUTHORIZED, "Unauthorized")

    result = await PostService.get_upload_signature()
    return send_response(
        {
            "statusCode": 200,
            "success": True,
            "message": "Post photo upload signature generated",
            "data": result,
        }
    )


@catch_async
async def create_post(request: Request) -> JSONResponse:
    user = get_user(request)
    if not user:
        raise ApiError(status.UNAUTHORIZED, "Unauthorized")

    result = await PostService.create_post(
        user, await get_body(request), ip_address=get_trusted_client_ip(request)
    )
    return send_response(
        {
            "statusCode": 201,
            "success": True,
            "message": "Post created successfully",
            "data": result,
        }
    )


@catch_async
async def get_feed(request: Request) -> JSONResponse:
    viewer = get_user(request)
    result = await PostService.get_feed(dict(request.query_params), viewer=viewer)
    return send_response(
        {
            "statusCode": 200,
            "success": True,
            "message": "Posts retrieved successfully",
            "data": result["data"],
            "meta": result["meta"],
        }
    )


@catch_async
async def get_post_by_id(request: Request) -> JSONResponse:
    post_id = request.path_params.get("id", "")
    result = await PostService.get_post_by_id(post_id)
    return send_response(
        {
            "statusCode": 200,
            "success": True,
            "message": "Post retrieved successfully",
            "data": result,
        }
    )


@catch_async
async def update_post(request: Request) -> JSONResponse:
    user = get_user(request)
    if not user:
        raise ApiError(status.UNAUTHORIZED, "Unauthorized")

    post_id = request.path_params.get("id", "")
    result = await PostService.update_post(user, post_id, await get_body(request))
    return send_response(
        {
            "statusCode": 200,
            "success": True,
            "message": "Post updated successfully",
            "data": result,
        }
    )


@catch_async
async def delete_post(request: Request) -> JSONResponse:
    user = get_user(request)
    if not user:
        raise ApiError(status.UNAUTHORIZED, "Unauthorized")

    post_id = request.path_params.get("id", "")
    await PostService.delete_post(user, post_id)
    return send_response(
        {
            "statusCode": 200,
            "success": True,
            "message": "Post deleted successfully",
        }
    )


@catch_async
async def report_post(request: Request) -> JSONResponse:
    user = get_user(request)
    if not user:
        raise ApiError(status.UNAUTHORIZED, "Unauthorized")

    post_id = request.path_params.get("id", "")
    result = await PostService.report_post(user, post_id, await get_body(request))
    return send_response(
        {
            "statusCode": 201,
            "success": True,
            "message": "Post reported successfully",
            "data": result,
        }
    )


@catch_async
async def toggle_like(request: Request) -> JSONResponse:
    user = get_user(request)
    if not user:
        raise ApiError(status.UNAUTHORIZED, "Unauthorized")

    post_id = request.path_params.get("id", "")
    result = await PostService.toggle_like(
        user, post_id, ip_address=get_trusted_client_ip(request)
    )
    return send_response(
        {
            "statusCode": 200,
            "success": True,
            "message": "Post liked" if result["liked"] else "Post unliked",
            "data": result,
        }
    )


@catch_async
async def get_comments(request: Request) -> JSONResponse:
    post_id = request.path_params.get("id", "")
    viewer = get_user(request)
    result = await PostService.get_comments(
        post_id, dict(request.query_params), viewer=viewer
    )
    return send_response(
        {
            "statusCode": 200,
            "success": True,
            "message": "Comments retrieved successfully",
            "data": result["data"],
            "meta": result["meta"],
        }
    )


@catch_async
async def get_comment_replies(request: Request) -> JSONResponse:
    comment_id = request.path_params.get("commentId", "")
    viewer = get_user(request)
    result = await PostService.get_comment_replies(
        comment_id, dict(request.query_params), viewer=viewer
    )
    return send_response(
        {
            "statusCode": 200,
            "success": True,
            "message": "Replies retrieved successfully",
            "data": result["data"],
            "meta": result["meta"],
        }
    )


@catch_async
async def add_comment(request: Request) -> JSONResponse:
    user = get_user(request)
    if not user:
        raise ApiError(status.UNAUTHORIZED, "Unauthorized")

    post_id = request.path_params.get("id", "")
    result = await PostService.add_comment(
        user,
        post_id,
        await get_body(request),
        ip_address=get_trusted_client_ip(request),
    )
    return send_response(
        {
            "statusCode": 201,
            "success": True,
            "message": "Comment added successfully",
            "data": result,
        }
    )


@catch_async
async def toggle_comment_reaction(request: Request) -> JSONResponse:
    user = get_user(request)
    if not user:
        raise ApiError(status.UNAUTHORIZED, "Unauthorized")

    comment_id = request.path_params.get("commentId", "")
    body = await get_body(request)
    result = await PostService.toggle_comment_reaction(
        user, comment_id, body["reaction"]
    )
    return send_response(
        {
            "statusCode": 200,
            "success": True,
            "message": "Reaction updated",
            "data": result,
        }
    )


@catch_async
async def delete_comment(request: Request) -> JSONResponse:
    user = get_user(request)
    if not user:
        raise ApiError(status.UNAUTHORIZED, "Unauthorized")

    comment_id = request.path_params.get("commentId", "")
    result = await PostService.delete_comment(user, comment_id)
    return send_response(
        {
            "statusCode": 200,
            "success": True,
            "message": "Comment deleted successfully",
            "data": result,
        }
    )


@catch_async
async def get_my_posts(request: Request) -> JSONResponse:
    user = get_user(request)
    if not user:
        raise ApiError(status.UNAUTHORIZED, "Unauthorized")

    result = await PostService.get_my_posts(user, dict(request.query_params))
    return send_response(
        {
            "statusCode": 200,
            "success": True,
            "message": "My posts retrieved successfully",
            "data": result["data"],
            "meta": result["meta"],
        }
    )


@catch_async
async def get_liked_posts(request: Request) -> JSONResponse:
    user = get_user(request)
    if not user:
        raise ApiError(status.UNAUTHORIZED, "Unauthorized")

    result = await PostService.get_liked_posts(user, dict(request.query_params))
    return send_response(
        {
            "statusCode": 200,
            "success": True,
            "message": "Liked posts retrieved successfully",
            "data": result["data"],
            "meta": result["meta"],
        }
    )


@catch_async
async def get_commented_posts(request: Request) -> JSONResponse:
    user = get_user(request)
    if not user:
        raise ApiError(status.UNAUTHORIZED, "Unauthorized")

    result = await PostService.get_commented_posts(user, dict(request.query_params))
    return send_response(
        {
            "statusCode": 200,
            "success": True,
            "message": "Commented posts retrieved successfully",
            "data": result["data"],
            "meta": result["meta"],
        }
    )


class PostController:
    get_upload_signature = staticmethod(get_upload_signature)
    create_post = staticmethod(create_post)
    get_feed = staticmethod(get_feed)
    get_post_by_id = staticmethod(get_post_by_id)
    update_post = staticmethod(update_post)
    delete_post = staticmethod(delete_post)
    report_post = staticmethod(report_post)
    toggle_like = staticmethod(toggle_like)
    get_comments = staticmethod(get_comments)
    get_comment_replies = staticmethod(get_comment_replies)
    add_comment = staticmethod(add_comment)
    toggle_comment_reaction = staticmethod(toggle_comment_reaction)
    delete_comment = staticmethod(delete_comment)
    get_my_posts = staticmethod(get_my_posts)
    get_liked_posts = staticmethod(get_liked_posts)
    get_commented_posts = staticmethod(get_commented_posts)
