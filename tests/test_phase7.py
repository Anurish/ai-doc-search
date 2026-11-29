import uuid

import pytest

from app.core.config import get_settings
from app.retrieval.qdrant import (
    collection_name,
    delete_document_points,
    dense_search,
    ensure_collection,
    upsert_points,
)


@pytest.mark.asyncio
async def test_qdrant_collection_and_payload_filter_round_trip() -> None:
    dimensions = 8
    name = collection_name(dimensions)
    organization_id = uuid.uuid4()
    workspace_id = uuid.uuid4()
    document_id = uuid.uuid4()
    chunk_id = uuid.uuid4()

    await ensure_collection(dimensions)
    await upsert_points(
        dimensions,
        [
            {
                "id": str(chunk_id),
                "vector": [1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
                "payload": {
                    "organization_id": str(organization_id),
                    "workspace_id": str(workspace_id),
                    "document_id": str(document_id),
                    "chunk_id": str(chunk_id),
                    "content": "tenant isolated content",
                    "page_number": 2,
                    "section_name": "Phase 7",
                },
            }
        ],
    )

    results = await dense_search(
        dimensions,
        [1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
        organization_id,
        workspace_id,
        limit=10,
    )

    assert name.startswith("documind-chunks-")
    assert results
    assert results[0]["payload"]["organization_id"] == str(organization_id)
    assert results[0]["payload"]["workspace_id"] == str(workspace_id)
    assert results[0]["payload"]["document_id"] == str(document_id)

    wrong_tenant = await dense_search(
        dimensions,
        [1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
        uuid.uuid4(),
        uuid.uuid4(),
        limit=10,
    )
    assert wrong_tenant == []

    await delete_document_points(
        dimensions,
        organization_id,
        workspace_id,
        document_id,
    )
    cleaned = await dense_search(
        dimensions,
        [1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
        organization_id,
        workspace_id,
        limit=10,
    )
    assert cleaned == []


@pytest.mark.asyncio
async def test_collection_creation_is_idempotent() -> None:
    dimensions = 8
    await ensure_collection(dimensions)
    await ensure_collection(dimensions)

    import httpx

    settings = get_settings()
    async with httpx.AsyncClient(
        base_url=settings.qdrant_endpoint,
        headers={"api-key": settings.qdrant_api_key},
        timeout=10,
    ) as client:
        response = await client.get(f"/collections/{collection_name(dimensions)}")
        assert response.status_code == 200
