import asyncio
import json
import logging
import time
from collections import OrderedDict, deque
from contextvars import ContextVar
from uuid import UUID, uuid4

from fastapi import HTTPException
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.core.timing import stages, timings
from app.core.sessions import session_cookie_name


request_correlation: ContextVar[str | None] = ContextVar("request_correlation", default=None)
logger = logging.getLogger("uvicorn.error.documind.request")
auth_attempts: OrderedDict[str, deque[float]] = OrderedDict()
AUTH_CLIENT_LIMIT = 10_000


class ResearchBodyLimit:
    def __init__(self, app, upload_limit: int):
        self.app = app
        self.upload_limit = upload_limit

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] != "POST":
            await self.app(scope, receive, send)
            return
        path = scope["path"]
        if path.endswith(("/chat", "/research-approval")):
            limit = 64 * 1024
        elif path.endswith("/documents"):
            limit = self.upload_limit
        else:
            await self.app(scope, receive, send)
            return
        length = Request(scope).headers.get("content-length")
        digits = length.lstrip("0") if length and length.isascii() and length.isdecimal() else ""
        if digits and (len(digits) > 20 or int(digits) > limit):
            await JSONResponse({"detail": "Request body too large"}, status_code=413)(scope, receive, send)
            return
        total = 0
        rejected = False

        async def limited_receive():
            nonlocal total
            message = await receive()
            total += len(message.get("body", b""))
            if total > limit:
                raise HTTPException(413, "Request body too large")
            return message

        async def limited_send(message):
            nonlocal rejected
            if total <= limit:
                await send(message)
            elif not rejected:
                # A body parser may convert a receive error into its generic 400.
                rejected = True
                response = JSONResponse({"detail": "Request body too large"}, status_code=413)
                await response(scope, receive, send)

        await self.app(scope, limited_receive, limited_send)


class ObservabilityMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        try:
            request_id = str(UUID(request.headers.get("x-request-id", "")))
        except ValueError:
            request_id = str(uuid4())
        request.state.correlation_id = request_id
        request.state.started = started = time.monotonic()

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

        marker = stages.set({})
        token = request_correlation.set(request_id)
        try:
            response = await call_next(request)
        finally:
            request_correlation.reset(token)
            measured = timings()
            stages.reset(marker)
        if measured:
            response.headers["Server-Timing"] = ", ".join(f"{k};dur={v}" for k, v in measured.items())
        duration_ms = round((time.monotonic() - started) * 1000, 2)
        response.headers["x-request-id"] = request_id
        if (request.url.path.startswith("/auth/") or session_cookie_name() in request.cookies
                or "authorization" in request.headers):
            response.headers["cache-control"] = "no-store"
        response.headers["x-content-type-options"] = "nosniff"
        response.headers["x-frame-options"] = "DENY"
        response.headers["referrer-policy"] = "no-referrer"
        response.headers["permissions-policy"] = "camera=(), microphone=(), geolocation=()"
        if request.url.scheme == "https":
            response.headers["strict-transport-security"] = "max-age=31536000; includeSubDomains"
        logger.info("%s", json.dumps({
            "event": "request_completed",
            "correlation_id": request_id,
            "method": request.method,
            "route": getattr(request.scope.get("route"), "path", None),
            "status_code": response.status_code,
            "duration_ms": duration_ms,
        }))
        return response
