from hashlib import sha256
from math import isfinite
from uuid import UUID, uuid5

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.chunking.chunker import chunk_text
from app.core.config import get_settings
from app.embeddings.providers import EmbeddingProvider
from app.indexing.relationships import replace_relationships
from app.models.documents import Document, DocumentChunk, ExtractedSection


async def generate_document_chunks(
    session: AsyncSession,
    document_id: UUID,
    provider: EmbeddingProvider | None = None,
    *,
    commit: bool = True,
) -> list[DocumentChunk]:
    document = await session.get(Document, document_id, with_for_update=True)
    if document is None:
        raise ValueError("Document not found")

    settings = get_settings()
    sections = await session.scalars(
        select(ExtractedSection)
        .where(ExtractedSection.document_id == document_id)
        .order_by(ExtractedSection.position)
    )
    chunks = [
        chunk
        for section in sections
        for chunk in chunk_text(
            section.content,
            section.page_number,
            section.section_name,
            settings.chunk_size,
            settings.chunk_overlap,
        )
    ]

    existing = {
        (record.position, record.content, record.page_number, record.section_name): record
        for record in await session.scalars(
            select(DocumentChunk).where(DocumentChunk.document_id == document_id)
        )
    }
    model = getattr(provider, "model", type(provider).__name__)
    pending = [
        position for position, chunk in enumerate(chunks)
        if provider is not None and (
            (record := existing.get((position, chunk.content, chunk.page_number, chunk.section_name)))
            is None or record.embedding is None or record.embedding_model != model
        )
    ]
    embeddings = await provider.embed([chunks[i].content for i in pending]) if pending else []
    if len(embeddings) != len(pending) or any(
        not vector or len(vector) != len(embeddings[0]) or not all(map(isfinite, vector))
        for vector in embeddings
    ):
        raise RuntimeError("Embedding provider returned inconsistent results")
    vectors = dict(zip(pending, embeddings, strict=True))
    document_chunks = []
    for position, chunk in enumerate(chunks):
        key = (position, chunk.content, chunk.page_number, chunk.section_name)
        record = existing.pop(key, None)
        if record is None:
            identity = sha256(repr(key).encode("utf-8")).hexdigest()
            record = DocumentChunk(
                id=uuid5(document_id, identity),
                document_id=document_id,
                position=position,
                content=chunk.content,
                page_number=chunk.page_number,
                section_name=chunk.section_name,
            )
            session.add(record)
        if position in vectors:
            record.embedding = vectors[position]
            record.embedding_dimensions = len(vectors[position])
            record.embedding_model = model
        document_chunks.append(record)

    for record in existing.values():
        await session.delete(record)
    await session.flush()
    await replace_relationships(session, document, document_chunks)
    if commit:
        await session.commit()
    else:
        await session.flush()
    return document_chunks
