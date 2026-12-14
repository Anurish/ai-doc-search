from datetime import UTC, date, datetime
from types import SimpleNamespace

import pytest
from pydantic import SecretStr

from app.api.schemas import ChatRequest
from app.document_policy import PolicyMetadata
from app.research.temporal import resolve_scope
from app.research import routing


def scope(q):
    return resolve_scope(ChatRequest(question=q), datetime(2026, 12, 14, tzinfo=UTC))


def test_specific_dates_do_not_span_intermediate_editions():
    snapshots = scope("Compare 2023-05-08 and 2025-07-01.")
    period = scope("Which terms ran from 2023-05-08 through 2025-07-01?")
    middle = PolicyMetadata(valid_from=date(2024, 1, 1), valid_to=date(2025, 1, 1))
    assert not snapshots.applies(middle) and period.applies(middle)
    assert scope("Compare approvals on 2024-02-29").day == date(2024, 2, 29)
    assert scope("Critically evaluate all three revisions").all_versions
    future = PolicyMetadata(valid_from=date(2030, 1, 1), open_ended=True)
    assert not scope("What costs are reimbursed?").applies(future)
    assert not snapshots.applies(future)
    assert not period.applies(future)
    assert not period.applies(PolicyMetadata(valid_from=date(2024, 1, 1)))


def test_free_eligibility_and_rotation(monkeypatch):
    settings = SimpleNamespace(
        research_cloud_enabled=True, groq_api_key=SecretStr("fake1"), gemini_api_key=SecretStr("fake2"),
        openai_api_key=SecretStr("fake3"), research_allow_paid=False, research_paid_providers="openai",
        groq_model="a", gemini_model="b", openai_model="gpt-5.4-mini", research_routing_profiles={},
    )
    monkeypatch.setattr(routing, "_health", {})
    request = routing.RouteRequest(synthesis=True)
    assert routing.recommend(settings, request, blocked={"groq"}).provider == "gemini"
    assert routing.recommend(settings, request, blocked={"groq","gemini"}).provider is None
    settings.research_allow_paid = True
    assert routing.recommend(settings, request).provider != "openai"
    key = routing.health_key(settings, "gemini", credential=True)
    assert "fake2" not in key
    settings.gemini_api_key = SecretStr("replacement")
    assert routing.health_key(settings, "gemini", credential=True) != key


async def test_redis_blocks_rejected_credential_across_process_state(monkeypatch):
    import os
    from uuid import uuid4
    from app.core.config import get_settings
    from app.core.sessions import get_session_store, session_operation
    if not os.getenv("DOCUMIND_TEST_API"):
        pytest.skip("Requires isolated Redis")
    settings = get_settings().model_copy(update={"gemini_api_key": SecretStr(uuid4().hex)})
    monkeypatch.setattr(routing, "_health", {})
    key = routing.health_key(settings, "gemini", credential=True)
    try:
        await routing.record_attempt(settings, "gemini", "provider_authentication_failed", 5)
        routing._health.clear()
        assert await routing.unavailable(settings, ["gemini"]) == {"gemini"}
        settings.gemini_api_key = SecretStr(uuid4().hex)
        assert not await routing.unavailable(settings, ["gemini"])
    finally:
        await session_operation(get_session_store().delete, key)


def test_missing_objective_overrides_high_aggregate_confidence():
    from app.research.local_evidence import Finding, LocalEvidence, covers_objectives
    passage = "The director approves purchases."
    source = SimpleNamespace(policy_metadata=None, text=passage, document_name="manual.pdf")
    local = LocalEvidence([Finding("test", passage, 1.0)], [source], True, True)
    question = "Who approves purchases and which exceptions waive receipts?"
    assert not covers_objectives(question, local, scope(question), {})
    local.findings.append(Finding("second", "No exceptions waive receipts.", 1.0))
    assert covers_objectives(question, local, scope(question), {})


def test_exclusive_deadline_condition_must_match_cited_text():
    from uuid import uuid4
    from app.research.graph import Answer, Claim, Condition, grounded_claims
    source = uuid4()
    clause = "Apply before June 9. The cutoff day is excluded."
    evidence = {str(source): {"text": clause}}
    def candidate(quote):
        condition = Condition(source_id=source, quote=quote, applicability="applies")
        return Claim(kind="limit", text="Application deadline", conditions=[condition])
    valid = candidate(clause)
    altered = candidate("Apply by June 9.")
    assert grounded_claims(Answer(claims=[valid, altered]), evidence, {}) == [valid]
