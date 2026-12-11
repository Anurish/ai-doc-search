import asyncio
import logging
from uuid import UUID

import httpx
from sqlalchemy import select

import app.models.identity  # noqa: F401
from app.core import database as database_module
from app.core.database import init_database
from app.core.storage import download_object
from app.document_policy import extract_policy_metadata
from app.embeddings.providers import LocalEmbeddingProvider
from app.embeddings.service import generate_document_chunks
from app.ingestion.parsers import get_parser
from app.models.documents import (
    Document,
    DocumentChunk,
    DocumentStatus,
    DocumentVersion,
    ExtractedSection,
    ProcessingJob,
)
from app.indexing.hybrid import index_chunks
from app.indexing.qdrant import upsert_points

logger = logging.getLogger(__name__)


class NoSearchableText(ValueError):
    pass


class RetryDocumentProcessing(RuntimeError):
    def __init__(self, attempt: int):
        super().__init__("A transient dependency failure interrupted ingestion")
        self.attempt = attempt


async def index_document_chunks(
    document: Document,
    chunks: list[DocumentChunk],
) -> int:
    if not chunks:
        return 0

    dimensions = {chunk.embedding_dimensions for chunk in chunks}
    if len(dimensions) != 1 or None in dimensions:
        raise ValueError("Document chunks use inconsistent embedding dimensions")

    models = {chunk.embedding_model for chunk in chunks}
    if len(models) != 1:
        raise ValueError("Document chunks use inconsistent embedding models")
    model = next(iter(models))

    points = []
    for chunk in chunks:
        if chunk.embedding is None:
            raise ValueError("Document chunk has no embedding")
        if len(chunk.embedding) != chunk.embedding_dimensions:
            raise ValueError("Document chunk embedding has the wrong dimensions")
        points.append(
            {
                "id": str(chunk.id),
                "vector": chunk.embedding,
                "payload": {
                    "organization_id": str(document.organization_id),
                    "workspace_id": str(document.workspace_id),
                    "document_id": str(document.id),
                    "chunk_id": str(chunk.id),
                    "page_number": chunk.page_number,
                    "section_name": chunk.section_name,
                    "embedding_model": model,
                },
            }
        )
    dimension = next(iter(dimensions))
    if model and model.startswith("local:"):
        await upsert_points(dimension, points, model)
    else:
        await upsert_points(dimension, points)
    return len(points)


async def process_document(document_id: UUID, attempt: int = 1) -> None:
    await init_database()
    if database_module.session_factory is None:
        raise RuntimeError("Database session factory is not initialized")

    async with database_module.session_factory() as session:
        document = await session.get(Document, document_id, with_for_update=True)
        if document is None or document.status in {DocumentStatus.COMPLETED.value, DocumentStatus.FAILED.value}:
            return

        job = await session.scalar(
            select(ProcessingJob)
            .where(ProcessingJob.document_id == document_id)
            .order_by(ProcessingJob.attempt.desc())
            .limit(1)
        )
        if job is None:
            job = ProcessingJob(document_id=document_id, status="queued", attempt=1)
            session.add(job)

        if job.status == "retrying":
            attempt = max(attempt, job.attempt + 1)

        document.status = DocumentStatus.PROCESSING.value
        job.status = "processing"
        job.attempt = attempt
        job.error = None
        await session.commit()
        job_id = job.id

        try:
            document = await session.get(
                Document, document_id, with_for_update=True, populate_existing=True
            )
            if document is None or document.status == DocumentStatus.COMPLETED.value:
                return

            version = await session.scalar(
                select(DocumentVersion)
                .where(DocumentVersion.document_id == document_id)
                .order_by(DocumentVersion.version_number.desc())
                .limit(1)
            )
            if version is None:
                raise ValueError("Document version not found")

            content = await asyncio.to_thread(download_object, version.object_key)
            parser = get_parser(document.original_filename)
            parsed_items = await asyncio.to_thread(parser.parse, document.original_filename, content)
            if parsed_items and document.policy_metadata is None:
                policy = extract_policy_metadata(parsed_items[0].content)
                if policy is not None:
                    document.policy_metadata = policy.model_dump(mode="json")

            await session.execute(
                ExtractedSection.__table__.delete().where(
                    ExtractedSection.document_id == document_id
                )
            )
            for position, item in enumerate(parsed_items):
                session.add(
                    ExtractedSection(
                        document_id=document_id,
                        page_number=item.page_number,
                        section_name=item.section_name,
                        content_type=item.content_type,
                        content=item.content,
                        position=position,
                    )
                )

            await session.flush()
            provider = LocalEmbeddingProvider()
            try:
                chunks = await generate_document_chunks(
                    session,
                    document_id,
                    provider if provider.enabled else None,
                    commit=False,
                )
            except (httpx.HTTPError, RuntimeError) as exc:
                logger.warning(
                    "Embedding failed for document %s (%s); retaining sparse chunks",
                    document_id,
                    type(exc).__name__,
                )
                chunks = await generate_document_chunks(session, document_id, commit=False)

            if not chunks:
                raise NoSearchableText()

            if provider.enabled and all(
                chunk.embedding is not None and chunk.embedding_model == provider.model
                for chunk in chunks
            ):
                try:
                    await index_document_chunks(document, chunks)
                except (httpx.HTTPError, RuntimeError, ValueError) as exc:
                    logger.warning(
                        "Vector indexing failed for document %s (%s); sparse retrieval "
                        "remains available",
                        document_id,
                        type(exc).__name__,
                    )

            await index_chunks(document, chunks)
            document.policy_sync_pending = False
            document.status = DocumentStatus.COMPLETED.value
            job.status = "completed"
            await session.commit()
        except Exception as exc:
            retry = attempt < 3 and (
                isinstance(exc, httpx.TransportError)
                or isinstance(exc, httpx.HTTPStatusError)
                and (exc.response.status_code == 429 or exc.response.status_code >= 500)
            )
            await session.rollback()
            document = await session.get(Document, document_id, with_for_update=True)
            job = await session.get(ProcessingJob, job_id)
            if (
                document is not None
                and job is not None
                and document.status != DocumentStatus.COMPLETED.value
            ):
                document.status = DocumentStatus.UPLOADED.value if retry else DocumentStatus.FAILED.value
                job.status = "retrying" if retry else "failed"
                job.error = None if retry else (
                    "No searchable text was extracted. Scanned PDFs require OCR."
                    if isinstance(exc, NoSearchableText) else "Document processing failed"
                )
                await session.commit()
                if retry:
                    raise RetryDocumentProcessing(attempt + 1) from exc
            raise
