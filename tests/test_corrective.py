"""Independent scenarios for agent plan expansion and calculator provenance."""
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage
from langchain_core.tools import StructuredTool

from app.research.graph import Answer, Claim, calculation_sources, operand_error, run_research
from app.research.tools import SearchArguments, build_tools


def operand(value, origin, reference):
    return {"value": str(value), "origin": origin, "reference": reference}


@pytest.mark.parametrize("value,ref,valid", [
    (4, "four crates", True), (4, "4", False), (4, "14", False), (14, "14 kg", True),
    (4, "four hundred", False),
])
def test_quantity_provenance(value, ref, valid):
    result = operand_error(operand(value, "user", ref), {}, {}, "Ship 14 kg", ["Send four crates"])
    assert (result is None) == valid


def test_inputs_cannot_be_fabricated():
    assert operand_error(operand(5, "constant", "cartons"), {}, {}, "", [])
    assert operand_error(operand(4, "user", "four crates"), {}, {}, "Ship instead", [])
    assert operand_error(operand(42, "calculation", "calculation-1"), {},
                         {"calculation-1": {"result": "24"}}, "", [])
    assert operand_error(operand(42, "source", "x"), {"x": {"text": "24 C"}}, {}, "", [])


@pytest.mark.parametrize("covered", [True, False])
async def test_batch_corrective_search_scenario_and_verified_arithmetic(monkeypatch, covered):
    tariff, officer, prior = map(str, (uuid4(), uuid4(), uuid4()))
    monkeypatch.setattr("app.research.tools.scoped_documents", AsyncMock(return_value={}))
    calls = []

    async def search(query, **kwargs):
        calls.append(query)
        if query == "weight limit":
            return [{"source_id": tariff, "text": "Maximum payload 60 kg.", "document_name": "packing.txt"}]
        return [{"source_id": officer, "text": "The dispatcher signs.", "document_name": "dispatch.txt"}]

    tools = [StructuredTool.from_function(coroutine=search, name="hybrid_search",
                                          description="Search", args_schema=SearchArguments),
             next(t for t in build_tools(uuid4(), uuid4(), None, None, []) if t.name == "calculator")]

    question = "Change the payload to 14 kg per crate."
    history = [{"type": "recent question", "text": "Send four crates of 12 kg. What remains and who signs?"}]
    refresh = AsyncMock(return_value=[{"source_id": prior, "text": "Do not stack.", "document_name": "care.txt"}])
    plan = {"query": "weight limit", "objectives": ["signatory"], "continuation": question}
    steps = [
        [("hybrid_search", plan)],
        [("calculator", {"operation": "multiply", "left": operand(4, "user", "four crates"),
                         "right": operand(14, "user", "14 kg")}),
         ("calculator", {"operation": "subtract", "left": operand(60, "source", tariff),
                         "right": operand(56, "calculation", "calculation-1")})],
    ]
    answer = Answer(claims=[
        Claim(kind="calculation", text="4 kg remaining.", calculation_ids=["calculation-2"]),
        Claim(kind="document", text="The dispatcher signs.", source_ids=[officer]),
        Claim(kind="inference", text="Unverified total 984 kg.", source_ids=[tariff]),
    ])

    class Model:
        def bind_tools(self, bound):
            assert "objectives" in bound[0].args_schema.model_fields
            return self

        async def ainvoke(self, messages):
            if steps:
                return AIMessage(content="", tool_calls=[
                    {"name": name, "args": args, "id": str(uuid4())} for name, args in steps.pop(0)
                ])
            return AIMessage(content=answer.model_dump_json())

    class Reviewer:
        async def ainvoke(self, messages):
            packet = json.loads(messages[-1].content)
            assert len(packet["answer"]["claims"]) == 2
            assert packet["objectives"] == calls
            assert packet["scenario_context"] == [history[0]["text"]]
            return AIMessage(content=json.dumps(dict(supported_claims=[0, 1], supported_limitations=[],
                answer_covers_objectives=True, objective_claims=[[0], [1] if covered else []])))

    settings = SimpleNamespace(research_token_budget=100000, research_provider_calls=7, research_tool_calls=10,
                               research_search_attempts=7, research_context_chars=8500, research_timeout=30)
    result = await run_research(question, Model(), tools, AsyncMock(), settings,
                                history=history, refresh_citations=refresh, final_model=Reviewer())
    assert calls == ["weight limit", "signatory"]
    refresh.assert_awaited_once()
    assert prior in result["evidence"]
    assert result["calculations"]["calculation-2"]["result"] == "4"
    assert list(calculation_sources(["calculation-2"], result["calculations"])) == [tariff]
    assert result["answer"].claims == answer.claims[:2]
    assert result["status"] == "partial"  # Unsupported inference was removed.
    coverage = next(e for e in result["observed"]["events"] if e["label"] == "Objective coverage")
    assert coverage["status"] == ("complete" if covered else "partial")


def test_latest_explicit_edit_supersedes_an_older_amount():
    prior = ["Send four crates of 12 kg.", "Change it to 14 kg."]
    assert operand_error(operand(12, "user", "12 kg"), {}, {}, "Use six crates.", prior) == "superseded_input"
    assert not operand_error(operand(14, "user", "14 kg"), {}, {}, "Use six crates.", prior)
    assert operand_error(operand(4, "user", "four crates"), {}, {}, "Use six crates.", prior)


async def test_changed_workload_two_competing_capacity_specs(monkeypatch):
    """A different edit and independent conditional branches, with no previous results."""
    a, b = str(uuid4()), str(uuid4())
    monkeypatch.setattr("app.research.tools.scoped_documents", AsyncMock(return_value={}))
    async def search(query, **kwargs):
        return [{"source_id": sid, "text": f"Daily quota is {cap} units.", "document_name": name}
                for sid, cap, name in ((a, 130, "operations.txt"), (b, 160, "schedule.txt"))]

    tools = [StructuredTool.from_function(coroutine=search, name="hybrid_search",
                                          description="Search", args_schema=SearchArguments),
             next(t for t in build_tools(uuid4(), uuid4(), None, None, []) if t.name == "calculator")]
    question = "Change that to five days."
    history = [{"type": "recent question", "text": "Assume 135 units daily over four days."}]
    steps = [
        [("hybrid_search", {"query": "daily quota", "continuation": question})],
        [("calculator", {"operation": "min", "left": operand(135, "user", "135 units"),
                         "right": operand(cap, "source", sid)}) for sid, cap in ((a, 130), (b, 160))],
        [("calculator", {"operation": "multiply", "left": operand(5, "user", "five days"),
                         "right": operand(cap, "calculation", f"calculation-{i}")})
         for i, cap in enumerate([130, 135], 1)],
    ]

    class Client:
        def bind_tools(self, bound):
            return self

        async def ainvoke(self, messages):
            if not steps:
                return AIMessage(content=Answer().model_dump_json())
            return AIMessage(content="", tool_calls=[
                {"name": name, "args": args, "id": str(uuid4())} for name, args in steps.pop(0)
            ])

    settings = SimpleNamespace(research_token_budget=100000, research_provider_calls=7, research_tool_calls=10,
                               research_search_attempts=7, research_context_chars=8500, research_timeout=30)
    result = await run_research(question, Client(), tools, AsyncMock(), settings,
                                history=history, refresh_citations=AsyncMock(return_value=[]))
    records = result["calculations"]
    assert [r["result"] for r in records.values()] == ["130", "135", "650", "675"]
    assert list(calculation_sources(["calculation-3"], records)) == [a]
    assert list(calculation_sources(["calculation-4"], records)) == [b]
