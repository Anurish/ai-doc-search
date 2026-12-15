from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage
from langchain_core.tools import StructuredTool

from app.api.routes.retrieval import Source
from app.document_policy import PolicyMetadata
from app.research.graph import recovered_arithmetic, run_research
from app.research.local_evidence import recovered_findings, recovery_context, render_local_findings
from app.research.provider_policy import provider_failure, retry_delay
from app.research.temporal import TemporalScope
from app.research.tools import build_tools


class Rejected(Exception):
    status_code = 413
    body = {"error": {"code": "rate_limit_exceeded"}}
    response = SimpleNamespace(headers={"retry-after": "1"})


class Script:
    def __init__(self, *actions):
        self.actions = iter(actions)

    def bind_tools(self, tools):
        return self

    async def ainvoke(self, messages):
        action = next(self.actions)
        if action is None:
            raise Rejected()
        return AIMessage(content="", tool_calls=[dict(name=action[0], args=action[1], id=str(uuid4()))])


def chunk(text):
    return dict(source_id=str(uuid4()), document_id=str(uuid4()), document_name="rules.txt",
                section=None, page=1, position=0, text=text)


def test_413_quota_is_distinct_from_generic_size_error():
    exc = Rejected()
    assert provider_failure(exc) == "rate_limited"
    assert retry_delay(exc) is None
    exc.body = {}
    assert provider_failure(exc) == "provider_error"


@pytest.mark.parametrize("stage", ["before", "hybrid", "graph", "temporal", "synthesis", "review"])
async def test_preserve_evidence_across_failures(monkeypatch, stage):
    primary = chunk("Freight capacity is 75 units.")
    other = chunk("Freight capacity is 90 units.")
    async def find(query: str):
        return [primary]

    async def connected(entity: str):
        return [other]

    monkeypatch.setattr("app.research.tools.scoped_documents", AsyncMock(return_value={}))
    tools = [StructuredTool.from_function(coroutine=f, name=name, description="retrieve") for f, name in (
        (find, "hybrid_search"), (find, "temporal_search"), (connected, "graph_search"))]
    tools.append(next(t for t in build_tools(None, None, None, None, []) if t.name == "calculator"))
    actions = []
    if stage != "before":
        actions.append(("temporal_search" if stage == "temporal" else "hybrid_search",
                        {"query": "freight capacity"}))
    if stage == "graph":
        actions.append(("graph_search", {"entity": "Freight"}))
    if stage in {"synthesis", "review"}:
        actions.append(("calculator", {"operation": "multiply",
            "left": {"origin": "source", "value": 75, "reference": primary["source_id"]},
            "right": {"origin": "user", "value": 3, "reference": "3 trips"}}))

    class Final:
        async def ainvoke(self, messages):
            if stage == "review" and "Review the candidate" not in messages[0].content:
                return AIMessage(content='{"claims":[{"kind":"calculation","text":"225 units",'
                                         '"calculation_ids":["calculation-1"]}]}')
            raise Rejected()

    settings = SimpleNamespace(research_timeout=30, research_token_budget=100000, research_tool_calls=9,
                               research_search_attempts=6, research_context_chars=8500,
                               research_provider_calls=4 if stage in {"synthesis", "review"} else 7)
    question = "Instead use 3 trips."
    result = await run_research(question, Script(*actions, None), tools, AsyncMock(), settings,
                                final_model=Final())
    assert result["status"] == "rate_limited"
    assert result["provider_calls"] == len(actions) + 1 + (stage == "review")
    assert len(result["evidence"]) == (0 if stage == "before" else 2 if stage == "graph" else 1)
    if stage == "before":
        return
    assert "freight capacity" in result["retrieval_queries"]
    assert "freight capacity" not in str(result["observed"])
    context, _ = recovery_context(question, result["retrieval_queries"], [])
    sources = list(map(Source.model_validate, result["evidence"].values()))
    recovered = recovered_findings(context, sources, set(result["evidence"]), set())
    text = render_local_findings(recovered)
    assert "75 units" in text and not recovered.sufficient
    if stage == "graph":
        assert "90 units" in text
    if stage in {"synthesis", "review"}:
        assert "225 [1]" in recovered_arithmetic(result["calculations"], sources)
        assert recovered_arithmetic(result["calculations"], []) == ""


def test_context_and_temporal_boundaries():
    history = [{"type": "recent question", "text": "How much freight can one trip carry for 50 dollars?"},
               {"type": "earlier research topic", "text": "Sensitive prior topic"}]
    context, linked = recovery_context("What about freight instead?", [], history)
    assert linked and "carry" in context and "50" not in context and "Sensitive" not in context
    assert recovery_context("Who approves promotions?", [], history) == ("Who approves promotions?", False)
    old = PolicyMetadata(valid_from=date(2023,1,1), valid_to=date(2025,1,1))
    assert not TemporalScope(None, "current", today=date(2026,1,1)).allows_recovery(old)
    assert TemporalScope(date(2024,1,1), "dated").allows_recovery(old)
    assert not TemporalScope(date(2025,1,1), "dated").allows_recovery(old)


