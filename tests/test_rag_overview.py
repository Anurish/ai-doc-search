from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.api.routes.conversations import document_overview_evidence
from app.core.config import get_settings
from app.models.documents import Document, DocumentChunk
from app.models.identity import Organization, User, Workspace


async def test_summary_samples_the_whole_selected_file_and_shares_the_budget() -> None:
    engine = create_async_engine(get_settings().database_url)
    suffix = uuid4().hex
    try:
        # The uncommitted fixture is rolled back when the session closes.
        async with AsyncSession(engine) as session:
            user = User(email=f"{suffix}@example.com", password_hash="unused", display_name="Test")
            org = Organization(name="Test", slug=suffix)
            session.add_all([user, org])
            await session.flush()
            workspace = Workspace(organization_id=org.id, name="Test", slug=suffix)
            session.add(workspace)
            await session.flush()
            documents = []
            for filename, pages in [("resume.pdf", 9), ("tax.pdf", 2)]:
                doc = Document(
                    organization_id=org.id, workspace_id=workspace.id, uploader_id=user.id,
                    original_filename=filename, content_type="application/pdf",
                    byte_size=100, sha256="0" * 64, status="completed",
                )
                session.add(doc)
                await session.flush()
                for page in range(1, pages + 1):
                    session.add(DocumentChunk(
                        document_id=doc.id, position=page - 1, content=f"Page {page}",
                        page_number=page,
                    ))
                documents.append(doc)
            await session.flush()

            async def sources(ids, limit, pages=()):
                evidence = await document_overview_evidence(
                    "summarize the PDFs", org.id, workspace.id, ids, limit, session, list(pages),
                )
                return [(item["document_name"], item["page_number"]) for item in evidence]

            assert await sources([documents[0].id], 3) == [
                ("resume.pdf", 1), ("resume.pdf", 5), ("resume.pdf", 9),
            ]
            assert await sources([], 4) == [
                ("resume.pdf", 1), ("resume.pdf", 9), ("tax.pdf", 1), ("tax.pdf", 2),
            ]
            assert await sources([documents[0].id], 3, [3]) == [("resume.pdf", 3)]
    finally:
        await engine.dispose()
