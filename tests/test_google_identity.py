import json
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from app.core.config import get_settings
from app.core.google_auth import validate_google_token


@pytest.fixture(scope="module")
def signing_keys():
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(private.public_key()))
    public.update(kid="synthetic", use="sig")
    return private, public


@pytest.fixture
def google_claims(monkeypatch):
    client_id = "fixture.apps.googleusercontent.com"
    monkeypatch.setattr(get_settings(), "google_client_id", client_id)
    now = datetime.now(UTC)
    return {
        "iss": "https://accounts.google.com",
        "aud": client_id,
        "exp": now + timedelta(minutes=5),
        "iat": now,
        "nonce": "fixture-nonce",
        "email": "Example@gmail.com",
        "email_verified": True,
        "sub": "fixture-subject",
    }


def test_google_validates_and_normalizes_identity(signing_keys, google_claims):
    private, public = signing_keys
    token = jwt.encode(google_claims, private, algorithm="RS256", headers={"kid": public["kid"]})
    identity = validate_google_token(token, [public], "fixture-nonce")
    assert (identity.subject, identity.email, identity.authoritative_email) == (
        "fixture-subject", "example@gmail.com", True,
    )


@pytest.mark.parametrize(("claim", "value"), [
    ("iss", "https://untrusted.example"), ("aud", "different-app"),
    ("exp", 1), ("nonce", "different-request"), ("email_verified", False),
    ("azp", "different-app"), ("sub", ""),
])
def test_google_rejects_invalid_identity_claims(signing_keys, google_claims, claim, value):
    private, public = signing_keys
    token = jwt.encode({**google_claims, claim: value}, private,
                       algorithm="RS256", headers={"kid": public["kid"]})
    with pytest.raises(jwt.InvalidTokenError):
        validate_google_token(token, [public], "fixture-nonce")


def test_google_rejects_invalid_signature(signing_keys, google_claims):
    _, public = signing_keys
    unrelated = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    token = jwt.encode(google_claims, unrelated, algorithm="RS256", headers={"kid": public["kid"]})
    with pytest.raises(jwt.InvalidSignatureError):
        validate_google_token(token, [public], "fixture-nonce")
