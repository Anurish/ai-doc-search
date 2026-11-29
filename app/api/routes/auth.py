from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from starlette.concurrency import run_in_threadpool
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user
from app.api.schemas import LoginRequest, RegisterRequest, TokenResponse, UserResponse
from app.core.database import get_db_session
from app.core.security import (
    create_access_token,
    dummy_password_hash,
    hash_password,
    verify_password,
)
from app.core.sessions import end_session, issue_session, require_trusted_origin
from app.models.identity import User
from app.models.platform import AuditLog

router = APIRouter(prefix="/auth", tags=["authentication"])


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def register(
    request: RegisterRequest,
    session: AsyncSession = Depends(get_db_session),
) -> User:
    email = str(request.email).lower()
    password_hash = await run_in_threadpool(hash_password, request.password)
    user = await session.scalar(
        insert(User)
        .values(email=email, display_name=request.display_name, password_hash=password_hash)
        .on_conflict_do_nothing(index_elements=[User.email])
        .returning(User)
    )
    if user is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Registration unavailable")
    session.add(
        AuditLog(
            action="auth.register",
            resource_type="user",
            resource_id=str(user.id),
            details={},
        )
    )
    await session.commit()
    return user


async def authenticate(request: LoginRequest, session: AsyncSession) -> User:
    email = str(request.email).lower()
    user = await session.scalar(select(User).where(User.email == email))
    def check_password() -> bool:
        stored_hash = user.password_hash if user is not None else dummy_password_hash()
        return verify_password(request.password, stored_hash)

    password_matches = await run_in_threadpool(check_password)
    if user is None or not user.is_active or not password_matches:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )
    session.add(
        AuditLog(
            user_id=user.id,
            action="auth.login",
            resource_type="user",
            resource_id=str(user.id),
            details={},
        )
    )
    await session.commit()
    return user


@router.post("/login", response_model=TokenResponse)
async def login(
    request: LoginRequest,
    session: AsyncSession = Depends(get_db_session),
) -> TokenResponse:
    user = await authenticate(request, session)
    return TokenResponse(access_token=create_access_token(user.id))


@router.post("/session", response_model=UserResponse, dependencies=[Depends(require_trusted_origin)])
async def login_session(
    credentials: LoginRequest,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_db_session),
) -> User:
    user = await authenticate(credentials, session)
    await issue_session(request, response, user.id)
    return user


@router.post("/logout", status_code=204, dependencies=[Depends(require_trusted_origin)])
async def logout_session(request: Request, response: Response) -> None:
    await end_session(request, response)


@router.get("/me", response_model=UserResponse)
async def current_user(user: User = Depends(get_current_user)) -> User:
    return user
