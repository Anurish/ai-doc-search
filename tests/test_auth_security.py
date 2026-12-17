from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.core.security import decode_access_token, verify_password
from app.main import app


@pytest.mark.parametrize("expiration", [None, datetime.now(UTC) - timedelta(minutes=1)])
def test_token_requires_a_future_expiration(expiration):
    claims = {"sub": str(uuid4())}
    if expiration is not None:
        claims["exp"] = expiration
    token = jwt.encode(claims, get_settings().jwt_secret, algorithm="HS256")
    with pytest.raises(jwt.InvalidTokenError):
        decode_access_token(token)


def test_invalid_password_hash_fails_closed():
    assert not verify_password("password", "unusable-hash")


@pytest.mark.parametrize("payload", [
    {"email": "invalid", "password": "private-value"},
    {"email": "user@example.com", "password": ""},
    {"email": "user@example.com", "password": "private-value" * 20},
])
def test_auth_validation_does_not_echo_credentials(payload):
    with TestClient(app) as client:
        response = client.post("/auth/login", json=payload)
    assert response.status_code == 422
    assert response.json() == {"detail": "Invalid authentication input"}
    assert response.headers["cache-control"] == "no-store"


def test_user_profile_requires_authentication():
    with TestClient(app) as client:
        response = client.get("/auth/me")
    assert response.status_code == 401


def test_token_signed_with_untrusted_key_is_rejected():
    claims = {"sub": str(uuid4()), "exp": datetime.now(UTC) + timedelta(minutes=5)}
    token = jwt.encode(claims, uuid4().hex, algorithm="HS256")
    with pytest.raises(jwt.InvalidTokenError):
        decode_access_token(token)


def test_browser_session_rotation_expiration_logout_and_csrf(monkeypatch):
    from app.core.sessions import get_session_store, session_cookie_name, session_key

    origin = get_settings().cors_origins.split(",")[0].strip()
    trusted = {"Origin": origin}
    foreign = {"Origin": "https://untrusted.example"}
    credentials = {"email": f"session-{uuid4().hex}@example.com", "password": "a-test-password"}
    cookie_name = session_cookie_name()
    organization = {"name": "Session Test", "slug": f"session-{uuid4().hex}"}

    with TestClient(app, base_url=origin) as client:
        registration = client.post("/auth/register", json={**credentials, "display_name": "Test"})
        assert registration.status_code == 201
        assert client.post("/auth/session", json=credentials, headers=foreign).status_code == 403

        login = client.post("/auth/session", json=credentials, headers=trusted)
        assert login.status_code == 200
        assert "access_token" not in login.json()
        assert "HttpOnly" in login.headers["set-cookie"]
        assert "SameSite=lax" in login.headers["set-cookie"]
        assert login.headers["cache-control"] == "no-store"
        original = client.cookies[cookie_name]
        store = get_session_store()
        assert 0 < store.ttl(session_key(original)) <= get_settings().access_token_minutes * 60
        assert client.get("/auth/me").json()["id"] == registration.json()["id"]
        assert client.post("/organizations", json=organization).status_code == 403
        assert client.post("/organizations", json=organization, headers=foreign).status_code == 403
        assert client.post("/organizations", json=organization, headers=trusted).status_code == 201

        assert client.post("/auth/session/refresh", headers=foreign).status_code == 403
        assert client.post("/auth/session/refresh", headers=trusted).status_code == 204
        refreshed = client.cookies[cookie_name]
        assert refreshed != original
        assert not store.exists(session_key(original))
        assert client.get("/auth/me").status_code == 200

        assert client.post("/auth/session", json=credentials, headers=trusted).status_code == 200
        replaced = client.cookies[cookie_name]
        assert replaced != original
        assert not store.exists(session_key(original))
        assert store.expire(session_key(replaced), 0)
        assert client.get("/auth/me").status_code == 401

        assert client.post("/auth/session", json=credentials, headers=trusted).status_code == 200
        current = client.cookies[cookie_name]
        assert client.post("/auth/logout", headers=foreign).status_code == 403
        assert client.get("/auth/me").status_code == 200
        logout = client.post("/auth/logout", headers=trusted)
        assert logout.status_code == 204
        assert "Max-Age=0" in logout.headers["set-cookie"]
        assert not store.exists(session_key(current))
        assert client.get("/auth/me").status_code == 401
        assert client.get("/auth/me", headers={"Cookie": f"{cookie_name}={current}"}).status_code == 401

    monkeypatch.setattr(get_settings(), "environment", "production")
    with TestClient(app, base_url="https://api.example.com") as client:
        login = client.post("/auth/session", json=credentials, headers=trusted)
        assert login.status_code == 200
        assert login.headers["set-cookie"].startswith("__Host-documind_session=")
        assert "Secure" in login.headers["set-cookie"]
        assert client.get("/auth/me").status_code == 200
        assert client.post("/auth/logout", headers=trusted).status_code == 204


