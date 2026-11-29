from uuid import UUID, uuid4

import httpx
import pytest

from app.core.database import close_database, init_database
from app.intelligence.services import compare_document_sections, extract_structured_values
from app.main import app


def test_comparison_identifies_shared_and_unique_lines() -> None:
    result = compare_document_sections(
        {
            "doc-a": ["Revenue was 125", "Shared term", "Only in A"],
            "doc-b": ["Revenue was 125", "Shared term", "Only in B"],
        }
    )

    assert "revenue was 125" in result["shared"]
    assert "shared term" in result["shared"]
    assert "only in a" in result["differences"]["doc-a"]
    assert "only in b" in result["differences"]["doc-b"]


def test_structured_extraction_returns_types_and_unavailable_values() -> None:
    result = extract_structured_values(
        {
            "type": "object",
            "properties": {
                "revenue": {"type": "number"},
                "approved": {"type": "boolean"},
                "owner": {"type": "string"},
                "missing": {"type": "string"},
            },
        },
        "Revenue was 125.5\nApproved: true\nOwner: Acme",
    )

    assert result["revenue"] == 125.5
    assert result["approved"] is True
    assert "Acme" in result["owner"]
    assert result["missing"] is None


@pytest.mark.asyncio
async def test_intelligence_routes_reject_cross_tenant_documents() -> None:
    suffix = uuid4().hex
    await init_database()
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        password = "a-secure-test-password"
        email_a = f"phase10-a-{suffix}@example.com"
        email_b = f"phase10-b-{suffix}@example.com"

        registered_a = await client.post(
            "/auth/register",
            json={"email": email_a, "display_name": "Phase 10 A", "password": password},
        )
        registered_b = await client.post(
            "/auth/register",
            json={"email": email_b, "display_name": "Phase 10 B", "password": password},
        )
        assert registered_a.status_code == 201
        assert registered_b.status_code == 201

        login_a = await client.post(
            "/auth/login",
            json={"email": email_a, "password": password},
        )
        login_b = await client.post(
            "/auth/login",
            json={"email": email_b, "password": password},
        )
        headers_a = {"Authorization": f"Bearer {login_a.json()['access_token']}"}
        headers_b = {"Authorization": f"Bearer {login_b.json()['access_token']}"}

        org_a = await client.post(
            "/organizations",
            headers=headers_a,
            json={"name": "Phase 10 A", "slug": f"phase10-a-{suffix}"},
        )
        org_b = await client.post(
            "/organizations",
            headers=headers_b,
            json={"name": "Phase 10 B", "slug": f"phase10-b-{suffix}"},
        )
        org_a_id = org_a.json()["id"]
        org_b_id = org_b.json()["id"]
        ws_a = await client.post(
            f"/organizations/{org_a_id}/workspaces",
            headers=headers_a,
            json={"name": "Phase 10 A Workspace", "slug": f"phase10-a-ws-{suffix}"},
        )
        ws_b = await client.post(
            f"/organizations/{org_b_id}/workspaces",
            headers=headers_b,
            json={"name": "Phase 10 B Workspace", "slug": f"phase10-b-ws-{suffix}"},
        )
        ws_a_id = ws_a.json()["id"]
        ws_b_id = ws_b.json()["id"]

        from app.core import database as database_module
        from app.models.documents import Document, DocumentStatus
        from app.models.identity import Organization, User

        async with database_module.session_factory() as session:
            doc_a = Document(
                organization_id=UUID(org_a_id),
                workspace_id=UUID(ws_a_id),
                uploader_id=UUID(registered_a.json()["id"]),
                original_filename="a.csv",
                content_type="text/csv",
                byte_size=10,
                sha256="1" * 64,
                status=DocumentStatus.COMPLETED.value,
            )
            doc_b = Document(
                organization_id=UUID(org_b_id),
                workspace_id=UUID(ws_b_id),
                uploader_id=UUID(registered_b.json()["id"]),
                original_filename="b.csv",
                content_type="text/csv",
                byte_size=10,
                sha256="2" * 64,
                status=DocumentStatus.COMPLETED.value,
            )
            session.add_all([doc_a, doc_b])
            await session.commit()
            doc_a_id = str(doc_a.id)
            doc_b_id = str(doc_b.id)

        cross_compare = await client.post(
            f"/organizations/{org_a_id}/workspaces/{ws_a_id}/intelligence/compare",
            headers=headers_a,
            json={"document_ids": [doc_a_id, doc_b_id]},
        )

        cross_extract = await client.post(
            f"/organizations/{org_a_id}/workspaces/{ws_a_id}/intelligence/extract",
            headers=headers_a,
            json={
                "document_ids": [doc_b_id],
                "schema": {"type": "object", "properties": {"owner": {"type": "string"}}},
            },
        )

        from sqlalchemy import delete

        async with database_module.session_factory() as session:
            await session.execute(delete(Organization).where(Organization.id.in_([UUID(org_a_id), UUID(org_b_id)])))
            await session.execute(delete(User).where(User.id.in_([UUID(registered_a.json()["id"]), UUID(registered_b.json()["id"])])))
            await session.commit()

    await close_database()
    assert cross_compare.status_code == 404
    assert cross_extract.status_code == 404
