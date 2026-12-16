"""Browser-only synthetic Google and mailbox fixtures. Never mount in a deployed API."""

import asyncio
import base64
import json
import os
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from secrets import token_urlsafe
from types import SimpleNamespace
from urllib.parse import parse_qs, urlencode

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException, Request
from fastapi.responses import RedirectResponse

from app.core import account_email, google_auth
from app.core.config import get_settings
from app.core.sessions import browser_session_key, get_session_store, session_operation
from app.main import app as app

settings = get_settings()
if (os.getenv("DOCUMIND_AUTH_BROWSER_FIXTURE") != "1" or settings.environment != "local"
        or settings.postgres_port != 45433 or settings.redis_port != 46379
        or settings.smtp_host != "synthetic-mailbox.invalid"
        or settings.google_client_id != "synthetic-auth.apps.googleusercontent.com"):
    raise RuntimeError("The authentication fixture requires the isolated auth test services")

key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
jwk.update({"kid": "fixture", "use": "sig"})
codes = {}
mailbox = {}


def capture_email(recipient, purpose, link):
    subject = account_email.EMAIL_ACTIONS[purpose][0]
    mailbox[(recipient, subject)] = link


def oauth_response(request: httpx.Request) -> httpx.Response:
    if str(request.url) == google_auth.GOOGLE_KEYS_URL:
        return httpx.Response(200, json={"keys": [jwk]})
    if str(request.url) != google_auth.GOOGLE_TOKEN_URL:
        return httpx.Response(404)
    form = parse_qs(request.content.decode())
    attempt = codes.pop(form["code"][0], None)
    if not attempt:
        return httpx.Response(400)
    verifier = form["code_verifier"][0]
    challenge = base64.urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip("=")
    if challenge != attempt["challenge"]:
        return httpx.Response(400)
    now = datetime.now(UTC)
    token = jwt.encode({
        "iss": "https://accounts.google.com", "aud": settings.google_client_id,
        "exp": now + timedelta(minutes=5), "iat": now, "sub": attempt["subject"],
        "nonce": attempt["nonce"], "email": attempt["email"], "email_verified": True,
    }, key, algorithm="RS256", headers={"kid": "fixture"})
    return httpx.Response(200, json={"id_token": token})


account_email.deliver_email = capture_email
google_auth.httpx = SimpleNamespace(
    HTTPError=httpx.HTTPError,
    AsyncClient=lambda **options: httpx.AsyncClient(transport=httpx.MockTransport(oauth_response), **options),
)


@app.get("/__auth_test/authorize")
async def authorize(state: str, nonce: str, challenge: str, subject: str, email: str):
    if not email.startswith("auth-test-"):
        raise HTTPException(400, "Synthetic accounts only")
    code = token_urlsafe(24)
    codes[code] = {"nonce": nonce, "challenge": challenge, "subject": subject, "email": email}
    return RedirectResponse(settings.google_redirect_uri + "?" + urlencode({"state": state, "code": code}))


@app.get("/__auth_test/mail")
async def email_link(email: str, subject: str):
    if (link := mailbox.get((email, subject))) is None:
        raise HTTPException(404)
    return {"link": link}


@app.post("/__auth_test/expire", status_code=204)
async def expire(request: Request):
    key = browser_session_key(request)
    if key:
        await session_operation(get_session_store().delete, key)


if __name__ == "__main__":
    import uvicorn

    if os.name == "nt":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    uvicorn.run(app, host="127.0.0.1", port=48311, access_log=False)
