from types import SimpleNamespace

import pytest

from app.core.config import Profile
from app.research import routing


@pytest.fixture
def models(monkeypatch):
    monkeypatch.setattr(routing, "_health", {})
    return SimpleNamespace(
        research_cloud_enabled=True, groq_api_key=True, openai_api_key=True, gemini_api_key=True,
        groq_model="a", gemini_model="b", openai_model="c",
        research_routing_profiles={
            "a": Profile(cost=1, capability=1, latency_ms=50),
            "b": Profile(cost=2, capability=2, latency_ms=500),
            "c": Profile(cost=3, capability=3, latency_ms=1000),
        },
    )


def route(models, **kw):
    return routing.recommend(models, routing.RouteRequest(**kw)).provider


def test_capability_preference_and_observed_latency(models):
    assert route(models, preference="cost") == "groq"
    assert route(models, preference="cost", graph=True) == "gemini"
    assert route(models, synthesis=True) == "openai"
    assert route(models, preference="latency", synthesis=True) == "gemini"
    routing.observe("gemini", "b", "received", 3000)
    assert route(models, preference="latency", synthesis=True) == "openai"
    models.research_cloud_enabled = False
    assert route(models) is None


def test_cooldown_and_credentials(models, monkeypatch):
    monkeypatch.setattr(routing, "monotonic", lambda: 1)
    models.openai_api_key = None
    routing.observe("groq", "a", "rate_limited", 10, "120")
    assert route(models) == "gemini"
    routing.observe("gemini", "b", "provider_authentication_failed", 10)
    assert route(models) is None
    monkeypatch.setattr(routing, "monotonic", lambda: 120)
    assert route(models) is None
    monkeypatch.setattr(routing, "monotonic", lambda: 121)
    assert route(models) == "groq"
    assert routing.retry_seconds("NaN") == routing.retry_seconds("bad") == 0
