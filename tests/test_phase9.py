from uuid import uuid4

import pytest

from app.retrieval.hybrid import (
    lexical_score,
    metadata_matches,
    reciprocal_rank_fusion,
    sparse_rank,
)
from app.retrieval.rerank import Reranker


def result(chunk_id: str, content: str, document_id: str, page: int = 1) -> dict:
    organization_id = "11111111-1111-1111-1111-111111111111"
    workspace_id = "22222222-2222-2222-2222-222222222222"
    return {
        "id": chunk_id,
        "payload": {
            "chunk_id": chunk_id,
            "document_id": document_id,
            "organization_id": organization_id,
            "workspace_id": workspace_id,
            "content": content,
            "page_number": page,
        },
    }


def test_sparse_lexical_ranking_prefers_exact_terms() -> None:
    document_id = str(uuid4())
    candidates = [
        result("a", "General introduction to accounting", document_id),
        result("b", "Acme revenue increased in the quarterly report", document_id),
    ]

    ranked = sparse_rank("quarterly revenue", candidates, 10)

    assert ranked[0]["id"] == "b"
    assert lexical_score("revenue", "Acme revenue") > 0


def test_reciprocal_rank_fusion_merges_duplicate_hits() -> None:
    document_id = str(uuid4())
    first = result("a", "alpha", document_id)
    second = result("b", "beta", document_id)

    fused = reciprocal_rank_fusion(
        [[first, second], [second, first]],
        limit=10,
    )

    assert len(fused) == 2
    assert "_rrf_score" in fused[0]
    assert fused[0]["payload"]["chunk_id"] in {"a", "b"}


def test_metadata_filter_enforces_tenant_document_and_page() -> None:
    organization_id = uuid4()
    workspace_id = uuid4()
    document_id = uuid4()
    payload = {
        "organization_id": str(organization_id),
        "workspace_id": str(workspace_id),
        "document_id": str(document_id),
        "page_number": 4,
    }

    assert metadata_matches(payload, organization_id, workspace_id, [document_id], [4])
    assert not metadata_matches(payload, organization_id, workspace_id, [uuid4()], [4])
    assert not metadata_matches(payload, organization_id, workspace_id, [document_id], [5])
    assert not metadata_matches(
        payload,
        uuid4(),
        workspace_id,
        [document_id],
        [4],
    )


@pytest.mark.asyncio
async def test_reranker_limits_results_and_adds_score() -> None:
    document_id = str(uuid4())
    candidates = reciprocal_rank_fusion(
        [
            [result("a", "quarterly revenue", document_id),
             result("b", "unrelated text", document_id)]
        ],
        limit=10,
    )

    reranked = await Reranker().rerank("quarterly revenue", candidates, 1)

    assert len(reranked) == 1
    assert reranked[0]["id"] == "a"
    assert "_rerank_score" in reranked[0]
