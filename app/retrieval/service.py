import logging
from typing import Any
from uuid import UUID

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.embeddings.providers import LocalEmbeddingProvider
from app.models.documents import Document, DocumentChunk, DocumentStatus
from app.retrieval.hybrid import metadata_matches, reciprocal_rank_fusion, sparse_rank
from app.retrieval.qdrant import dense_search
from app.retrieval.relevance import validate_relevant_chunks
from app.retrieval.rerank import Reranker
from app.retrieval.sections import requested_headings, section_chunks

logger = logging.getLogger(__name__)


async def search_workspace_chunks(
    session: AsyncSession,
    query: str,
    organization_id: UUID,
    workspace_id: UUID,
    limit: int,
    document_ids: list[UUID] | None = None,
    page_numbers: list[int] | None = None,
    *,
    mode: str = "hybrid",
    owner_id: UUID | None = None,
) -> list[dict[str, Any]]:
    candidate_limit = max(limit * 3, 10)
    provider = LocalEmbeddingProvider()
    dense_results = []
    try:
        embeddings = (
            await provider.embed([query], query=True)
            if mode != "basic" and provider.enabled else []
        )
        if embeddings:
            dense_results = await dense_search(
                len(embeddings[0]),
                embeddings[0],
                organization_id,
                workspace_id,
                candidate_limit,
                document_ids,
                page_numbers,
                model=provider.model,
            )
    except (httpx.HTTPError, RuntimeError) as exc:
        logger.debug("Dense retrieval unavailable (%s); using keyword search", type(exc).__name__)

    chunk_query = (
        select(
            DocumentChunk.id,
            DocumentChunk.document_id,
            DocumentChunk.content,
            DocumentChunk.page_number,
            DocumentChunk.section_name,
            DocumentChunk.embedding_model,
            Document.original_filename,
        )
        .join(Document, DocumentChunk.document_id == Document.id)
        .where(
            Document.organization_id == organization_id,
            Document.workspace_id == workspace_id,
            Document.status == DocumentStatus.COMPLETED.value,
        )
    )
    if owner_id is not None:
        chunk_query = chunk_query.where(Document.uploader_id == owner_id)
    if document_ids:
        chunk_query = chunk_query.where(DocumentChunk.document_id.in_(document_ids))
    if page_numbers:
        chunk_query = chunk_query.where(DocumentChunk.page_number.in_(page_numbers))

    rows = await session.execute(
        chunk_query.order_by(DocumentChunk.document_id, DocumentChunk.position, DocumentChunk.id)
    )
    records = {}
    embedding_models = {}
    for row in rows:
        chunk_id = str(row.id)
        records[chunk_id] = {
            "id": chunk_id,
            "payload": {
                "chunk_id": chunk_id,
                "document_id": str(row.document_id),
                "document_name": row.original_filename,
                "content": row.content,
                "page_number": row.page_number,
                "section_name": row.section_name,
            },
        }
        embedding_models[chunk_id] = row.embedding_model

    # Use the live, workspace-scoped row as the source for every candidate.
    dense_candidates = []
    for result in dense_results:
        payload = result.get("payload")
        if not isinstance(payload, dict) or not metadata_matches(
            payload, organization_id, workspace_id, document_ids or [], page_numbers
        ):
            continue
        chunk_id = str(payload.get("chunk_id") or result.get("id"))
        record = records.get(chunk_id)
        if (
            record is None
            or payload.get("document_id") != record["payload"]["document_id"]
            or embedding_models[chunk_id] != provider.model
        ):
            continue
        dense_candidates.append({**record, "score": result["score"]})

    headings = requested_headings(query)
    if mode != "semantic" and headings:
        sections = section_chunks((record["payload"] for record in records.values()), headings)
        if sections:
            return sections[:limit]

    sparse_ranked = ([] if mode == "semantic" else
                     sparse_rank(query, list(records.values()), candidate_limit))
    fused = reciprocal_rank_fusion([dense_candidates, sparse_ranked], limit=candidate_limit * 2)
    reranked = await Reranker().rerank(query, fused, len(fused))
    evidence = [
        {
            **result["payload"],
            "_rerank_score": result["_rerank_score"],
            "_dense_score": result.get("score"),
        }
        for result in reranked
    ]
    settings = get_settings()
    relevant = validate_relevant_chunks(
        query, evidence, settings.lexical_relevance_threshold, settings.dense_relevance_threshold
    )[:limit]
    for item in relevant:
        dense_score = item.pop("_dense_score")
        item["_semantic_match"] = (
            isinstance(dense_score, (int, float))
            and dense_score >= settings.dense_relevance_threshold
        )
    return relevant
