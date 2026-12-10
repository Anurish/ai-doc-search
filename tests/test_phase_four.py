import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from time import monotonic, sleep
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, HumanMessage

from app.api.routes import conversations
from app.main import app
from app.research import memory
from app.research.memory import HISTORY_BUDGET, estimate_tokens, memory_namespace, select_history


def event(position, content, outcome="complete"):
    return SimpleNamespace(id=uuid4(), position=position, content=content, research_outcome=outcome)


def test_recent_and_relevant_history_exclude_unrelated_older_topics():
    rows = [
        event(5, "What is the new freight total?"),
        event(4, "Use 68 GB for this example"),
        event(3, "What is the night ramp policy?"),
        event(2, "Explain freight controller authorization.", "timeout"),
        event(1, "Tell me about reimbursement."),
    ]
    notes = select_history(rows, "Compare freight and storage")
    assert [note["text"] for note in notes] == [row.content for row in [rows[3], rows[2], rows[1], rows[0]]]
    assert notes[0]["type"] == "earlier research topic"
    assert notes[0]["outcome"] == "timeout"


def test_history_is_bounded_and_keeps_latest_context():
    rows = [event(position, "freight " + chr(0x1F69A) * 900) for position in range(5, -1, -1)]
    notes = select_history(rows, "freight")
    assert notes
    assert all(len(note["text"]) <= 320 for note in notes)
    assert estimate_tokens([HumanMessage(content=note["text"]) for note in notes]) <= HISTORY_BUDGET


def test_semantic_namespaces_isolate_owner_workspace_and_conversation():
    values = {name: uuid4() for name in ("organization_id", "workspace_id", "owner_id", "id")}
    baseline = memory_namespace(SimpleNamespace(**values))
    for name in values:
        assert memory_namespace(SimpleNamespace(**{**values, name: uuid4()})) != baseline


async def test_semantic_memory_requires_the_turn_preference(monkeypatch):
    conversation = SimpleNamespace(memory_after=None, **{
        name: uuid4() for name in ("id", "organization_id", "workspace_id", "owner_id")
    })
    rows = [event(i, f"Freight rule {i}") for i in range(4, 0, -1)]
    session = SimpleNamespace(scalars=AsyncMock(return_value=rows))
    search = AsyncMock(return_value=[])
    store = SimpleNamespace(aget=AsyncMock(return_value=True), asearch=search)

    @asynccontextmanager
    async def open_store(_settings):
        yield store

    monkeypatch.setattr(memory, "semantic_store", open_store)
    settings = SimpleNamespace(research_semantic_memory_enabled=True)
    selected = [uuid4()]
    lookups = []
    disabled = await memory.conversation_context(
        session, conversation, selected, "freight", settings,
        use_semantic=False, on_semantic_lookup=lambda: lookups.append(True),
    )
    assert disabled
    search.assert_not_awaited()
    assert lookups == []
    await memory.conversation_context(
        session, conversation, selected, "freight", settings,
        use_semantic=True, on_semantic_lookup=lambda: lookups.append(True),
    )
    search.assert_awaited_once_with(
        memory_namespace(conversation), query="freight", filter={"scope": [str(selected[0])]}, limit=6,
    )
    assert lookups == [True]