async def test_single_tool_bundle_sends_reused_passage_once():
    from app.research.tools import SearchArguments

    item = chunk("Harbor Procedure requires Berth Form.")
    identity = item["source_id"]

    async def search(query, **kwargs):
        return [item]

    async def connected(entity: str, depth: int):
        return [{**item, "relationships": [{"path_steps": ["link"], "path_sources": [identity]}]}]

    tools = [StructuredTool.from_function(coroutine=search, name="hybrid_search", description="find",
                                          args_schema=SearchArguments),
             StructuredTool.from_function(coroutine=connected, name="graph_search", description="links")]
    packets = []

    class Client(Script):
        async def ainvoke(self, messages):
            packets.append(messages[-1].content)
            return await super().ainvoke(messages)

    settings = SimpleNamespace(research_timeout=30, research_token_budget=100000, research_tool_calls=9,
                               research_search_attempts=6, research_context_chars=8500, research_provider_calls=7)
    result = await run_research("Which form?", Client(("hybrid_search", {"query": "harbor"}), None),
                                tools, AsyncMock(), settings)
    assert packets[-1].count(item["text"]) == 1
    assert "path_steps" in packets[-1]
    assert result["evidence"][identity]["relationships"]
    assert "harbor" in result["retrieval_queries"]


def test_weak_graph_neighbors_do_not_hide_an_independent_requirement():
    items = list(map(Source.model_validate, [
        chunk("Emergency freight capacity depends on vehicle size and driver license."),
        chunk("The depot manager signs the manifest."),
        chunk("Emergency childcare is available."),
    ]))
    recovered = recovered_findings("Emergency freight capacity vehicle size driver license\ndepot manager",
                                   items, {str(x.source_id) for x in items}, set())
    assert recovered.sources == items[:2]


@pytest.mark.parametrize("alternative", ["graph_search", "hybrid_search", None])
async def test_duplicate_passages_leave_other_strategies_and_arithmetic_available(monkeypatch, alternative):
    first = chunk("Capacity is 75 units.")
    second = chunk("Dispatch approval is required.")
    attempts = []

    async def search(query: str, limit: int = 5):
        attempts.append((query, limit))
        return [first if query == "capacity" else second]

    async def graph(entity: str):
        return [second]

    monkeypatch.setattr("app.research.tools.scoped_documents", AsyncMock(return_value={}))
    tools = [StructuredTool.from_function(coroutine=f, name=name, description="retrieve")
             for f, name in ((search, "hybrid_search"), (graph, "graph_search"))]
    tools.append(next(t for t in build_tools(None, None, None, None, []) if t.name == "calculator"))
    steps = [("hybrid_search", {"query": "capacity", "limit": n}) for n in (1, 2, 3)]
    if alternative:
        steps.append(("hybrid_search", {"query": "capacity", "limit": 4}))
        steps.append((alternative, {"entity" if alternative == "graph_search" else "query": "dispatch"}))
    steps.append(("calculator", {"operation": "multiply",
                  "left": {"origin": "source", "value": 75, "reference": first["source_id"]},
                  "right": {"origin": "user", "value": 3, "reference": "3 trips"}}))
    settings = SimpleNamespace(research_timeout=30, research_token_budget=100000, research_tool_calls=9,
                               research_search_attempts=4 if alternative else 3, research_context_chars=8500,
                               research_provider_calls=10)
    result = await run_research("Capacity for 3 trips and approval?", Script(*steps, None),
                                tools, AsyncMock(), settings)
    assert result["status"] == "rate_limited"
    assert [n for q, n in attempts if q == "capacity"] == [1, 2, 3]
    assert set(result["evidence"]) == {first["source_id"]} | ({second["source_id"]} if alternative else set())
    assert float(result["calculations"]["calculation-1"]["result"]) == 225


async def test_duplicate_objectives_do_not_skip_later_batch_work_or_erase_paths():
    from app.research.tools import SearchArguments

    first, last = chunk("First finding"), chunk("Independent finding")
    calls = []

    async def search(query, **kwargs):
        calls.append(query)
        return [last if query == "authority" else first]

    async def connected(entity: str):
        paths = [{"path_steps": [entity, str(i)], "path_sources": [first["source_id"]]} for i in range(4)]
        return [{**first, "relationships": paths}]

    tools = [StructuredTool.from_function(coroutine=search, name="hybrid_search", description="find",
                                          args_schema=SearchArguments),
             StructuredTool.from_function(coroutine=connected, name="graph_search", description="links")]
    settings = SimpleNamespace(research_timeout=30, research_token_budget=100000, research_tool_calls=9,
                               research_search_attempts=7, research_context_chars=8500, research_provider_calls=7)
    plan = {"query": "scope", "objectives": ["limits", "exceptions", "authority"]}
    model = Script(("hybrid_search", plan), ("graph_search", {"entity": "A"}),
                   ("graph_search", {"entity": "B"}), None)
    result = await run_research("Check all requirements", model, tools, AsyncMock(), settings)
    assert calls == ["scope", *plan["objectives"]]
    assert last["source_id"] in result["evidence"]
    assert {tuple(r["path_steps"]) for r in result["evidence"][first["source_id"]]["relationships"]} == {
        (entity, str(i)) for entity in ("A", "B") for i in range(4)
    }
