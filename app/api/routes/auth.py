import json
import logging
from datetime import UTC, datetime
from typing import Literal

import jwt
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.api.dependencies import bearer_scheme, get_current_user
from app.api.schemas import (
    AuthenticationOptions, ChangePasswordRequest, DeleteAccountRequest, EmailRequest,
    GoogleAuthorization, LoginRequest, PasswordProof, ProfileUpdate, RegisterRequest, ResetPasswordRequest, TokenResponse,
    UserResponse, VerifyEmailRequest,
)
from app.core.account_email import (
    clear_verification_browser, has_verification_browser, lock_email_challenge, queue_email, require_email_delivery,
    set_verification_browser,
)
from app.core.account_management import provision_personal_workspace, remove_account
from app.core.auth_limits import limit_auth
from app.core.config import get_settings
from app.core.database import get_db_session
from app.core.google_auth import GoogleAuthError, consume_google, exchange_google_code, start_google, state_cookie_name
from app.core.security import access_claims, create_access_token, dummy_password_hash, hash_password, verify_password
from app.core.sessions import (
    browser_session_key, clear_session_cookie, end_session, issue_session, read_session, refresh_session, require_trusted_origin,
    revoke_bearer, session_claims,
)
from app.models.identity import EmailChallenge, User
from app.models.platform import AuditLog

router = APIRouter(prefix="/auth", tags=["authentication"])
trusted_origin = [Depends(require_trusted_origin)]
google_logger = logging.getLogger("uvicorn.error.documind.google_auth")


def verify_browser_origin(request: Request) -> None:
    # JSON API clients can operate without Origin. Browser writes must come from a trusted origin.
    if "origin" in request.headers or "sec-fetch-site" in request.headers:
        require_trusted_origin(request)


@router.get("/options", response_model=AuthenticationOptions)
async def authentication_options() -> AuthenticationOptions:
    settings = get_settings()
    return AuthenticationOptions(email_verification=bool(settings.smtp_host), google=settings.google_enabled,
                                 session_minutes=settings.access_token_minutes)


@router.post("/register", response_model=UserResponse | None, status_code=201,
             dependencies=[Depends(verify_browser_origin)])
async def register(
    payload: RegisterRequest, request: Request, response: Response, tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_db_session),
) -> User | None:
    email = str(payload.email).lower()
    await limit_auth(request, "register", email)
    password_hash = await run_in_threadpool(hash_password, payload.password)
    must_verify = bool(get_settings().smtp_host)
    user = await session.scalar(
        insert(User).values(email=email, display_name=payload.display_name, password_hash=password_hash,
                            email_verification_required=must_verify)
        .on_conflict_do_nothing(index_elements=[User.email]).returning(User)
    )
    if must_verify:
        await set_verification_browser(request, response, user)
    if user is not None:
        session.add(AuditLog(action="auth.register", resource_type="user", resource_id=str(user.id), details={}))
        if must_verify:
            await queue_email(session, tasks, user, "verify")
        await session.commit()
    if must_verify:
        response.status_code = 202
        return None
    if user is None:
        raise HTTPException(409, "Registration unavailable")
    return user


async def password_matches(user: User | None, password: str) -> bool:
    def check() -> bool:
        stored_hash = user.password_hash if user and user.has_password else dummy_password_hash()
        return verify_password(password, stored_hash)
    matched = await run_in_threadpool(check)
    return bool(user and user.has_password and matched)


async def authenticate(
    payload: LoginRequest, request: Request, session: AsyncSession, response: Response | None = None,
) -> User:
    email = str(payload.email).lower()
    await limit_auth(request, "login", email)
    user = await session.scalar(select(User).where(User.email == email))
    matched = await password_matches(user, payload.password)
    if user is None or not user.is_active or not matched:
        raise HTTPException(401, "Invalid email or password")
    if not user.can_authenticate:
        headers = None
        if response is not None:
            await set_verification_browser(request, response, user)
            headers = {"Set-Cookie": response.headers["Set-Cookie"]}
        raise HTTPException(403, "Verify your email before signing in", headers=headers)
    session.add(AuditLog(user_id=user.id, action="auth.login", resource_type="user",
                         resource_id=str(user.id), details={}))
    await session.commit()
    return user


