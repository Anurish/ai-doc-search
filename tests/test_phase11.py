from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import select

from app.core.database import close_database, init_database
from app.main import app
from app.models.workflows import WorkflowCheckpoint
from app.workflows.graphs import build_workflow_graph
from app.workflows.graphs import build_chat_routing_graph


def test_chat_routing_graph_routes_greeting_metadata_and_document_paths() -> None:
    graph = build_chat_routing_graph()

    greeting = graph.invoke({"question": "Hello!", "history": []})
    metadata = graph.invoke({"question": "How many documents are uploaded?", "history": []})
    document = graph.invoke({
        "question": "What was the revenue?",
        "evidence": [{"content": "Revenue was 125"}],
        "history": [],
    })
    insufficient = graph.invoke({
        "question": "What was the revenue?",
        "evidence": [],
        "history": [],
    })

    assert greeting["route"] == "greeting"
    assert greeting["history"][0]["route"] == "greeting"
    assert metadata["route"] == "metadata"
    assert document["status"] == "completed"
    assert "retrieval" in [item["node"] for item in document["history"]]
    assert insufficient["answer"].startswith("Insufficient evidence")


def test_langgraph_validation_rejects_unknown_kind() -> None:
    graph = build_workflow_graph()
    state = graph.invoke({"kind": "unknown", "input": {}, "approved": False, "history": []})

    assert state["status"] == "failed"
    assert state["error"] == "Unsupported workflow kind"
    assert state["history"][0]["node"] == "validate"


def test_langgraph_ingestion_and_review_transitions() -> None:
    graph = build_workflow_graph()
    ingestion = graph.invoke(
        {
            "kind": "ingestion",
            "input": {"document_id": "doc-1"},
            "approved": False,
            "history": [],
        }
    )
    review = graph.invoke(
        {
            "kind": "review",
            "input": {"action": "publish"},
            "approved": False,
            "history": [],
        }
    )

    assert ingestion["status"] == "completed"
    assert ingestion["output"]["queued"] is True
    assert review["status"] == "waiting_approval"
    approved = graph.invoke({**review, "approved": True, "history": []})
    assert approved["status"] == "completed"


@pytest.mark.asyncio
async def test_workflow_api_persists_run_and_review_checkpoints() -> None:
    suffix = uuid4().hex
    await init_database()
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        password = "a-secure-test-password"
        email = f"phase11-{suffix}@example.com"
        registered = await client.post(
            "/auth/register",
            json={"email": email, "display_name": "Phase 11 Test", "password": password},
        )
        login = await client.post(
            "/auth/login",
            json={"email": email, "password": password},
        )
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
        organization = await client.post(
            "/organizations",
            headers=headers,
            json={"name": "Phase 11 Org", "slug": f"phase11-org-{suffix}"},
        )
        organization_id = organization.json()["id"]
        workspace = await client.post(
            f"/organizations/{organization_id}/workspaces",
            headers=headers,
            json={"name": "Phase 11 Workspace", "slug": f"phase11-workspace-{suffix}"},
        )
        workspace_id = workspace.json()["id"]

        started = await client.post(
            f"/organizations/{organization_id}/workspaces/{workspace_id}/workflows",
            headers=headers,
            json={"kind": "review", "input": {"action": "publish"}},
        )
        assert started.status_code == 201
        run_id = started.json()["id"]

        resumed = await client.post(
            f"/organizations/{organization_id}/workspaces/{workspace_id}/workflows/{run_id}/resume",
            headers=headers,
            json={"approved": True},
        )

        listed = await client.get(
            f"/organizations/{organization_id}/workspaces/{workspace_id}/workflows",
            headers=headers,
        )

        from app.core import database as database_module
        from app.models.identity import Organization, User
        from sqlalchemy import delete

        async with database_module.session_factory() as session:
            checkpoints = await session.scalars(
                select(WorkflowCheckpoint).where(
                    WorkflowCheckpoint.workflow_run_id == UUID(run_id)
                )
            )
            checkpoint_count = len(list(checkpoints))
            await session.execute(delete(Organization).where(Organization.id == UUID(organization_id)))
            await session.execute(delete(User).where(User.id == UUID(registered.json()["id"])))
            await session.commit()

    await close_database()
    assert started.json()["status"] == "waiting_approval"
    assert resumed.status_code == 200
    assert resumed.json()["status"] == "completed"
    assert checkpoint_count == 3
    assert listed.status_code == 200



@pytest.mark.asyncio
async def test_research_checkpoint_and_uploader_only_routes(monkeypatch) -> None:
    from unittest.mock import AsyncMock

    from app.api.routes import conversations
    from app.core import database
    from app.models.identity import OrganizationMember, WorkspaceMember

    cloud = AsyncMock(side_effect=AssertionError("Cloud transport should be blocked"))
    monkeypatch.setattr(conversations, "research", cloud)
    await init_database()
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test",
        ) as client:
            async def register():
                credentials = {"email": f"research-{uuid4().hex}@example.com",
                               "password": "synthetic-password-long"}
                response = await client.post(
                    "/auth/register", json={**credentials, "display_name": "Synthetic"},
                )
                response.raise_for_status()
                token = (await client.post("/auth/login", json=credentials)).json()["access_token"]
                return UUID(response.json()["id"]), {"Authorization": f"Bearer {token}"}

            _, owner = await register()
            other_id, other = await register()
            org = (await client.post(
                "/organizations", headers=owner, json={"name": "Research", "slug": uuid4().hex},
            )).json()["id"]
            workspace = (await client.post(
                f"/organizations/{org}/workspaces", headers=owner,
                json={"name": "Review", "slug": uuid4().hex},
            )).json()["id"]
            async with database.session_factory() as session:
                session.add_all([
                    OrganizationMember(organization_id=UUID(org), user_id=other_id, role="member"),
                    WorkspaceMember(workspace_id=UUID(workspace), user_id=other_id, role="member"),
                ])
                await session.commit()
            base = f"/organizations/{org}/workspaces/{workspace}"
            document = await client.post(
                f"{base}/documents", headers=owner,
                files={"file": ("Private-synthetic.csv", b"record\\nFictional\\n", "text/csv")},
            )
            assert document.status_code == 201, document.text
            document_id = document.json()["id"]
            assert (await client.get(f"{base}/documents", headers=other)).json() == []
            assert (await client.get(f"{base}/documents/{document_id}", headers=owner)).status_code == 200
            for suffix in ("", "/chunks", "/sections"):
                denied = await client.get(f"{base}/documents/{document_id}{suffix}", headers=other)
                assert denied.status_code == 404
            conversation = (await client.post(
                f"{base}/conversations", headers=owner, json={"title": "Research"},
            )).json()["id"]
            started = await client.post(
                f"{base}/workflows", headers=owner, json={
                    "kind": "research", "input": {"conversation_id": conversation,
                                                 "question": "Read missing.pdf"},
                },
            )
            assert started.status_code == 201, started.text
            assert started.json()["status"] == "awaiting_clarification"
            resume = f"{base}/workflows/{started.json()['id']}/resume"
            assert (await client.post(resume, headers=other, json={"approved": True})).status_code == 404
            clarified = await client.post(resume, headers=owner, json={"question": "Hello"})
            assert clarified.json()["status"] == "waiting_approval"
            approved = await client.post(resume, headers=owner, json={"approved": True})
            assert approved.json()["status"] == "completed"
            assert approved.json()["state"]["message_id"]
            assert (await client.post(resume, headers=owner, json={"approved": True})).status_code == 409
            cloud.assert_not_awaited()
    finally:
        await close_database()