def test_consent_recovery_history_and_isolation(monkeypatch):
    if not os.getenv("DOCUMIND_TEST_API"):
        pytest.skip("Requires isolated PostgreSQL and Redis")

    observed = []
    real_run = conversations.run_research

    class ReplayModel:
        def bind(self, **kwargs):
            return self

        def bind_tools(self, tools):
            return self

        async def ainvoke(self, messages):
            observed.append([message.content for message in messages])
            return AIMessage(content='{"claims":[],"limitations":["Synthetic replay"]}')

    monkeypatch.setattr(conversations, "configured_providers", lambda settings: ["gemini"])
    monkeypatch.setattr(conversations, "provider_model", lambda *_: ReplayModel())

    def register(client):
        credentials = {"email": f"memory-{uuid4()}@example.com", "password": uuid4().hex}
        client.post("/auth/register", json={
            **credentials, "display_name": "Synthetic memory",
        }).raise_for_status()
        return client.post("/auth/login", json=credentials).raise_for_status().json()["access_token"]

    with TestClient(app, raise_server_exceptions=False) as client:
        headers = {"Authorization": f"Bearer {register(client)}"}
        outsider = {"Authorization": f"Bearer {register(client)}"}
        org = client.post("/organizations", headers=headers, json={
            "name": "Memory", "slug": f"memory-{uuid4()}",
        }).raise_for_status().json()["id"]
        workspace = client.post(f"/organizations/{org}/workspaces", headers=headers, json={
            "name": "Test", "slug": "test",
        }).raise_for_status().json()["id"]
        workspace_path = f"/organizations/{org}/workspaces/{workspace}"
        base = workspace_path + "/conversations"

        def create():
            return base + "/" + client.post(base, headers=headers, json={
                "title": "Memory",
            }).raise_for_status().json()["id"]

        first, second = create(), create()
        submission = {
            "request_id": str(uuid4()), "mode": "agent", "allow_cloud": True,
            "cloud_providers": ["gemini"], "question": "Hypothetical case uses 68 GB",
        }
        original = client.post(first + "/chat", headers=headers, json=submission).raise_for_status().json()
        assert client.post(first + "/chat", headers=headers, json=submission).json()["id"] == original["id"]
        assert len(observed) == 1
        assert client.post(first + "/chat", headers=headers, json={
            **submission, "question": "Changed payload",
        }).status_code == 409
        assert client.post(first + "/chat", headers=outsider, json=submission).status_code in (403, 404)
        assert client.delete(first + "/memory", headers=outsider).status_code in (403, 404)

        async def interrupted(*args, **kwargs):
            raise RuntimeError("Synthetic interruption after durable approval")

        monkeypatch.setattr(conversations, "run_research", interrupted)
        followup = {**submission, "request_id": str(uuid4()),
                    "question": "Compare that example with an actual 72 GB workload"}
        assert client.post(first + "/chat", headers=headers, json=followup).status_code == 500

    monkeypatch.setattr(conversations, "run_research", real_run)
    with TestClient(app, raise_server_exceptions=False) as client:
        assert client.post(first + "/chat", headers=headers, json={
            **followup, "allow_cloud": False,
        }).status_code == 403
        with ThreadPoolExecutor(max_workers=2) as pool:
            same = pool.submit(client.post, first + "/chat", headers=headers, json=followup)
            other = pool.submit(client.post, second + "/chat", headers=headers, json=followup)
            assert same.result().status_code == other.result().status_code == 200
        with_history = [messages for messages in observed if len(messages) > 2]
        assert len(with_history) == 1
        assert "Hypothetical case uses 68 GB" in with_history[0][1]
        assert with_history[0][-1] == followup["question"]
        assert "Synthetic replay" not in with_history[0][1]
        assert client.delete(first + "/memory", headers=headers).status_code == 204
        assert len(client.get(first + "/messages", headers=headers).raise_for_status().json()) == 4
        client.post(first + "/chat", headers=headers, json={
            **followup, "request_id": str(uuid4()), "question": "What are the current options?",
        }).raise_for_status()
        assert len(observed[-1]) == 2

        # Two real, indexed documents owned by the same caller isolate history across selection changes.
        documents = [client.post(workspace_path + "/documents", headers=headers, files={
            "file": (name, f"Synthetic scope document {name}".encode()),
        }).raise_for_status().json()["id"] for name in ("alpha.txt", "beta.txt")]
        deadline = monotonic() + 60
        while True:
            listing = client.get(workspace_path + "/documents", headers=headers).raise_for_status().json()
            if all(row["status"] == "completed" for row in listing):
                break
            assert monotonic() < deadline, "Synthetic scope documents did not finish indexing"
            sleep(0.5)
        for index, doc in enumerate([*documents, documents[0]]):
            client.post(first + "/chat", headers=headers, json={
                **submission, "request_id": str(uuid4()), "document_ids": [doc],
                "question": f"Shipment scope question {index}",
            }).raise_for_status()
        assert len(observed[-2]) == 2
        assert "Shipment scope question 0" in observed[-1][1]
        assert "Shipment scope question 1" not in observed[-1][1]
