import re
from functools import lru_cache
from time import time
from secrets import token_urlsafe
from uuid import UUID

import redis
from fastapi import HTTPException, Request, Response
from starlette.concurrency import run_in_threadpool

from app.core.config import get_settings
from app.core.security import token_digest

SESSION_TOKEN_PATTERN = re.compile(r"[A-Za-z0-9_-]{43}")
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
REVOKE_SESSION = """
local family = redis.call('GET', KEYS[1] .. ':family')
if family then
    local current = redis.call('GET', family)
    if current then redis.call('DEL', current, current .. ':family') end
    redis.call('DEL', family)
end
redis.call('DEL', KEYS[1], KEYS[1] .. ':family')
"""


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
    return f"documind:session:{token_digest(token)}"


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


def browser_session_key(request: Request) -> str | None:
    return session_key(request.cookies.get(session_cookie_name()))


def set_session_cookie(response: Response, token: str, lifetime: int) -> None:
    response.set_cookie(
        session_cookie_name(), token, max_age=lifetime, httponly=True,
        secure=get_settings().environment.lower() == "production", samesite="lax", path="/",
    )


async def issue_session(request: Request, response: Response, user_id: UUID, version: int = 0) -> None:
    token = token_urlsafe(32)
    lifetime = get_settings().access_token_minutes * 60
    old_key = browser_session_key(request)
    expires = int(time()) + get_settings().session_max_hours * 3600

    def replace_session() -> None:
        with get_session_store().pipeline() as transaction:
            transaction.set(session_key(token), f"{user_id}:{version}:{expires}", ex=lifetime)
            if old_key:
                transaction.eval(REVOKE_SESSION, 1, old_key)
            transaction.execute()

    await session_operation(replace_session)
    set_session_cookie(response, token, lifetime)


async def read_session(request: Request) -> str | None:
    key = browser_session_key(request)
    if key is None:
        return None
    if request.method not in SAFE_METHODS:
        require_trusted_origin(request)
    return await session_operation(get_session_store().get, key)


def session_claims(value: str) -> tuple[UUID, int, int]:
    if ":" not in value:
        return UUID(value), 0, int(time()) + get_settings().session_max_hours * 3600
    subject, version, expires = value.split(":")
    return UUID(subject), int(version), int(expires)


async def refresh_session(request: Request, response: Response, value: str) -> None:
    user_id, version, expires = session_claims(value)
    lifetime = min(expires - int(time()), get_settings().access_token_minutes * 60)
    old_key = browser_session_key(request)
    if lifetime <= 0 or old_key is None:
        raise HTTPException(401, "Session expired")
    token = token_urlsafe(32)
    replaced = await session_operation(
        get_session_store().eval,
        """if redis.call('GET', KEYS[1]) ~= ARGV[1] then return 0 end
           local family = redis.call('GET', KEYS[1] .. ':family') or KEYS[1] .. ':current'
           redis.call('SET', KEYS[2], ARGV[2], 'EX', ARGV[3])
           redis.call('SET', KEYS[2] .. ':family', family, 'EX', ARGV[3])
           redis.call('SET', family, KEYS[2], 'EX', ARGV[3])
           redis.call('SET', KEYS[1] .. ':family', family, 'EX', 30)
           redis.call('DEL', KEYS[1])
           return 1""",
        2, old_key, session_key(token), value, f"{user_id}:{version}:{expires}", lifetime,
    )
    if not replaced:
        raise HTTPException(401, "Session expired")
    set_session_cookie(response, token, lifetime)


async def revoke_bearer(token: str, expires: int) -> None:
    await session_operation(
        get_session_store().set, f"documind:revoked:{token_digest(token)}", "1",
        ex=max(1, expires - int(time())),
    )


async def bearer_is_revoked(token: str) -> bool:
    return bool(await session_operation(
        get_session_store().exists, f"documind:revoked:{token_digest(token)}",
    ))


async def end_session(request: Request, response: Response) -> None:
    key = session_key(request.cookies.get(session_cookie_name()))
    if key is not None:
        await session_operation(get_session_store().eval, REVOKE_SESSION, 1, key)
    clear_session_cookie(response)


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(
        session_cookie_name(),
        httponly=True,
        secure=get_settings().environment.lower() == "production",
        samesite="lax",
        path="/",
    )
