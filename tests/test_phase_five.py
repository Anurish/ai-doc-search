import json
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import HTTPException
from langchain_core.messages import AIMessage
from langchain_core.tools import StructuredTool

from app.api.routes.retrieval import Source, validate_citation_sources
from app.research.graph import Answer, Claim, calculation_sources, run_research
from app.research.tools import build_tools


@pytest.mark.parametrize("change", [{}, {"page": 9}, {"section": "Other"}, {"text": "Changed"},
                                   {"document_id": uuid4()}, {"source_id": uuid4()}, {"document_name": "Other.pdf"}])
async def test_citation_matches_current_authorized_chunk(change):
    document_id, chunk_id = uuid4(), uuid4()
    original = dict(source_id=chunk_id, document_id=document_id, document_name="test.pdf",
                    page=2, section="Requirements", text="Both signatures are required.", position=0)
    row = SimpleNamespace(id=chunk_id, document_id=document_id, page_number=2,
                          section_name="Requirements", content=original["text"])
    session = SimpleNamespace(execute=AsyncMock(return_value=[row]))
    source = Source.model_validate(original | change)
    documents = {document_id: SimpleNamespace(original_filename=original["document_name"])}
    if change:
        with pytest.raises(HTTPException) as error:
            await validate_citation_sources(session, documents, [source])
        assert error.value.status_code == 409
    else:
        await validate_citation_sources(session, documents, [source])


def test_chained_calculations_cite_original_operands():
    document_operand = {"origin": "source", "reference": str(uuid4())}
    constant = {"origin": "constant", "reference": "dimensionless factor"}
    records = {
        "calculation-1": {"left": document_operand, "right": constant},
        "calculation-2": {
            "left": {"origin": "calculation", "reference": "calculation-1"}, "right": constant,
        },
    }
    assert list(calculation_sources(["calculation-2"], records)) == [document_operand["reference"]]


async def test_corrective_search_can_narrow_but_never_widen_selection(monkeypatch):
    first, second, forbidden = uuid4(), uuid4(), uuid4()
    retrieve = AsyncMock(return_value=[])
    monkeypatch.setattr("app.research.tools.search_documents", retrieve)
    search = build_tools(uuid4(), uuid4(), object(), object(), [first, second])[0]
    await search.ainvoke({"query": "archive rider"})
    await search.ainvoke({"query": "archive rider", "document_id": str(second)})
    result = await search.ainvoke({"query": "archive rider", "document_id": str(forbidden)})
    assert "error" in result
    assert [item.args[2].document_ids for item in retrieve.await_args_list] == [[first, second], [second]]


@pytest.mark.parametrize("verdict", [
    '{"supported_claims":[0],"supported_limitations":[0],"answer_covers_objectives":true}',
    '{"supported_claims":[99],"supported_limitations":[],"answer_covers_objectives":false}',
])
@pytest.mark.parametrize("budget", [6, 8])
async def test_corrective_retrieval_and_selective_review(verdict, budget):
    policy, archive = str(uuid4()), str(uuid4())
    searches = []

    async def find(query: str):
        searches.append(query)
        source = (archive, "ORCHID records stay in IV-17 for seven years.") if query == "ORCHID" else (
            policy, "Refer to ORCHID for release records.",
        )
        return [{"source_id": source[0], "text": source[1]}]

    def call(query, number):
        return AIMessage(content="", tool_calls=[{
            "name": "hybrid_search", "args": {"query": query}, "id": str(number),
        }])

    draft = Answer(claims=[
        Claim(kind="document", text="ORCHID records stay in IV-17 for seven years.",
              source_ids=[policy, archive]),
        Claim(kind="document", text="Only authorized managers may open IV-17.", source_ids=[archive]),
        Claim(kind="document", text="There are quarterly audits.", source_ids=[uuid4()]),
        Claim(kind="document", text="Fabricated marker [99].", source_ids=[archive]),
    ], limitations=["Access requirements remain unresolved."])
    # Reserve synthesis and review. With headroom the model can reformulate
    # after a rejected repeat and a duplicate passage, even with only one tool.
    extra = ["archive access", "custodian authority"] if budget == 8 else []
    responses = iter([call("release", 1), call("ORCHID", 2), call("Release", 3),
                      call("exception record", 4), *[call(q, i) for i, q in enumerate(extra, 5)]])

    class Model:
        def bind_tools(self, tools):
            return self

        async def ainvoke(self, messages):
            return next(responses)

    class FinalModel:
        async def ainvoke(self, messages):
            if "Review the candidate" in messages[0].content:
                candidate = json.loads(messages[-1].content)["answer"]
                assert len(candidate["claims"]) == 2
                return AIMessage(content=verdict)
            assert "Finish now" in messages[0].content
            return AIMessage(content=draft.model_dump_json())

    settings = SimpleNamespace(
        research_token_budget=100_000, research_provider_calls=budget, research_tool_calls=9,
        research_search_attempts=8, research_context_chars=8500, research_timeout=15,
    )
    tools = [StructuredTool.from_function(coroutine=find, name="hybrid_search", description="Search")]
    authorize = AsyncMock()
    result = await run_research("Where are the records and who may open them?", Model(), tools,
                                authorize, settings, final_model=FinalModel())
    assert searches == ["release", "ORCHID", "exception record", *extra]
    assert result["provider_calls"] == authorize.await_count == budget
    if "99" in verdict:
        assert result["status"] == "grounding_unavailable"
        assert result["answer"].claims == []
    else:
        assert result["status"] == "partial"
        assert result["answer"].claims == draft.claims[:1]
        assert result["answer"].limitations == draft.limitations
