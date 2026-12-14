from __future__ import annotations

import asyncio
from functools import lru_cache
from typing import TYPE_CHECKING, Literal
from uuid import UUID

import httpx

from app.core.timing import measure, timed
from app.core.config import get_settings
from app.embeddings.providers import LocalEmbeddingProvider
from app.models.documents import Document, DocumentChunk

if TYPE_CHECKING:
    from fastembed import SparseTextEmbedding

Strategy = Literal["hybrid", "semantic", "keyword"]
BGE = "BAAI/bge-small-en-v1.5"


def collection(workspace: UUID, owner: UUID) -> str:
    # Qdrant 1.15 computes IDF per collection/shard, so isolate owners physically.
    return f"documind-hybrid-v1-{workspace.hex}-{owner.hex}"


def client() -> httpx.AsyncClient:
    settings = get_settings()
    return httpx.AsyncClient(
        base_url=settings.qdrant_endpoint,
        headers={"api-key": settings.qdrant_api_key},
        timeout=30,
    )


@lru_cache(maxsize=1)
def bm25() -> SparseTextEmbedding:
    from fastembed import SparseTextEmbedding

    return SparseTextEmbedding("Qdrant/bm25", cache_dir=get_settings().embedding_cache_dir)


def sparse_vectors(texts: list[str], *, query: bool = False) -> list[dict]:
    encoder = bm25()
    vectors = encoder.query_embed(texts) if query else encoder.passage_embed(texts)
    return [
        {"indices": vector.indices.tolist(), "values": vector.values.tolist()}
        for vector in vectors
    ]


def dense_provider() -> LocalEmbeddingProvider:
    return LocalEmbeddingProvider(model_name=BGE)


async def index_chunks(document: Document, chunks: list[DocumentChunk]) -> None:
    if not chunks:
        return
    path = f"/collections/{collection(document.workspace_id, document.uploader_id)}"
    model = dense_provider()
    async with client() as qdrant:
        response = await qdrant.get(path)
        if response.status_code == 404:
            created = await qdrant.put(path, json={
                "vectors": {"dense": {"size": 384, "distance": "Cosine"}},
                "sparse_vectors": {"bm25": {"modifier": "idf"}},
            })
            if not created.is_success:
                (await qdrant.get(path)).raise_for_status()
        else:
            response.raise_for_status()

        for start in range(0, len(chunks), model.batch_size):
            batch = chunks[start:start + model.batch_size]
            texts = [chunk.content for chunk in batch]
            sparse = await asyncio.to_thread(sparse_vectors, texts)
            missing = [
                chunk for chunk in batch
                if chunk.embedding_model != model.model or chunk.embedding_dimensions != 384
                or chunk.embedding is None
            ]
            encoded = await model.embed([chunk.content for chunk in missing])
            dense = dict(zip((chunk.id for chunk in missing), encoded, strict=True))
            points = [{
                "id": str(chunk.id),
                "vector": {"dense": dense.get(chunk.id, chunk.embedding), **(
                    {"bm25": keywords} if keywords["indices"] else {}
                )},
                "payload": {
                    "document_id": str(document.id),
                    "page_number": chunk.page_number,
                    "section_name": chunk.section_name,
                    "policy_metadata": document.policy_metadata,
                },
            } for chunk, keywords in zip(batch, sparse, strict=True)]
            response = await qdrant.put(path + "/points", params={"wait": "true"}, json={
                "points": points,
            })
            response.raise_for_status()


async def sync_policy_metadata(document: Document) -> None:
    path = f"/collections/{collection(document.workspace_id, document.uploader_id)}/points/payload"
    async with client() as qdrant:
        response = await qdrant.post(path, params={"wait": "true"}, json={
            "payload": {"policy_metadata": document.policy_metadata},
            "filter": {"must": [
                {"key": "document_id", "match": {"value": str(document.id)}},
            ]},
        })
        if response.status_code != 404:
            response.raise_for_status()


async def delete_chunks(workspace: UUID, owner: UUID, document: UUID) -> None:
    async with client() as qdrant:
        response = await qdrant.post(
            f"/collections/{collection(workspace, owner)}/points/delete",
            params={"wait": "true"},
            json={"filter": {"must": [
                {"key": "document_id", "match": {"value": str(document)}},
            ]}},
        )
        if response.status_code != 404:
            response.raise_for_status()


@timed("retrieval")
async def query_points(
    workspace: UUID,
    owner: UUID,
    document_ids: list[UUID],
    text: str,
    strategy: Strategy,
    limit: int,
    *,
    page: int | None,
    section: str | None,
) -> list[tuple[UUID, float]]:
    if not document_ids:
        return []
    must = [{"key": "document_id", "match": {"any": [str(id_) for id_ in document_ids]}}]
    if page is not None:
        must.append({"key": "page_number", "match": {"value": page}})
    if section is not None:
        must.append({"key": "section_name", "match": {"value": section}})
    filter_ = {"must": must}
    legs = []
    async def dense():
        with measure("dense_query"):
            provider = LocalEmbeddingProvider(model_name=BGE, scope=(workspace, owner))
            return await provider.embed([text], query=True)

    async def keywords():
        with measure("sparse_query"):
            return await asyncio.to_thread(sparse_vectors, [text], query=True)

    if strategy == "hybrid":
        vectors, terms = await asyncio.gather(dense(), keywords())
    else:
        vectors = await dense() if strategy == "semantic" else []
        terms = await keywords() if strategy == "keyword" else []
    if vectors:
        legs.append({"using": "dense", "query": vectors[0]})
    if terms:
        sparse = terms[0]
        if sparse["indices"]:
            legs.append({"using": "bm25", "query": sparse})
    if not legs:
        return []
    if len(legs) == 2:
        query = {
            "prefetch": [
                {**leg, "filter": filter_, "limit": max(40, limit)}
                for leg in legs
            ],
            "query": {"fusion": "rrf"},
        }
    else:
        query = legs[0]
    async with client() as qdrant:
        with measure("qdrant_query"):
            response = await qdrant.post(
                f"/collections/{collection(workspace, owner)}/points/query",
                json={**query, "filter": filter_, "limit": limit},
            )
        if response.status_code == 404:
            return []
        response.raise_for_status()
    return [(UUID(point["id"]), point["score"]) for point in response.json()["result"]["points"]]
