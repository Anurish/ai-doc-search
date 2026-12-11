from decimal import Decimal
from datetime import date
from types import SimpleNamespace
from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage
from langchain_core.tools import StructuredTool
from pydantic import ValidationError

from app.research.graph import Answer, Claim, Condition, grounded_claims, run_research
from app.research.tools import Operand, SearchArguments, calculate


def test_calculator_and_blank_search():
    one = Operand(value="1.55", origin="user", reference="First input")
    two = Operand(value="0.25", origin="user", reference="Second input")
    assert calculate("subtract", one, two) == str(Decimal("1.30"))
    with pytest.raises(ValidationError):
        SearchArguments(query="  ")


def test_grounding_preserves_supported_claims():
    valid = uuid4()
    supported = Claim(kind="document", text="Training requires approval.", source_ids=[valid])
    invalid = Claim(kind="document", text="Enrollment is automatic.", source_ids=[uuid4()])
    assert grounded_claims(Answer(claims=[supported, invalid]), {str(valid): {}}, {}) == [supported]


@pytest.mark.asyncio
async def test_model_selected_tools_and_scope_revalidation():
    identity = str(uuid4())
    calls = []
    approvals = []
    events = []

    async def find(query: str):
        calls.append(query)
        return [{"source_id": identity, "text": "Bring a badge."}]

    async def authorize():
        approvals.append(True)

    class Model:
        def bind_tools(self, tools):
            return self

        async def ainvoke(self, messages):
            if not calls:
                return AIMessage(content="", tool_calls=[{
                    "name": "hybrid_search", "args": {"query": "badge"}, "id": "1",
                }], usage_metadata={"input_tokens": 10, "output_tokens": 5, "total_tokens": 15})
            return AIMessage(content=Answer(claims=[
                Claim(kind="document", text="Bring a badge.", source_ids=[identity]),
            ]).model_dump_json())

    tools = [StructuredTool.from_function(
        coroutine=find, name="hybrid_search", description="Find evidence",
    )]
    settings = SimpleNamespace(
        research_token_budget=44000, research_provider_calls=4, research_tool_calls=4,
        research_search_attempts=4, research_context_chars=8500, research_timeout=15,
    )
    result = await run_research(
        "What should I bring?", Model(), tools, authorize, settings, trace_event=events.append,
    )
    assert result["observed"]["events"] == events
    assert result["observed"]["reported_tokens"] == 15
    assert result["observed"]["usage_reports"] == 1
    assert result["observed"]["corrective_attempts"] == 0
    assert [(event["label"], event["status"]) for event in events] == [
        ("Research provider", "received"), ("hybrid_search", "executed"),
        ("Research provider", "received"),
    ]
    assert events[1]["retrieved"] == events[1]["discovered"] == 1
    assert identity not in str(events)
    assert "badge" not in str(events)
    assert result["status"] == "complete"
    assert result["provider_calls"] == 2
    assert len(approvals) == 2
    assert calls == ["badge"]
    assert [claim.text for claim in grounded_claims(result["answer"], result["evidence"], {})] == [
        "Bring a badge.",
    ]


@pytest.mark.asyncio
async def test_graph_paths_remain_visible_after_hybrid_findings_without_exporting_details():
    identity = str(uuid4())
    excerpt = "Pier Procedure requires Access Form."
    labels = ["Pier Procedure · REQUIRES · Access Form"]
    chunk = {"source_id": identity, "text": excerpt, "policy_metadata": {"version": "12"}}
    event_log = []

    async def hybrid(query: str):
        return [chunk]

    async def graph(entity: str):
        return [{**chunk, "relationships": [{"path_sources": [identity], "path_steps": labels}]}]

    responses = iter([
        AIMessage(content="", tool_calls=[{"name": "hybrid_search", "args": {"query": "pier"}, "id": "1"}]),
        AIMessage(content="", tool_calls=[{"name": "graph_search", "args": {"entity": "Pier Procedure"}, "id": "2"}]),
        AIMessage(content=Answer(claims=[Claim(kind="document", text=excerpt, source_ids=[identity])]).model_dump_json()),
    ])

    class Model:
        def bind_tools(self, tools):
            return self

        async def ainvoke(self, messages):
            return next(responses)

    async def authorize():
        return None

    tools = [StructuredTool.from_function(coroutine=tool, name=name, description="Test evidence")
             for name, tool in [("hybrid_search", hybrid), ("graph_search", graph)]]
    settings = SimpleNamespace(research_token_budget=44000, research_provider_calls=4, research_tool_calls=4,
                               research_search_attempts=4, research_context_chars=8500, research_timeout=15)
    result = await run_research("What does the pier need?", Model(), tools, authorize, settings,
                                trace_event=event_log.append, effective_on=date(2030, 2, 3))
    event = next(item for item in result["observed"]["events"] if item["label"] == "graph_search")
    assert event["discovered"] == 0 and event["graph_paths"] == [labels]
    assert event["effective_on"] == "2030-02-03" and event["policy_versions"] == ["12"]
    assert all("graph_paths" not in item and "effective_on" not in item for item in event_log)



def test_unstated_assumption_is_rejected():
    premise = Claim(kind="assumption", text="Assume a rated capacity of 180 Wh.", user_quote="180 Wh")
    invented = Claim(kind="assumption", text="Assume a 200 Wh battery.", user_quote="200 Wh")
    answer = Answer(claims=[premise, invented])
    assert grounded_claims(answer, {}, {}, "The capacity is 180 Wh.") == [premise]


def test_condition_quotes_must_match_authorized_evidence():
    source_id = uuid4()
    evidence = {str(source_id): {"text": "Pressure must stay below 80 kPa."}}
    conditions = [
        Condition(source_id=source_id, quote="below 80 kPa", applicability="applies"),
        Condition(source_id=source_id, quote="up to 80 kPa", applicability="applies"),
    ]
    claims = [Claim(kind="recommendation", text="Follow the limit.", conditions=[item])
              for item in conditions]
    assert grounded_claims(Answer(claims=claims), evidence, {}) == claims[:1]


def test_cited_source_limit_owns_its_numeric_recommendation():
    source_id = uuid4()
    evidence = {str(source_id): {"text": "Pressure must stay below 80 kPa."}}
    limit = Claim(kind="limit", text="Use the specified limit.", conditions=[
        Condition(source_id=source_id, quote="below 80 kPa", applicability="applies"),
    ])
    duplicate = Claim(kind="recommendation", text="Use 80 kPa.", source_ids=[source_id])
    other = Claim(kind="recommendation", text="Inspect the seal.", source_ids=[source_id])
    assert grounded_claims(Answer(claims=[limit, duplicate, other]), evidence, {}) == [limit, other]
