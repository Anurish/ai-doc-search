import asyncio
import logging
from uuid import UUID

from app.core.database import close_database, init_database
from app.ingestion.queue import dequeue_document, requeue_document
from app.ingestion.service import process_document

logger = logging.getLogger(__name__)


async def run_worker_one() -> bool:
    queued = await asyncio.to_thread(dequeue_document, timeout_seconds=1)
    if queued is None:
        return False

    await process_document(UUID(str(queued["document_id"])), int(queued.get("attempt", 1)))
    return True


async def _run_forever() -> None:
    await init_database()
    try:
        while True:
            try:
                queued = await asyncio.to_thread(dequeue_document, timeout_seconds=5)
                if queued is None:
                    continue
                attempt = int(queued.get("attempt", 1))
                document_id = UUID(str(queued["document_id"]))
                try:
                    await process_document(document_id, attempt)
                except Exception as exc:
                    logger.warning(
                        "Document processing failed for %s (%s)", document_id, type(exc).__name__
                    )
                    if attempt < 3:
                        await asyncio.to_thread(requeue_document, str(document_id), attempt + 1)
            except Exception as exc:
                logger.warning("Document queue operation failed (%s)", type(exc).__name__)
                await asyncio.sleep(1)
    finally:
        await close_database()


def run_worker() -> None:
    asyncio.run(_run_forever())
