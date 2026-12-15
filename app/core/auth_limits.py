import hmac

from fastapi import HTTPException, Request

from app.core.config import get_settings
from app.core.sessions import get_session_store, session_operation


async def limit_auth(request: Request, action: str, account: str | None = None) -> None:
    host = request.client.host if request.client else "unknown"
    rules = [(f"ip:{host}", 30, 60)]
    if account is not None:
        rules.append((f"account:{account}", 12 if action == "login" else 5, 900))
    for identifier, maximum, period in rules:
        digest = hmac.digest(get_settings().jwt_secret.encode(), identifier.encode(), "sha256").hex()
        retry = await session_operation(
            get_session_store().eval,
            """local count = redis.call('INCR', KEYS[1])
               if count == 1 then redis.call('EXPIRE', KEYS[1], ARGV[2]) end
               if count > tonumber(ARGV[1]) then return redis.call('TTL', KEYS[1]) end
               return -1""",
            1, f"documind:auth-limit:{action}:{digest}", maximum, period,
        )
        if retry >= 0:
            raise HTTPException(429, "Too many authentication requests",
                                headers={"Retry-After": str(max(1, retry))})
