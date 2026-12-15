import base64
import json
from dataclasses import asdict, dataclass
from hashlib import sha256
from hmac import compare_digest
from secrets import token_urlsafe
from urllib.parse import urlencode

import httpx
import jwt
from email_validator import EmailNotValidError, validate_email
from fastapi import HTTPException, Request, Response

from app.core.config import get_settings
from app.core.security import token_digest
from app.core.sessions import get_session_store, session_operation

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_KEYS_URL = "https://www.googleapis.com/oauth2/v3/certs"
ATTEMPT_SECONDS = 300


@dataclass(frozen=True)
class GoogleAttempt:
    nonce: str
    verifier: str
    browser_session: str | None


@dataclass(frozen=True)
class GoogleIdentity:
    subject: str
    email: str
    authoritative_email: bool


def state_cookie_name() -> str:
    return "__Host-documind_google" if get_settings().environment.lower() == "production" else "documind_google"


async def start_google(response: Response, browser_session: str | None = None) -> str:
    settings = get_settings()
    if not settings.google_enabled:
        raise HTTPException(503, "Google sign-in is unavailable")
    state = token_urlsafe(32)
    attempt = GoogleAttempt(token_urlsafe(32), token_urlsafe(48), browser_session)
    await session_operation(
        get_session_store().set, f"documind:google:{token_digest(state)}",
        json.dumps(asdict(attempt)), ex=ATTEMPT_SECONDS,
    )
    response.set_cookie(state_cookie_name(), state, max_age=ATTEMPT_SECONDS,
                        httponly=True, secure=settings.environment.lower() == "production", samesite="lax")
    challenge = base64.urlsafe_b64encode(sha256(attempt.verifier.encode()).digest()).decode().rstrip("=")
    return GOOGLE_AUTH_URL + "?" + urlencode({
        "client_id": settings.google_client_id, "redirect_uri": settings.google_redirect_uri,
        "response_type": "code", "scope": "openid email", "state": state, "nonce": attempt.nonce,
        "code_challenge": challenge, "code_challenge_method": "S256", "prompt": "select_account",
    })


async def consume_google(request: Request, state: str) -> GoogleAttempt:
    cookie = request.cookies.get(state_cookie_name(), "")
    if (not get_settings().google_enabled or len(state) != 43 or not state.isascii()
            or not cookie.isascii() or not compare_digest(cookie, state)):
        raise HTTPException(400, "Invalid Google sign-in attempt")
    data = await session_operation(get_session_store().getdel, f"documind:google:{token_digest(state)}")
    if not data:
        raise HTTPException(400, "Invalid Google sign-in attempt")
    return GoogleAttempt(**json.loads(data))


def validate_google_token(token: str, keys: list[dict], nonce: str) -> GoogleIdentity:
    settings = get_settings()
    header = jwt.get_unverified_header(token)
    if header.get("alg") != "RS256" or not isinstance(header.get("kid"), str):
        raise jwt.InvalidTokenError("Invalid signing header")
    key = next((item for item in keys if item.get("kid") == header["kid"]), None)
    if not key or key.get("kty") != "RSA" or key.get("use") != "sig":
        raise jwt.InvalidTokenError("Unknown signing key")
    claims = jwt.decode(
        token, jwt.PyJWK.from_dict(key, algorithm="RS256"), algorithms=["RS256"],
        issuer=["https://accounts.google.com", "accounts.google.com"],
        audience=settings.google_client_id,
        options={"require": ["iss", "aud", "exp", "iat", "sub", "nonce", "email", "email_verified"],
                 "strict_aud": True},
    )
    if (claims["nonce"] != nonce or claims["email_verified"] is not True
            or claims.get("azp", settings.google_client_id) != settings.google_client_id
            or not claims["sub"] or len(claims["sub"]) > 255):
        raise jwt.InvalidTokenError("Invalid identity")
    email = validate_email(claims["email"], check_deliverability=False).normalized.lower()
    hosted_domain = claims.get("hd")
    authoritative_email = email.endswith("@gmail.com") or (
        isinstance(hosted_domain, str) and hosted_domain.lower() == email.rsplit("@", 1)[1]
    )
    return GoogleIdentity(claims["sub"], email, authoritative_email)


async def exchange_google_code(code: str, attempt: GoogleAttempt) -> GoogleIdentity:
    settings = get_settings()
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            response = await client.post(GOOGLE_TOKEN_URL, data={
                "grant_type": "authorization_code", "code": code, "code_verifier": attempt.verifier,
                "client_id": settings.google_client_id, "redirect_uri": settings.google_redirect_uri,
                "client_secret": settings.google_client_secret.get_secret_value() if settings.google_client_secret else "",
            })
            response.raise_for_status()
            token = response.json()["id_token"]
            keys = await client.get(GOOGLE_KEYS_URL)
            keys.raise_for_status()
        return validate_google_token(token, keys.json()["keys"], attempt.nonce)
    except (httpx.HTTPError, jwt.PyJWTError, EmailNotValidError, ValueError, TypeError, KeyError):
        raise HTTPException(401, "Google sign-in could not be verified") from None
