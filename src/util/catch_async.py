from collections.abc import Awaitable, Callable
from functools import wraps

from fastapi import Request, Response

from src.util.delete_uploaded_files import delete_uploaded_files


def catch_async[ResponseT: Response](
    fn: Callable[[Request], Awaitable[ResponseT]],
) -> Callable[[Request], Awaitable[ResponseT]]:
    """Deletes files uploaded by a failed request, then re-raises.

    The re-raised error is turned into a response by the global error handler.
    """

    @wraps(fn)
    async def wrapper(request: Request) -> ResponseT:
        try:
            return await fn(request)
        except Exception:
            delete_uploaded_files(getattr(request.state, "uploaded_files", None))
            request.state.uploaded_files = None
            raise

    return wrapper
