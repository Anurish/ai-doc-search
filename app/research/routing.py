"""Process-local observations for the single API process. Never stores request data."""
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from math import isfinite
from time import monotonic
from hashlib import sha256
from math import ceil

from app.core.sessions import get_session_store, session_operation
from typing import Literal

from pydantic import BaseModel

from app.core.config import Profile, Settings
from app.research.providers import configured_providers

Provider = Literal["groq", "gemini", "openai"]
Preference = Literal["balanced", "cost", "latency"]


class RouteRequest(BaseModel):
    preference: Preference = "balanced"
    graph: bool = False
    synthesis: bool = False


class Recommendation(BaseModel):
    provider: Provider | None
    reason: str


# Relative deployment preferences, not measured benchmarks or vendor prices.
DEFAULTS = {
    "openai/gpt-oss-20b": Profile(capability=2, cost=1, latency_ms=900),
    "gemini-3.1-flash-lite": Profile(capability=2, cost=1, latency_ms=1500),
    "gpt-5.4-mini": Profile(capability=3, cost=2, latency_ms=2200),
}


@dataclass
class Health:
    until: float = 0
    latency: float = 0
    measured: float = 0


_health: dict[tuple[str, str], Health] = {}
COOLDOWNS = {
    "rate_limited": 60, "timeout": 30, "provider_unavailable": 30,
    "provider_error": 15, "model_unavailable": 600,
    "provider_billing_unavailable": 900, "provider_authentication_failed": 900,
    "provider_access_denied": 900,
}


def retry_seconds(value: str | None) -> float:
    if not value:
        return 0
    try:
        seconds = float(value)
    except ValueError:
        try:
            seconds = (parsedate_to_datetime(value) - datetime.now(UTC)).total_seconds()
        except (ValueError, TypeError, OverflowError):
            return 0
    return seconds if isfinite(seconds) and seconds > 0 else 0


def observe(provider: str, model: str, status: str, elapsed_ms: float, retry_after=None):
    health = _health.setdefault((provider, model), Health())
    now = monotonic()
    if status == "received":
        health.latency = (health.latency * .7 + elapsed_ms * .3
                          if health.latency and now - health.measured < 900 else elapsed_ms)
        health.measured = now
    elif status in COOLDOWNS:
        delay = retry_seconds(retry_after) or COOLDOWNS[status]
        health.until = max(health.until, now + delay)


def paid_providers(settings: Settings) -> set[str]:
    return {p.strip().lower() for p in getattr(settings, "research_paid_providers", "").split(",") if p.strip()}


def permitted(settings: Settings, provider: str) -> bool:
    return provider not in paid_providers(settings) or settings.research_allow_paid


def health_key(settings: Settings, provider: str, *, credential=False):
    secret = getattr(settings, provider + "_api_key")
    if not secret:
        return None
    fingerprint = sha256(secret.get_secret_value().encode()).hexdigest()
    target = "credential" if credential else getattr(settings, provider + "_model")
    return f"documind:provider:{provider}:{fingerprint}:{target}"


async def unavailable(settings: Settings, providers: list[str], *, credentials_only=False) -> set[str]:
    keys = {key: provider for provider in providers
            for credential in ([True] if credentials_only else [True, False])
            if (key := health_key(settings, provider, credential=credential))}
    if not keys:
        return set()
    values = await session_operation(get_session_store().mget, list(keys))
    return {provider for provider, value in zip(keys.values(), values, strict=True) if value}


async def record_attempt(settings: Settings, provider: str, status: str, elapsed_ms: float, retry_after=None):
    model = getattr(settings, provider + "_model")
    observe(provider, model, status, elapsed_ms, retry_after)
    if status not in COOLDOWNS:
        return
    invalid = status == "provider_authentication_failed"
    key = health_key(settings, provider, credential=invalid)
    if key:
        delay = max(1, ceil(_health[provider, model].until - monotonic()))
        await session_operation(get_session_store().set, key, status, ex=None if invalid else delay)


async def choose_provider(settings: Settings, request: RouteRequest) -> Recommendation:
    blocked = await unavailable(settings, configured_providers(settings))
    return recommend(settings, request, blocked=blocked)


def recommend(settings: Settings, request: RouteRequest, *, blocked=()) -> Recommendation:
    ranked = []
    now = monotonic()
    for provider in configured_providers(settings):
        if provider in blocked or not permitted(settings, provider):
            continue
        model = getattr(settings, provider + "_model")
        health = _health.get((provider, model), Health())
        if health.until > now:
            continue
        profile = settings.research_routing_profiles.get(model) or DEFAULTS.get(model, Profile())
        if profile.capability < (2 if request.graph or request.synthesis else 1):
            continue
        latency = health.latency if health.latency and now - health.measured < 900 else profile.latency_ms
        balance = profile.cost + latency / 1000 - profile.capability * (3 if request.synthesis or request.graph else 1)
        primary = {"cost": profile.cost, "latency": latency, "balanced": balance}[request.preference]
        ranked.append((provider in paid_providers(settings), primary, balance, provider))
    if not ranked:
        return Recommendation(provider=None, reason="No eligible cloud model is currently available.")
    reason = {"cost": "Lower configured cost", "latency": "Lower estimated latency",
              "balanced": "Balanced capability, cost and latency"}[request.preference]
    return Recommendation(provider=min(ranked)[-1], reason=reason)
