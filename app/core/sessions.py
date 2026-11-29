import re
from functools import lru_cache
from hashlib import sha256
from secrets import token_urlsafe
from uuid import UUID

import redis
from fastapi import HTTPException, Request, Response
from starlette.concurrency import run_in_threadpool

from app.core.config import get_settings

SESSION_TOKEN_PATTERN = re.compile(r"[A-Za-z0-9_-]{43}")
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def session_cookie_name() -> str:
    if get_settings().environment.lower() == "production":
        return "__Host-documind_session"
    return "documind_session"


def require_trusted_origin(request: Request) -> None:
    origins = {origin.strip() for origin in get_settings().cors_origins.split(",")}
    if request.headers.get("origin") not in origins:
        raise HTTPException(status_code=403, detail="Untrusted request origin")


def session_key(token: str | None) -> str | None:
    if token is None or SESSION_TOKEN_PATTERN.fullmatch(token) is None:
        return None
    digest = sha256(token.encode()).hexdigest()
    return f"documind:session:{digest}"


@lru_cache(maxsize=1)
def get_session_store() -> redis.Redis:
    return redis.Redis.from_url(
        get_settings().redis_url,
        decode_responses=True,
        socket_connect_timeout=2,
        socket_timeout=2,
    )


async def session_operation(operation, *args, **kwargs):
    try:
        return await run_in_threadpool(operation, *args, **kwargs)
    except redis.RedisError:
        raise HTTPException(status_code=503, detail="Session storage unavailable") from None


async def issue_session(request: Request, response: Response, user_id: UUID) -> None:
    token = token_urlsafe(32)
    lifetime = get_settings().access_token_minutes * 60
    old_key = session_key(request.cookies.get(session_cookie_name()))

    def replace_session() -> None:
        with get_session_store().pipeline() as transaction:
            transaction.set(session_key(token), str(user_id), ex=lifetime)
            if old_key:
                transaction.delete(old_key)
            transaction.execute()

    await session_operation(replace_session)
    response.set_cookie(
        session_cookie_name(),
        token,
        max_age=lifetime,
        httponly=True,
        secure=get_settings().environment.lower() == "production",
        samesite="lax",
        path="/",
    )


async def read_session(request: Request) -> str | None:
    key = session_key(request.cookies.get(session_cookie_name()))
    if key is None:
        return None
    if request.method not in SAFE_METHODS:
        require_trusted_origin(request)
    return await session_operation(get_session_store().get, key)


async def end_session(request: Request, response: Response) -> None:
    key = session_key(request.cookies.get(session_cookie_name()))
    if key is not None:
        await session_operation(get_session_store().delete, key)
    response.delete_cookie(
        session_cookie_name(),
        httponly=True,
        secure=get_settings().environment.lower() == "production",
        samesite="lax",
        path="/",
    )
