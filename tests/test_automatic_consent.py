import json
import os
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import httpx
import pytest

from app.core.database import close_database
from app.ingestion.service import process_document
from app.main import app


@pytest.mark.parametrize(("provider", "reject"), [("gemini", False), ("gemini", True), ("groq", False)])
async def test_automatic_consent_is_persisted_and_only_approval_calls_provider(monkeypatch, provider, reject):
    genai = pytest.importorskip("google.genai")
    calls = []
    live = os.environ.get("DOCUMIND_TEST_LIVE_GEMINI") == "1"
    if live and (reject or provider != "gemini"):
        pytest.skip("This live run uses only the configured Gemini provider")

    async def generate(**kwargs):
        payload = json.loads(kwargs["contents"])
        calls.append(payload)
        if reject:
            raise genai.errors.ClientError(400, {
                "error": {"code": 400, "message": "Synthetic invalid argument", "status": "INVALID_ARGUMENT"},
            }, httpx.Response(400))
        if len(calls) == 1:
            return SimpleNamespace(
                text=json.dumps({"action": "search_document", "document": "D999",
                                 "objectives": ["Find the stated reason for choosing SQLite"]}),
                usage_metadata=None,
            )
        if "review_task" in payload:
            return SimpleNamespace(
                text=json.dumps({"action": "review", "reviewed_claims": [1], "covered_objectives": [1]}),
                usage_metadata=SimpleNamespace(total_token_count=12),
            )
        source = next(row for row in payload["evidence"] if "SQLite" in row["excerpt"])
        return SimpleNamespace(
            text=json.dumps({"action": "answer", "claims": [
                {"source": source["source"], "quote": source["excerpt"], "text": source["excerpt"]},
            ]}),
            usage_metadata=SimpleNamespace(total_token_count=12),
        )

    class Client:
        def __init__(self, **kwargs):
            assert kwargs["http_options"].timeout == 10_000
            self.aio = self
            self.models = SimpleNamespace(generate_content=AsyncMock(side_effect=generate))

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

    class GroqClient:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, url, *, headers, json):
            assert json["model"] == "openai/gpt-oss-120b"
            reply = await generate(contents=json["messages"][-1]["content"])
            return httpx.Response(200, json={"choices": [{"message": {"content": reply.text}}]})

    if not live:
        from app.api.routes import conversations, workflows
        from app.rag import gateway as gateway_module

        settings = conversations.get_settings().model_copy(update={
            "embedding_model": "synthetic-test",
            "llm_provider": provider,
            "groq_api_key": "synthetic-groq-key",
            "gemini_api_key": "synthetic-test-key",
            "request_timeout": 8,
            "cloud_blocked_workspaces": "",
        })
        monkeypatch.setattr(conversations, "get_settings", lambda: settings)
        monkeypatch.setattr(workflows, "get_settings", lambda: settings)
        monkeypatch.setattr(genai, "Client", Client)
        monkeypatch.setattr(gateway_module, "AsyncClient", GroqClient)
    question = "Why did Cedar choose SQLite?"
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test",
        ) as client:
            async def post(path, **kwargs):
                result = await client.post(path, **kwargs)
                result.raise_for_status()
                return result.json()

            creds = {"email": f"consent-{uuid4().hex}@example.com", "password": "synthetic-test-password"}
            await post("/auth/register", json={**creds, "display_name": "Synthetic"})
            token = await post("/auth/login", json=creds)
            client.headers["Authorization"] = f"Bearer {token['access_token']}"
            org = await post("/organizations", json={"name": "Consent", "slug": uuid4().hex})
            workspaces = f"/organizations/{org['id']}/workspaces"
            workspace = await post(workspaces, json={"name": "Fixtures", "slug": "fixtures"})
            base = f"{workspaces}/{workspace['id']}"
            doc = await post(f"{base}/documents", files={
                "file": ("Cedar-Notes.csv", b"details\nThe Cedar team chose SQLite to simplify offline setup.\n", "text/csv"),
            })
            await process_document(UUID(doc["id"]))
            workflow_path = f"{base}/workflows"

            for allow_cloud in (False, True):
                conversation = await post(f"{base}/conversations", json={"title": "Synthetic"})
                route = f"{base}/conversations/{conversation['id']}"
                paused = await post(route + "/chat", json={
                    "question": question, "mode": "auto", "offer_cloud_consent": True,
                    "allow_cloud": True, "document_ids": [doc["id"]],
                })
                run = paused["workflow"]
                assert run["status"] == "awaiting_cloud_consent"
                assert run["state"]["offered_providers"] == [provider]
                assert run["state"]["history"][0]["cloud_requests"] == 0
                assert not calls
                assert (await client.get(route + "/messages")).json() == []
                resume = f"{workflow_path}/{run['id']}/resume"
                saved = (await client.get(f"{workflow_path}/{run['id']}")).json()
                assert saved["state"]["input"]["question"] == question
                forbidden_edit = await client.post(resume, json={
                    "approved": True, "allow_cloud": True, "question": "Another question",
                })
                assert forbidden_edit.status_code == 422
                assert not calls
                finished = await post(resume, json={
                    "approved": True, "allow_cloud": allow_cloud,
                    "cloud_providers": [provider] if allow_cloud else [],
                })
                assert finished["status"] == "completed"
                history = (await client.get(route + "/messages")).json()
                assert len(history) == 2 and history[0]["content"] == question
                answer = history[1]
                if live and allow_cloud:
                    assert answer["cloud_requests"] >= 1
                    assert answer["research_mode"] == "agent", answer["research_notice"]
                    assert any(step.startswith("Verified citations") for step in answer["research_steps"])
                    print("Live Automatic trace:", answer["execution_details"], answer["research_steps"])
                else:
                    expected_calls = (1 if reject else 3) if allow_cloud else 0
                    assert answer["cloud_requests"] == expected_calls
                    assert answer["research_mode"] == ("agent" if allow_cloud and not reject else "semantic")
                    if reject and allow_cloud:
                        assert len(calls) == 1
                        assert "HTTP 400" in answer["research_notice"]
                        assert "couldn't verify the full analysis" in answer["content"]
                        assert any(row["label"] == "Local fallback" for row in answer["execution_details"])
                assert answer["citations"][0]["document_id"] == doc["id"]
                if allow_cloud and not reject:
                    assert answer["cloud_provider"] == provider
                assert (await client.post(resume, json={"approved": True, "allow_cloud": True})).status_code == 409
                if allow_cloud and not live and not reject:
                    assert len(calls) == 3
                    assert calls[0]["question"] == question
                    assert calls[1]["last_tool"]["status"] == "no authorized documents match"
                    assert calls[2]["claims"][0]["premises"]
                    assert any(step.startswith("Verified citations") for step in answer["research_steps"])
                    assert any(step.startswith("Blocked a search tool") for step in answer["research_steps"])
                elif not allow_cloud:
                    assert not calls
                    assert "couldn't verify the full analysis" in answer["content"]
    finally:
        await close_database()