@router.post("/login", response_model=TokenResponse, dependencies=[Depends(verify_browser_origin)])
async def login(payload: LoginRequest, request: Request,
                session: AsyncSession = Depends(get_db_session)) -> TokenResponse:
    user = await authenticate(payload, request, session)
    return TokenResponse(access_token=create_access_token(user.id, user.auth_version))


@router.post("/session", response_model=UserResponse, dependencies=trusted_origin)
async def login_session(
    payload: LoginRequest, request: Request, response: Response,
    session: AsyncSession = Depends(get_db_session),
) -> User:
    user = await authenticate(payload, request, session, response)
    await issue_session(request, response, user.id, user.auth_version)
    return user


@router.post("/session/refresh", status_code=204, dependencies=trusted_origin)
async def refresh(request: Request, response: Response, user: User = Depends(get_current_user)) -> None:
    value = getattr(request.state, "browser_session", None)
    if value is None:
        raise HTTPException(401, "Browser session required")
    await refresh_session(request, response, value)


@router.post("/logout", status_code=204, dependencies=[Depends(verify_browser_origin)])
async def logout_session(request: Request, response: Response, credentials=Depends(bearer_scheme)) -> None:
    if not credentials or browser_session_key(request):
        require_trusted_origin(request)
    if credentials:
        try:
            _, _, expires = access_claims(credentials.credentials)
        except (jwt.InvalidTokenError, TypeError, ValueError):
            pass
        else:
            await revoke_bearer(credentials.credentials, expires)
    await end_session(request, response)


@router.get("/me", response_model=UserResponse)
async def current_user(user: User = Depends(get_current_user)) -> User:
    return user


@router.put("/me", response_model=UserResponse, dependencies=trusted_origin)
async def update_profile(
    payload: ProfileUpdate, user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> User:
    user.display_name = payload.display_name
    await session.commit()
    return user


@router.post("/verification/resend", status_code=202, dependencies=[Depends(verify_browser_origin)])
async def resend_verification_email(
    payload: EmailRequest, request: Request, tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_db_session),
) -> None:
    await send_account_email(payload, request, tasks, session, "verify")


@router.post("/password/forgot", status_code=202, dependencies=[Depends(verify_browser_origin)])
async def send_password_reset_email(
    payload: EmailRequest, request: Request, tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_db_session),
) -> None:
    await send_account_email(payload, request, tasks, session, "reset")


async def send_account_email(
    payload: EmailRequest, request: Request, tasks: BackgroundTasks,
    session: AsyncSession, purpose: Literal["verify", "reset"],
) -> None:
    require_email_delivery()
    email = str(payload.email).lower()
    await limit_auth(request, f"email-{purpose}", email)
    user = await session.scalar(select(User).where(User.email == email).with_for_update())
    eligible = (user.email_verified_at is None if purpose == "verify"
                else user.has_password or user.email_verified_at is not None) if user else False
    if user and user.is_active and eligible:
        await queue_email(session, tasks, user, purpose)
        await session.commit()


@router.post("/verification/confirm", status_code=204, dependencies=[Depends(verify_browser_origin)])
async def confirm_email(
    payload: VerifyEmailRequest, request: Request, response: Response,
    session: AsyncSession = Depends(get_db_session),
) -> None:
    await limit_auth(request, "verify")
    user, challenge = await lock_email_challenge(session, payload.token, "verify")
    if user.has_password:
        if not await has_verification_browser(request, user):
            # Existing accounts created before SMTP can confirm from their own signed-in browser.
            value = await read_session(request) if user.can_authenticate else None
            if not value or session_claims(value)[:2] != (user.id, user.auth_version):
                raise HTTPException(409, "Open this link in the browser where you registered, or sign in with your password "
                                    "in this browser and then open the link again.")
    else:
        value = await read_session(request)
        if not value or session_claims(value)[:2] != (user.id, user.auth_version):
            raise HTTPException(400, "Confirm the password used to register or restart Google sign-in")
    user.email_verified_at = datetime.now(UTC)
    await session.delete(challenge)
    await session.commit()
    if user.has_password:
        clear_verification_browser(response)


