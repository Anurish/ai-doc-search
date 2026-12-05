"""Populate the separate hybrid index from existing document chunks."""

import asyncio
from uuid import UUID

from sqlalchemy import select

from app.core import database
from app.indexing.hybrid import client, collection, index_chunks
from app.models.documents import Document, DocumentChunk, DocumentStatus


async def main() -> None:
    await database.init_database()
    try:
        if database.session_factory is None:
            raise RuntimeError("Database session unavailable")
        async with database.session_factory() as session:
            ids = list(await session.scalars(select(Document.id).where(
                Document.status == DocumentStatus.COMPLETED.value,
            ).order_by(Document.id)))
        for id_ in ids:
            await index_existing(id_)
        print(f"Checked {len(ids)} completed documents")
    finally:
        await database.close_database()


async def index_existing(document_id: UUID) -> None:
    if database.session_factory is None:
        raise RuntimeError("Database session unavailable")
    async with database.session_factory() as session:
        document = await session.get(Document, document_id, with_for_update=True)
        if document is None or document.status != DocumentStatus.COMPLETED.value:
            return
        chunks = list(await session.scalars(select(DocumentChunk).where(
            DocumentChunk.document_id == document_id,
        ).order_by(DocumentChunk.position)))
        if not chunks:
            raise RuntimeError(f"Completed document has no chunks: {document_id}")
        await index_chunks(document, chunks)
        async with client() as qdrant:
            name = collection(document.workspace_id, document.uploader_id)
            response = await qdrant.post(f"/collections/{name}/points/count", json={
                "exact": True,
                "filter": {"must": [{"has_id": [str(chunk.id) for chunk in chunks]}]},
            })
            response.raise_for_status()
            if response.json()["result"]["count"] != len(chunks):
                raise RuntimeError(f"Backfill verification failed for document {document_id}")


if __name__ == "__main__":
    asyncio.run(main())
