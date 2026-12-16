import logging
import smtplib
import ssl
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from html import escape
from secrets import token_urlsafe
from typing import Literal

from fastapi import BackgroundTasks, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.middleware import request_correlation
from app.core.security import token_digest
from app.core.sessions import SESSION_TOKEN_PATTERN, get_session_store, session_operation
from app.models.identity import EmailChallenge, User

logger = logging.getLogger(__name__)
verification_logger = logging.getLogger("uvicorn.error.documind.verification")
EmailPurpose = Literal["verify", "reset", "delete"]
EMAIL_ACTIONS: dict[EmailPurpose, tuple[str, str, int]] = {
    "verify": ("Verify your email — DocuMind", "/verify-email", 60),
    "reset": ("Reset your DocuMind password", "/reset-password", 30),
    "delete": ("Confirm your DocuMind account deletion", "/account", 15),
}
VERIFICATION_BROWSER_SECONDS = 24 * 60 * 60


def verification_browser_cookie() -> str:
    return ("__Host-documind_verify" if get_settings().environment.lower() == "production"
            else "documind_verify")


async def set_verification_browser(request: Request, response: Response, user: User | None) -> None:
    previous = request.cookies.get(verification_browser_cookie(), "")
    token = token_urlsafe(32)
    proof = f"{user.id}:{user.auth_version}" if user is not None else None
    if user is None and SESSION_TOKEN_PATTERN.fullmatch(previous):
        # Preserve any prior proof without returning a distinguishable cookie on duplicate signup.
        proof = await session_operation(get_session_store().get, f"documind:verify-browser:{token_digest(previous)}")
    if proof is not None:
        await session_operation(get_session_store().set, f"documind:verify-browser:{token_digest(token)}",
                                proof, ex=VERIFICATION_BROWSER_SECONDS)
    response.set_cookie(verification_browser_cookie(), token, max_age=VERIFICATION_BROWSER_SECONDS,
                        httponly=True, secure=get_settings().environment.lower() == "production",
                        samesite="lax", path="/")


async def has_verification_browser(request: Request, user: User) -> bool:
    token = request.cookies.get(verification_browser_cookie(), "")
    if not SESSION_TOKEN_PATTERN.fullmatch(token):
        return False
    proof = await session_operation(get_session_store().get, f"documind:verify-browser:{token_digest(token)}")
    return proof == f"{user.id}:{user.auth_version}"


def clear_verification_browser(response: Response) -> None:
    response.delete_cookie(verification_browser_cookie(), httponly=True,
                           secure=get_settings().environment.lower() == "production", samesite="lax", path="/")


def deliver_email(recipient: str, purpose: EmailPurpose, link: str) -> None:
    settings = get_settings()
    subject, _, minutes = EMAIL_ACTIONS[purpose]
    instructions = ("Open this link in the browser where you registered to confirm your email address."
                    if purpose == "verify" else subject)
    expiry = f"This link expires in {minutes} minutes. If you did not request this, you can ignore this email."
    message = EmailMessage()
    message["From"] = settings.smtp_from
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(f"{instructions}\n\n{link}\n\n{expiry}")
    if purpose == "verify":
        message.add_alternative(
            f'<p>{instructions}</p><p><a href="{escape(link, quote=True)}" '
            'style="display:inline-block;padding:12px 20px;background:#12695f;color:#fff;'
            'border-radius:6px;text-decoration:none">Verify Email</a></p>'
            f"<p>{expiry}</p>",
            subtype="html",
        )
    try:
        context = ssl.create_default_context()
        with (
            smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=10, context=context)
            if settings.smtp_security == "tls"
            else smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10)
        ) as connection:
            if settings.smtp_security == "starttls":
                connection.starttls(context=context)
            if settings.smtp_username and settings.smtp_password:
                connection.login(settings.smtp_username, settings.smtp_password.get_secret_value())
            connection.send_message(message)
    except (OSError, smtplib.SMTPException, ValueError) as exc:
        if purpose != "verify":
            logger.warning("Account email delivery failed")
            return
        status = None
        if isinstance(exc, smtplib.SMTPRecipientsRefused):
            status = exc.recipients.get(recipient, (None, b""))[0]
        elif isinstance(exc, smtplib.SMTPResponseException):
            status = exc.smtp_code
        verification_logger.warning(
            "Verification email delivery failed request_id=%s reason=%s smtp_status=%s",
            request_correlation.get(), type(exc).__name__, status,
        )
    else:
        if purpose == "verify":
            verification_logger.info("Verification email accepted by SMTP request_id=%s", request_correlation.get())


def require_email_delivery() -> None:
    if not get_settings().smtp_host:
        raise HTTPException(503, "Account email is unavailable")


async def queue_email(
    session: AsyncSession, tasks: BackgroundTasks, user: User, purpose: EmailPurpose,
) -> None:
    require_email_delivery()
    _, path, minutes = EMAIL_ACTIONS[purpose]
    token = token_urlsafe(32)
    values = {"digest": token_digest(token), "expires_at": datetime.now(UTC) + timedelta(minutes=minutes)}
    await session.execute(
        insert(EmailChallenge).values(user_id=user.id, purpose=purpose, **values)
        .on_conflict_do_update(index_elements=[EmailChallenge.user_id, EmailChallenge.purpose], set_=values)
    )
    tasks.add_task(deliver_email, user.email, purpose, f"{get_settings().auth_web_origin}{path}#token={token}")


async def lock_email_challenge(
    session: AsyncSession, token: str, purpose: EmailPurpose, user_id=None,
) -> tuple[User, EmailChallenge]:
    invalid_message = ("This verification link is invalid or has already been used. Sign in if your email is verified, "
                       "or request a new link." if purpose == "verify" else "This link is invalid, expired, or already used")
    digest = token_digest(token)
    candidate = await session.scalar(select(EmailChallenge.user_id).where(
        EmailChallenge.digest == digest, EmailChallenge.purpose == purpose,
    ))
    if candidate is None or (user_id is not None and candidate != user_id):
        raise HTTPException(400, invalid_message)
    # Account mutations lock the user before changing any challenges.
    user = await session.get(User, candidate, with_for_update=True, populate_existing=True)
    challenge = await session.get(
        EmailChallenge, (candidate, purpose), with_for_update=True, populate_existing=True,
    )
    if user is None or not user.is_active or challenge is None or challenge.digest != digest:
        raise HTTPException(400, invalid_message)
    if challenge.expires_at <= datetime.now(UTC):
        raise HTTPException(400, "This verification link has expired. Request a new link."
                            if purpose == "verify" else invalid_message)
    return user, challenge
