import logging
import re
import time
import traceback
from uuid import uuid4

from starlette.middleware.base import BaseHTTPMiddleware

from app.core.exceptions import error_response

logger = logging.getLogger("ecis.requests")
REQUEST_ID = re.compile(r"^[A-Za-z0-9_.:-]{1,100}$")


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        supplied = request.headers.get("X-Request-ID", "")
        request.state.request_id = supplied if REQUEST_ID.fullmatch(supplied) else str(uuid4())
        start = time.monotonic()
        try:
            response = await call_next(request)
        except Exception as exc:
            # Exception messages can contain SQL parameters and private financial values.
            logger.error(
                "request_failed request_id=%s type=%s stack=%s",
                request.state.request_id,
                type(exc).__name__,
                [
                    (frame.filename, frame.lineno, frame.name)
                    for frame in traceback.extract_tb(exc.__traceback__)
                ],
            )
            response = error_response(request, 500, "INTERNAL_ERROR", "An internal error occurred")
        response.headers["X-Request-ID"] = request.state.request_id
        route = request.scope.get("route")
        logger.info(
            "request_id=%s method=%s route=%s status=%s duration_ms=%.2f",
            request.state.request_id,
            request.method,
            getattr(route, "path", "unmatched"),
            response.status_code,
            (time.monotonic() - start) * 1000,
        )
        return response
