from uuid import UUID, uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.database import close_database, init_database
from app.core.middleware import auth_attempts
from app.evaluation.metrics import answer_evidence_coverage, retrieval_metrics
from app.main import app


def test_retrieval_metrics_are_deterministic() -> None:
    metrics = retrieval_metrics(
        ["a", "b", "c"],
        ["b", "c", "d"],
    )

    assert metrics["precision"] == 0.666667
    assert metrics["recall"] == 0.666667
    assert metrics["f1"] == 0.666667


def test_answer_evidence_coverage_is_fraction_of_answer_terms() -> None:
    coverage = answer_evidence_coverage(
        "Revenue was 125",
        ["Revenue was 125 in the annual report"],
    )

    assert coverage == 1.0


def test_security_headers_are_present() -> None:
    auth_attempts.clear()
    with TestClient(app) as client:
        response = client.get("/health/live")

    assert response.headers["x-request-id"]
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"


def test_auth_routes_are_throttled() -> None:
    auth_attempts.clear()
    with TestClient(app) as client:
        response = None
        for _ in range(21):
            response = client.post(
                "/auth/login",
                json={
                    "email": "not-a-user@example.com",
                    "password": "a-secure-test-password",
                },
            )

    assert response is not None
    assert response.status_code == 429
    assert response.headers["retry-after"] == "60"
    auth_attempts.clear()


@pytest.mark.asyncio
async def test_evaluation_endpoint_persists_metrics_and_returns_usage_shape() -> None:
    suffix = uuid4().hex
    await init_database()
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        password = "a-secure-test-password"
        email = f"phase12-{suffix}@example.com"
        registered = await client.post(
            "/auth/register",
            json={"email": email, "display_name": "Phase 12 Test", "password": password},
        )
        assert registered.status_code == 201
        login = await client.post(
            "/auth/login",
            json={"email": email, "password": password},
        )
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

        organization = await client.post(
            "/organizations",
            headers=headers,
            json={"name": "Phase 12 Org", "slug": f"phase12-org-{suffix}"},
        )
        organization_id = organization.json()["id"]
        workspace = await client.post(
            f"/organizations/{organization_id}/workspaces",
            headers=headers,
            json={"name": "Phase 12 Workspace", "slug": f"phase12-workspace-{suffix}"},
        )
        workspace_id = workspace.json()["id"]

        evaluation = await client.post(
            f"/organizations/{organization_id}/workspaces/{workspace_id}/evaluations",
            headers=headers,
            json={
                "expected_chunk_ids": [str(uuid4())],
                "retrieved_chunk_ids": [str(uuid4())],
                "answer": "Revenue was 125",
                "evidence": ["Revenue was 125"],
            },
        )
        usage = await client.get(
            f"/organizations/{organization_id}/workspaces/{workspace_id}/usage",
            headers=headers,
        )

        from app.core import database as database_module
        from app.models.identity import Organization, User
        from sqlalchemy import delete

        async with database_module.session_factory() as session:
            await session.execute(delete(Organization).where(Organization.id == UUID(organization_id)))
            await session.execute(delete(User).where(User.email == email))
            await session.commit()

    await close_database()
    assert evaluation.status_code == 200
    assert "precision" in evaluation.json()["metrics"]
    assert "answer_evidence_coverage" in evaluation.json()["metrics"]
    assert usage.status_code == 200
