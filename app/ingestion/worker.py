import asyncio
import logging
from uuid import UUID

from sqlalchemy import select

from app.core import database
from app.core.database import close_database, init_database
from app.ingestion.queue import dequeue_document, requeue_document
from app.ingestion.service import RetryDocumentProcessing, process_document
from app.indexing.hybrid import sync_policy_metadata
from app.indexing.relationships import GRAPH_INDEX_VERSION, replace_relationships

from app.models.documents import Document, DocumentChunk, DocumentStatus

logger = logging.getLogger(__name__)


async def run_worker_one() -> bool:
    queued = await asyncio.to_thread(dequeue_document, timeout_seconds=1)
    if queued is None:
        return False

    try:
        await process_document(UUID(str(queued["document_id"])), int(queued.get("attempt", 1)))
    except RetryDocumentProcessing as exc:
        await asyncio.to_thread(requeue_document, str(queued["document_id"]), exc.attempt)
    return True


async def pending_document() -> UUID | None:
    """Recover a committed upload if Redis enqueue or worker delivery was interrupted."""
    if database.session_factory is None:
        raise RuntimeError("Database session unavailable")
    async with database.session_factory() as session:
        return await session.scalar(select(Document.id).where(
            Document.status.in_((DocumentStatus.UPLOADED.value, DocumentStatus.PROCESSING.value)),
        ).order_by(Document.created_at).limit(1))


async def sync_pending_policy() -> None:
    if database.session_factory is None:
        raise RuntimeError("Database session unavailable")
    for _ in range(8):
        async with database.session_factory() as session:
            document = await session.scalar(select(Document).where(
                Document.policy_sync_pending.is_(True),
            ).order_by(Document.updated_at).limit(1).with_for_update(skip_locked=True))
            if document is None:
                return
            await sync_policy_metadata(document)
            document.policy_sync_pending = False
            await session.commit()


async def backfill_relationships() -> None:
    if database.session_factory is None:
        raise RuntimeError("Database session unavailable")
    async with database.session_factory() as session:
        document = await session.scalar(select(Document).where(
            Document.status == DocumentStatus.COMPLETED.value,
            Document.graph_index_version < GRAPH_INDEX_VERSION,
        ).order_by(Document.created_at).limit(1).with_for_update(skip_locked=True))
        if document is not None:
            chunks = list(await session.scalars(select(DocumentChunk).where(DocumentChunk.document_id == document.id)))
            await replace_relationships(session, document, chunks)
            await session.commit()


async def _run_forever() -> None:
    await init_database()
    try:
        while True:
            try:
                queued = await asyncio.to_thread(dequeue_document, timeout_seconds=5)
                if queued is None:
                    try:
                        await sync_pending_policy()
                    except Exception as exc:
                        logger.warning("Policy metadata synchronization failed (%s)", type(exc).__name__)
                    document_id = await pending_document()
                    if document_id is None:
                        await backfill_relationships()
                        continue
                    attempt = 1
                else:
                    attempt = int(queued.get("attempt", 1))
                    document_id = UUID(str(queued["document_id"]))
                try:
                    await process_document(document_id, attempt)
                except RetryDocumentProcessing as exc:
                    await asyncio.to_thread(requeue_document, str(document_id), exc.attempt)
                except Exception as exc:
                    logger.warning(
                        "Document processing failed for %s (%s)", document_id, type(exc).__name__
                    )
            except Exception as exc:
                logger.warning("Document queue operation failed (%s)", type(exc).__name__)
                await asyncio.sleep(1)
    finally:
        await close_database()


def run_worker() -> None:
    asyncio.run(_run_forever())