def test_password_recovery_rate_limit_uses_normalized_account(monkeypatch):
    monkeypatch.setattr(get_settings(), "smtp_host", "synthetic-mailbox.invalid")
    email = f"recovery-{uuid4().hex}@example.com"
    with TestClient(app) as client:
        for _ in range(5):
            assert client.post("/auth/password/forgot", json={"email": email}).status_code == 202
        blocked = client.post("/auth/password/forgot", json={"email": email.upper()})
        assert blocked.status_code == 429
        assert 0 < int(blocked.headers["retry-after"]) <= 900
        assert email not in blocked.text


def test_login_and_signup_throttling_and_bearer_logout(monkeypatch):
    monkeypatch.setattr(get_settings(), "smtp_host", "")
    email = f"throttle-{uuid4().hex}@example.com"
    credentials = {"email": email, "password": "synthetic-test-password"}
    with TestClient(app) as client:
        assert client.post("/auth/register", json={**credentials, "display_name": "Synthetic"}).status_code == 201
        for _ in range(4):
            assert client.post("/auth/register", json={**credentials, "display_name": "Synthetic"}).status_code == 409
        assert client.post("/auth/register", json={**credentials, "display_name": "Synthetic"}).status_code == 429
        token = client.post("/auth/login", json=credentials).json()["access_token"]
        bearer = {"Authorization": f"Bearer {token}"}
        assert client.get("/auth/me", headers=bearer).status_code == 200
        assert client.post("/auth/logout", headers=bearer).status_code == 204
        assert client.get("/auth/me", headers=bearer).status_code == 401
        for _ in range(11):
            assert client.post("/auth/login", json={**credentials, "password": "invalid"}).status_code == 401
        assert client.post("/auth/login", json=credentials).status_code == 429


def test_production_requires_random_signing_material_https_and_encrypted_email():
    from pydantic import ValidationError

    settings = {
        "_env_file": None,
        "environment": "production",
        "POSTGRES_DB": "synthetic",
        "POSTGRES_USER": "synthetic",
        "POSTGRES_PASSWORD": "synthetic",
        "RUSTFS_ACCESS_KEY": "synthetic",
        "RUSTFS_SECRET_KEY": "synthetic",
        "QDRANT_API_KEY": "synthetic",
        "REDIS_PASSWORD": "synthetic",
        "JWT_SECRET": uuid4().hex + uuid4().hex,
        "auth_web_origin": "https://documind.example.com",
        "cors_origins": "https://documind.example.com",
        "google_redirect_uri": "",
        "smtp_host": "smtp.example.com",
        "smtp_from": "accounts@example.com",
        "smtp_username": "",
        "smtp_password": None,
    }
    assert not Settings(**settings).google_enabled
    codespaces = settings | {"environment": "codespaces", "smtp_host": ""}
    assert Settings(**codespaces).secure_cookies
    for changes in (
        {"JWT_SECRET": "weak-key"},
        {"cors_origins": "http://127.0.0.1:3000", "auth_web_origin": "http://127.0.0.1:3000"},
        {"smtp_host": "smtp.example.com", "smtp_security": "none"},
    ):
        with pytest.raises(ValidationError):
            Settings(**(codespaces | changes))
    for changes in (
        {"JWT_SECRET": "weak-key"},
        {"cors_origins": "http://documind.example.com", "auth_web_origin": "http://documind.example.com"},
        {"smtp_host": ""},
        {"smtp_security": "none"},
    ):
        with pytest.raises(ValidationError):
            Settings(**(settings | changes))
