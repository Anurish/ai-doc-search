from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import delete

from app.chunking.chunker import chunk_text
from app.core.database import close_database, init_database
from app.embeddings.providers import FixedEmbeddingProvider, LocalEmbeddingProvider
from app.embeddings.service import generate_document_chunks
from app.main import app
from app.models.documents import Document, DocumentStatus, ExtractedSection
from app.models.identity import Organization, User


def test_chunking_preserves_overlap_and_metadata() -> None:
    chunks = chunk_text(
        "abcdefghijklmnopqrstuvwxyz",
        page_number=3,
        section_name="Introduction",
        chunk_size=10,
        overlap=3,
    )

    assert len(chunks) == 4
    assert chunks[0].content == "abcdefghij"
    assert chunks[1].content == "hijklmnopq"
    assert all(chunk.page_number == 3 for chunk in chunks)
    assert all(chunk.section_name == "Introduction" for chunk in chunks)


def test_chunking_preserves_resume_line_boundaries() -> None:
    chunks = chunk_text(
        "Experience\nPHP Developer at Acme\nLed web application development",
        page_number=1,
        section_name=None,
        chunk_size=100,
        overlap=0,
    )

    assert len(chunks) == 1
    assert chunks[0].content == (
        "Experience\nPHP Developer at Acme\nLed web application development"
    )


def test_chunking_rejects_invalid_overlap() -> None:
    with pytest.raises(ValueError):
        chunk_text("content", 1, "Section", 10, 10)


@pytest.mark.asyncio
async def test_fixed_embedding_provider_has_stable_dimensions() -> None:
    provider = FixedEmbeddingProvider()
    embeddings = await provider.embed(["first", "second"])

    assert len(embeddings) == 2
    assert all(len(embedding) == provider.dimensions for embedding in embeddings)
    assert embeddings[0] != embeddings[1]


@pytest.mark.asyncio
async def test_local_provider_is_optional(monkeypatch) -> None:
    from app.core.config import get_settings
    monkeypatch.setattr(get_settings(), "embedding_model", "")
    provider = LocalEmbeddingProvider()
    assert await provider.embed(["test"]) == []


@pytest.mark.asyncio
async def test_document_chunk_generation_persists_embeddings() -> None:
    suffix = uuid4().hex
    password = "a-secure-test-password"
    email = f"phase6-{suffix}@example.com"

    await init_database()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        registered = await client.post(
            "/auth/register",
            json={"email": email, "display_name": "Phase 6 Test", "password": password},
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
            json={"name": "Phase 6 Org", "slug": f"phase6-org-{suffix}"},
        )
        organization_id = organization.json()["id"]
        workspace = await client.post(
            f"/organizations/{organization_id}/workspaces",
            headers=headers,
            json={"name": "Phase 6 Workspace", "slug": f"phase6-workspace-{suffix}"},
        )
        workspace_id = workspace.json()["id"]

        from app.core import database as database_module

        async with database_module.session_factory() as session:
            document = Document(
                organization_id=UUID(organization_id),
                workspace_id=UUID(workspace_id),
                uploader_id=UUID(registered.json()["id"]),
                original_filename="phase6.csv",
                content_type="text/csv",
                byte_size=20,
                sha256="0" * 64,
                status=DocumentStatus.COMPLETED.value,
            )
            session.add(document)
            await session.flush()
            session.add(
                ExtractedSection(
                    document_id=document.id,
                    page_number=1,
                    section_name="Phase 6",
                    content_type="table",
                    content="name,amount\nAcme,125",
                    position=0,
                )
            )
            await session.commit()
            chunks = await generate_document_chunks(
                session,
                document.id,
                FixedEmbeddingProvider(),
            )

        document_id = str(document.id)
        get_response = await client.get(
            f"/organizations/{organization_id}/workspaces/{workspace_id}/documents/"
            f"{document_id}/chunks",
            headers=headers,
        )

        async with database_module.session_factory() as session:
            await session.execute(
                delete(Organization).where(Organization.slug == f"phase6-org-{suffix}")
            )
            await session.execute(delete(User).where(User.email == email))
            await session.commit()

    await close_database()
    assert len(chunks) == 1
    assert get_response.status_code == 200
    assert get_response.json()[0]["embedding_dimensions"] == 8