async def replace_password(session: AsyncSession, user: User, password: str) -> None:
    user.password_hash = await run_in_threadpool(hash_password, password)
    user.auth_version += 1
    await session.execute(delete(EmailChallenge).where(EmailChallenge.user_id == user.id))
    await session.commit()


@router.post("/password/reset", status_code=204, dependencies=[Depends(verify_browser_origin)])
async def reset_password(
    payload: ResetPasswordRequest, request: Request, session: AsyncSession = Depends(get_db_session),
) -> None:
    await limit_auth(request, "reset")
    user, _ = await lock_email_challenge(session, payload.token, "reset")
    user.email_verified_at = datetime.now(UTC)
    await replace_password(session, user, payload.password)


@router.post("/password/change", status_code=204, dependencies=trusted_origin)
async def change_password(
    payload: ChangePasswordRequest, request: Request, response: Response,
    user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db_session),
) -> None:
    await limit_auth(request, "reauthenticate", str(user.id))
    version = user.auth_version
    user = await session.get(User, user.id, with_for_update=True, populate_existing=True)
    if (user is None or not user.can_authenticate or user.auth_version != version
            or not await password_matches(user, payload.password)):
        raise HTTPException(401, "Current password is incorrect or session has changed")
    await replace_password(session, user, payload.new_password)
    await issue_session(request, response, user.id, user.auth_version)


@router.post("/account/deletion-email", status_code=202, dependencies=trusted_origin)
async def request_deletion_email(
    request: Request, tasks: BackgroundTasks, user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> None:
    await limit_auth(request, "email-delete", str(user.id))
    user = await session.get(User, user.id, with_for_update=True, populate_existing=True)
    if user is None or not user.can_authenticate or user.has_password or user.email_verified_at is None:
        raise HTTPException(400, "Email confirmation is unavailable for this account")
    await queue_email(session, tasks, user, "delete")
    await session.commit()


@router.post("/account/delete", status_code=204, dependencies=trusted_origin)
async def delete_account(
    payload: DeleteAccountRequest, request: Request, response: Response,
    user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db_session),
) -> None:
    await limit_auth(request, "reauthenticate", str(user.id))
    version = user.auth_version
    locked = await session.get(User, user.id, with_for_update=True, populate_existing=True)
    if locked is None or not locked.can_authenticate or locked.auth_version != version:
        raise HTTPException(401, "Session has changed")
    if locked.has_password:
        if not payload.password or not await password_matches(locked, payload.password):
            raise HTTPException(401, "Current password is incorrect")
    elif payload.token:
        await lock_email_challenge(session, payload.token, "delete", locked.id)
    else:
        raise HTTPException(400, "Request an email confirmation to delete your account")
    await remove_account(session, locked)
    clear_session_cookie(response)


@router.post("/google/start", response_model=GoogleAuthorization, dependencies=trusted_origin)
async def google_start(request: Request, response: Response) -> GoogleAuthorization:
    require_google_origin(request)
    await limit_auth(request, "google")
    return GoogleAuthorization(authorization_url=await start_google(response))


@router.post("/google/link", response_model=GoogleAuthorization, dependencies=trusted_origin)
async def google_link(
    payload: PasswordProof, request: Request, response: Response,
    user: User = Depends(get_current_user),
) -> GoogleAuthorization:
    require_google_origin(request)
    await limit_auth(request, "reauthenticate", str(user.id))
    key = browser_session_key(request)
    if not key or not getattr(request.state, "browser_session", None):
        raise HTTPException(401, "Browser session required")
    if user.google_linked:
        raise HTTPException(409, "Google is already linked")
    if not await password_matches(user, payload.password):
        raise HTTPException(401, "Current password is incorrect")
    return GoogleAuthorization(authorization_url=await start_google(response, key))


def require_google_origin(request: Request) -> None:
    settings = get_settings()
    if request.headers.get("origin") != settings.auth_web_origin:
        raise HTTPException(400, f"Open {settings.auth_web_origin} to continue with Google")


