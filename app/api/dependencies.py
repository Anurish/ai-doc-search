from time import time

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db_session
from app.core.security import access_claims
from app.core.sessions import bearer_is_revoked, read_session, session_claims
from app.models.identity import User

bearer_scheme = HTTPBearer(auto_error=False)


async def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    session: AsyncSession = Depends(get_db_session),
) -> User:
    try:
        if credentials is not None:
            user_id, version, expires = access_claims(credentials.credentials)
            if await bearer_is_revoked(credentials.credentials):
                raise jwt.InvalidTokenError()
        else:
            value = await read_session(request)
            if value is None:
                raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
            request.state.browser_session = value
            user_id, version, expires = session_claims(value)
        if expires <= time():
            raise jwt.InvalidTokenError()
    except (jwt.InvalidTokenError, TypeError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired credential",
        ) from None

    user = await session.scalar(select(User).where(User.id == user_id))
    if user is None or not user.can_authenticate or user.auth_version != version:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User unavailable")
    return user
