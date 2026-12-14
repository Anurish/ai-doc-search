"""Disposable real-service contracts for tool serialization and LangGraph dispatch."""
import json
import os
import time
from datetime import date
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import httpx
import pytest
from langchain_core.messages import AIMessage, ToolMessage
from sqlalchemy import select

from app.api.routes.retrieval import Scope, scoped_documents
from app.core import database
from app.core.config import get_settings
from app.document_policy import extract_policy_metadata
from app.models.documents import Document
from app.models.identity import User
from app.research.graph import run_research
from app.research.tools import build_tools, invoke_tool


def test_explicit_validity_declarations():
    header = "Version: 9\nValid from: 2020-01-01\n"
    assert extract_policy_metadata(header + "Validity is open-ended.").open_ended
    for suffix in ["", "Validity is not open-ended.", "Validity is open-ended.\nValid to: ambiguous"]:
        assert not extract_policy_metadata(header + suffix).open_ended


class Script:
    def __init__(self, *steps):
        self.steps = iter(steps)
        self.results = []

    def bind_tools(self, tools):
        return self

    async def ainvoke(self, messages):
        if isinstance(messages[-1], ToolMessage):
            self.results.append(json.loads(messages[-1].content))
        step = next(self.steps, None)
        if step is None:
            return AIMessage(content='{"claims":[],"limitations":[]}')
        name, args = step
        return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": str(uuid4())}])


async def test_repeat_failure_never_reexecutes_or_synthesizes():
    tools = build_tools(uuid4(), uuid4(), object(), object(), [])
    call = ("get_document_versions", {"document_family_id": "bad"})
    model = Script(call, call, call)
    result = await run_research("Which regulation?", model, tools, AsyncMock(), get_settings())
    assert result["provider_calls"] == 2 and result["status"] == "no_evidence"
    assert result["answer"] is None
    events = [x for x in result["observed"]["events"] if x["label"] == call[0]]
    assert [(x["status"], x["detail"]) for x in events] == [
        ("error", "invalid_argument"), ("skipped", "repeat_failure"),
    ]


async def test_real_tool_registry(monkeypatch):
    base = os.getenv("DOCUMIND_TEST_API")
    if not base:
        pytest.skip("Requires a disposable stack")
    settings = get_settings()
    monkeypatch.setattr(settings, "research_graph_inference_enabled", True)
    async with httpx.AsyncClient(base_url=base, timeout=30) as client:
        async def post(path, **kwargs):
            return (await client.post(path, **kwargs)).raise_for_status().json()

        credentials = {"email": f"tools-{uuid4()}@example.com", "password": uuid4().hex}
        await post("/auth/register", json={**credentials, "display_name": "Tools"})
        client.headers["Authorization"] = "Bearer " + (await post("/auth/login", json=credentials))["access_token"]
        org = UUID((await post("/organizations", json={"name":"Field", "slug": f"field-{uuid4()}"}))["id"])
        root = f"/organizations/{org}/workspaces"
        ws = UUID((await post(root, json={"name": "Rules", "slug": "rules"}))["id"])
        path = f"{root}/{ws}/documents"
        sentence = "Skyline Permit Procedure requires Entry Request Form."
        ids = []
        for name, statement in [("one.txt", sentence), ("two.txt", "Entry Request Form depends on Gate Review Role.")]:
            data = "Version: 2.5\nValid from: 2025-01-01\nValidity is open-ended.\n" + statement
            ids.append(UUID((await post(path, files={"file":(name,data.encode())}))["id"]))
        deadline = time.monotonic() + 90
        while not all(d["status"] == "completed" for d in (await client.get(path)).raise_for_status().json()):
            assert time.monotonic() < deadline
            import asyncio
            await asyncio.sleep(.3)

    await database.init_database()
    try:
        async with database.session_factory() as session:
            doc = await session.get(Document, ids[0])
            user = await session.get(User, doc.uploader_id)
            scope = Scope(document_ids=ids)

            async def authorize():
                return await scoped_documents(scope, org, ws, user, session)

            day = date(2026, 2, 3)
            tools = build_tools(org, ws, user, session, ids, effective_on=day, allow_inference=True)
            registry = {tool.name:tool for tool in tools}
            query = {"query":"Skyline Permit", "document_id":str(ids[0])}
            first = await invoke_tool(registry["hybrid_search"], query)
            source = first[0]["source_id"]
            assert first[0]["document_id"] == str(ids[0]) and first[0]["policy_metadata"]["open_ended"]
            entity = {"entity":"procedure: Skyline Permit", "as_of":day.isoformat()}
            operand = {"value":"2", "origin":"user", "reference":"2"}
            calls = {
                "hybrid_search": query, "semantic_search": query, "keyword_search": query,
                "temporal_search": dict(query, as_of=day.isoformat()),
                "list_documents": {}, "get_document_versions": {"document_id":str(ids[0])},
                "read_document_section": {"source_id":source},
                "graph_search": dict(entity, depth=2), "get_entity_relationships": entity,
                "get_related_documents": dict(entity, depth=2),
                "calculator": {"operation":"add", "left":operand,"right":operand},
                "propose_inferred_relationship": {"source_id":source, "left":"procedure: Skyline Permit",
                    "right":"form: Entry Request", "kind":"REQUIRES", "excerpt":sentence},
            }
            assert set(calls) == set(registry)
            for name, args in calls.items():
                tool = registry[name]
                tool.args_schema.model_validate(args)
                value = await invoke_tool(tool, args)
                assert value and "error" not in value, (name, value)
                json.dumps(value, allow_nan=False)
                if name in ("get_related_documents", "graph_search"):
                    assert len({item["document_id"] for item in value}) == 2
                if name == "get_document_versions":
                    assert len(value["versions"]) == 1 and value["versions"][0]["effective"]
                steps = [(name, args)]
                if name in ("read_document_section", "propose_inferred_relationship"):
                    steps.insert(0, ("hybrid_search", query))
                model = Script(*steps)
                result = await run_research("Add 2 and 2. Which permits?", model, tools, authorize,
                                            settings, effective_on=day)
                event, = [e for e in result["observed"]["events"] if e["label"] == name]
                assert event["status"] == "executed", (name, event)
                assert model.results[-1] and "error" not in model.results[-1]
                print(name, "direct + graph", event["retrieved"], event["discovered"])
            assert len((await invoke_tool(registry["get_document_versions"], {}))["versions"]) == 2
            assert "error" in await invoke_tool(registry["get_document_versions"], {"document_id": str(uuid4())})
            assert "error" in await invoke_tool(registry["graph_search"], dict(entity, as_of="2020-01-01"))
            assert "error" in await invoke_tool(registry["temporal_search"], dict(query, as_of="2020-01-01"))
            model = Script(("get_document_versions", {"unexpected": "omit"}), ("temporal_search", calls["temporal_search"]))
            result = await run_research("Permit?", model, tools, authorize, settings, effective_on=day)
            assert source in result["evidence"] and model.results[0]["code"] == "unexpected_field"
            # Simulate a pre-fix auto-extracted row without persisting the change.
            from app.models.documents import ProcessingJob
            job = await session.scalar(select(ProcessingJob).where(ProcessingJob.document_id == doc.id))
            doc.policy_metadata = {**doc.policy_metadata, "open_ended": False}
            doc.updated_at = job.updated_at
            await session.flush()
            assert (await authorize())[ids[0]].policy_metadata["open_ended"]
            assert not doc.policy_metadata["open_ended"]
            await session.rollback()
    finally:
        await database.close_database()