@router.get("/google/callback", include_in_schema=False)
async def google_callback(
    request: Request, tasks: BackgroundTasks, state: str = "", code: str = "", error: str = "",
    session: AsyncSession = Depends(get_db_session),
) -> RedirectResponse:
    destination = "/login"
    consumed = False
    issued_ahead = 0
    try:
        await limit_auth(request, "google-callback")
        attempt = await consume_google(request, state)
        consumed = True
        if attempt.browser_session:
            destination = "/account"
        if error == "access_denied":
            raise GoogleAuthError("authorization_canceled", "canceled")
        if error:
            raise GoogleAuthError("authorization_rejected", "unavailable")
        if not code or len(code) > 4096:
            raise GoogleAuthError("authorization_code_missing_or_invalid", "restart")
        identity = await exchange_google_code(code, attempt)
        issued_ahead = identity.issued_ahead_seconds
        if attempt.browser_session:
            if browser_session_key(request) != attempt.browser_session or not (value := await read_session(request)):
                raise GoogleAuthError("link_session_changed", "link_session")
            user_id, version, _ = session_claims(value)
            user = await session.get(User, user_id, with_for_update=True)
            if user is None or not user.can_authenticate or user.auth_version != version:
                raise GoogleAuthError("link_session_invalid", "link_session")
            if user.email != identity.email:
                raise GoogleAuthError("link_email_mismatch", "link_email")
            if user.google_linked:
                raise GoogleAuthError("link_already_present", "link_conflict")
            user.google_subject = identity.subject
            if identity.authoritative_email:
                user.email_verified_at = user.email_verified_at or datetime.now(UTC)
            await session.commit()
            log_google_callback(request, "link_completed", issued_ahead)
            return google_redirect("/account?google=linked#google-sign-in", consumed)

        user = await session.scalar(select(User).where(User.google_subject == identity.subject))
        if user is None:
            if not identity.authoritative_email and not get_settings().smtp_host:
                if await session.scalar(select(User.id).where(User.email == identity.email)) is not None:
                    raise GoogleAuthError("registration_email_conflict", "use_password")
                raise GoogleAuthError("registration_email_delivery_unavailable", "email_verification")
            user = await session.scalar(insert(User).values(
                email=identity.email, display_name=identity.email.split("@")[0][:100],
                google_subject=identity.subject, password_hash="", email_verification_required=True,
                email_verified_at=datetime.now(UTC) if identity.authoritative_email else None,
            ).on_conflict_do_nothing().returning(User))
            if user is None:
                user = await session.scalar(select(User).where(User.google_subject == identity.subject))
                if user is None:
                    raise GoogleAuthError("registration_email_conflict", "use_password")
            else:
                await provision_personal_workspace(session, user)
                if not identity.authoritative_email:
                    await queue_email(session, tasks, user, "verify")
                await session.commit()
        if not user.is_active:
            raise GoogleAuthError("account_inactive", "use_password")
        response = google_redirect("/app" if user.can_authenticate else "/verify-email?google=pending", consumed)
        await issue_session(request, response, user.id, user.auth_version)
        log_google_callback(request, "session_issued" if user.can_authenticate else "email_verification_pending",
                            issued_ahead)
        return response
    except GoogleAuthError as exc:
        reason, outcome = exc.reason, exc.outcome
    except HTTPException as exc:
        reason, outcome = (("callback_throttled", "rate_limited") if exc.status_code == 429 else
                           ("callback_service_unavailable", "unavailable"))
    except IntegrityError:
        reason, outcome = (("link_identity_conflict", "link_conflict") if destination == "/account" else
                           ("registration_integrity_conflict", "unavailable"))
    await session.rollback()
    log_google_callback(request, reason, issued_ahead)
    fragment = "#google-sign-in" if destination == "/account" else ""
    return google_redirect(f"{destination}?google={outcome}{fragment}", consumed)


def log_google_callback(request: Request, result: str, issued_ahead: int) -> None:
    google_logger.info("%s", json.dumps({
        "event": "google_oauth_callback", "correlation_id": request.state.correlation_id,
        "result": result, "issued_ahead_seconds": issued_ahead,
    }))


def google_redirect(path: str, consumed: bool) -> RedirectResponse:
    settings = get_settings()
    response = RedirectResponse(settings.auth_web_origin + path, status_code=303)
    if consumed:
        response.delete_cookie(state_cookie_name(), httponly=True, samesite="lax",
                               secure=settings.environment.lower() == "production")
    return response
