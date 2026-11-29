import asyncio
import logging
import time
from collections import OrderedDict, deque
from uuid import uuid4

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

from app.core.sessions import session_cookie_name


logger = logging.getLogger("documind.request")
auth_attempts: OrderedDict[str, deque[float]] = OrderedDict()
AUTH_CLIENT_LIMIT = 10_000


class ObservabilityMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        request_id = request.headers.get("x-request-id", str(uuid4()))
        started = time.monotonic()

        if request.method == "POST" and request.url.path in {"/auth/login", "/auth/session", "/auth/register"}:
            client = request.client.host if request.client else "unknown"
            cutoff = started - 60
            while auth_attempts and next(iter(auth_attempts.values()))[-1] <= cutoff:
                auth_attempts.popitem(last=False)
            window = auth_attempts.get(client)
            if window is not None:
                while window and window[0] <= cutoff:
                    window.popleft()
            if (window is None and len(auth_attempts) >= AUTH_CLIENT_LIMIT) or (
                window is not None and len(window) >= 20
            ):
                from fastapi.responses import JSONResponse

                return JSONResponse(
                    status_code=429,
                    content={"detail": "Too many authentication requests"},
                    headers={
                        "retry-after": "60", "x-request-id": request_id, "cache-control": "no-store"
                    },
                )
            if window is None:
                window = auth_attempts[client] = deque()
            window.append(started)
            auth_attempts.move_to_end(client)
            if request.url.path in {"/auth/login", "/auth/session"} and len(window) > 5:
                await asyncio.sleep(min(0.05 * (len(window) - 5), 0.5))

        response = await call_next(request)
        duration_ms = round((time.monotonic() - started) * 1000, 2)
        response.headers["x-request-id"] = request_id
        if request.url.path.startswith("/auth/") or session_cookie_name() in request.cookies:
            response.headers["cache-control"] = "no-store"
        response.headers["x-content-type-options"] = "nosniff"
        response.headers["x-frame-options"] = "DENY"
        response.headers["referrer-policy"] = "no-referrer"
        response.headers["permissions-policy"] = "camera=(), microphone=(), geolocation=()"
        if request.url.scheme == "https":
            response.headers["strict-transport-security"] = "max-age=31536000; includeSubDomains"
        logger.info(
            "request_completed",
            extra={
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "status_code": response.status_code,
                "duration_ms": duration_ms,
            },
        )
        return response
