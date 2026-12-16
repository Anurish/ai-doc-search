import logging
import smtplib
import ssl
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from html import escape
from secrets import token_urlsafe
from typing import Literal

from fastapi import BackgroundTasks, HTTPException
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.middleware import request_correlation
from app.core.security import token_digest
from app.models.identity import EmailChallenge, User

logger = logging.getLogger(__name__)
verification_logger = logging.getLogger("uvicorn.error.documind.verification")
EmailPurpose = Literal["verify", "reset", "delete"]
EMAIL_ACTIONS: dict[EmailPurpose, tuple[str, str, int]] = {
    "verify": ("Verify your email — DocuMind", "/verify-email", 60),
    "reset": ("Reset your DocuMind password", "/reset-password", 30),
    "delete": ("Confirm your DocuMind account deletion", "/account", 15),
}


def deliver_email(recipient: str, purpose: EmailPurpose, link: str) -> None:
    settings = get_settings()
    subject, _, minutes = EMAIL_ACTIONS[purpose]
    instructions = ("Confirm your email address to activate your DocuMind account."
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
    digest = token_digest(token)
    candidate = await session.scalar(select(EmailChallenge.user_id).where(
        EmailChallenge.digest == digest, EmailChallenge.purpose == purpose,
    ))
    if candidate is None or (user_id is not None and candidate != user_id):
        raise HTTPException(400, "This link is invalid, expired, or already used")
    # Account mutations lock the user before changing any challenges.
    user = await session.get(User, candidate, with_for_update=True, populate_existing=True)
    challenge = await session.get(
        EmailChallenge, (candidate, purpose), with_for_update=True, populate_existing=True,
    )
    if (user is None or not user.is_active or challenge is None
            or challenge.digest != digest or challenge.expires_at <= datetime.now(UTC)):
        raise HTTPException(400, "This link is invalid, expired, or already used")
    return user, challenge
