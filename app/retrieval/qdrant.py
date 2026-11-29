from hashlib import sha256
from typing import Any
from uuid import UUID

import httpx

from app.core.config import get_settings


def collection_name(dimensions: int, model: str | None = None) -> str:
    suffix = f"-{sha256(model.encode()).hexdigest()[:16]}" if model else ""
    return f"documind-chunks-{dimensions}{suffix}"


async def ensure_collection(dimensions: int, model: str | None = None) -> None:
    settings = get_settings()
    name = collection_name(dimensions, model)
    async with httpx.AsyncClient(
        base_url=settings.qdrant_endpoint,
        headers={"api-key": settings.qdrant_api_key},
        timeout=30.0,
    ) as client:
        response = await client.get(f"/collections/{name}")
        if response.status_code == 404:
            response = await client.put(
                f"/collections/{name}",
                json={
                    "vectors": {
                        "size": dimensions,
                        "distance": "Cosine",
                    }
                },
            )
        elif not response.is_success:
            raise RuntimeError(f"Qdrant collection check failed: {response.text}")
        else:
            return
        if not response.is_success:
            # Another indexer may have created the collection since the initial GET.
            check = await client.get(f"/collections/{name}")
            if not check.is_success:
                raise RuntimeError("Qdrant collection creation failed")


async def upsert_points(
    dimensions: int,
    points: list[dict[str, Any]],
    model: str | None = None,
) -> None:
    if not points:
        return
    await ensure_collection(dimensions, model)
    settings = get_settings()
    async with httpx.AsyncClient(
        base_url=settings.qdrant_endpoint,
        headers={"api-key": settings.qdrant_api_key},
        timeout=30.0,
    ) as client:
        response = await client.put(
            f"/collections/{collection_name(dimensions, model)}/points",
            params={"wait": "true"},
            json={"points": points},
        )
        if not response.is_success:
            raise RuntimeError(f"Qdrant upsert failed: {response.text}")


async def delete_document_points(
    dimensions: int,
    organization_id: UUID,
    workspace_id: UUID,
    document_id: UUID,
    model: str | None = None,
) -> None:
    settings = get_settings()
    async with httpx.AsyncClient(
        base_url=settings.qdrant_endpoint,
        headers={"api-key": settings.qdrant_api_key},
        timeout=30.0,
    ) as client:
        response = await client.post(
            f"/collections/{collection_name(dimensions, model)}/points/delete",
            params={"wait": "true"},
            json={
                "filter": {
                    "must": [
                        {"key": "organization_id", "match": {"value": str(organization_id)}},
                        {"key": "workspace_id", "match": {"value": str(workspace_id)}},
                        {"key": "document_id", "match": {"value": str(document_id)}},
                    ]
                }
            },
        )
        if response.status_code != 404 and not response.is_success:
            raise RuntimeError("Qdrant delete failed")


async def dense_search(
    dimensions: int,
    vector: list[float],
    organization_id: UUID,
    workspace_id: UUID,
    limit: int = 10,
    document_ids: list[UUID] | None = None,
    page_numbers: list[int] | None = None,
    *,
    model: str | None = None,
) -> list[dict[str, Any]]:
    settings = get_settings()
    must = [
        {"key": "organization_id", "match": {"value": str(organization_id)}},
        {"key": "workspace_id", "match": {"value": str(workspace_id)}},
    ]
    if document_ids:
        must.append(
            {
                "key": "document_id",
                "match": {"any": [str(document_id) for document_id in document_ids]},
            }
        )

    if page_numbers:
        must.append({"key": "page_number", "match": {"any": page_numbers}})

    async with httpx.AsyncClient(
        base_url=settings.qdrant_endpoint,
        headers={"api-key": settings.qdrant_api_key},
        timeout=30.0,
    ) as client:
        response = await client.post(
            f"/collections/{collection_name(dimensions, model)}/points/search",
            json={
                "vector": vector,
                "limit": limit,
                "with_payload": True,
                "filter": {"must": must},
            },
        )
        if response.status_code == 404:
            return []
        if not response.is_success:
            raise RuntimeError("Qdrant search failed")
        try:
            payload = response.json()
        except ValueError as exc:
            raise RuntimeError("Qdrant returned invalid search results") from exc
        results = payload.get("result") if isinstance(payload, dict) else None
        if not isinstance(results, list):
            raise RuntimeError("Qdrant returned invalid search results")
        return [
            result
            for result in results
            if isinstance(result, dict)
            and isinstance(result.get("score"), (int, float))
            and 0.20 <= result["score"] <= 1.00001
        ]
