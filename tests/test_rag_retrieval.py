import json
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest

from app.chunking.chunker import chunk_text
from app.retrieval import qdrant, service
from app.retrieval.relevance import relevance_score, validate_relevant_chunks


def test_chunking_preserves_sentence_boundaries() -> None:
    chunks = chunk_text(
        "The contract begins on January 1. The annual fee is 125 dollars.",
        3,
        "Terms",
        40,
        8,
    )

    assert chunks
    assert all(chunks_item.page_number == 3 for chunks_item in chunks)
    assert "The contract begins" in chunks[0].content


def test_pdf_paragraph_chunks_keep_complete_words_and_bounded_overlap() -> None:
    text = "Managed documentation for Acme Research and led quarterly reporting. Improved contracts."
    chunks = chunk_text(text, 2, "Experience", 28, 9)

    words = text.split()
    extracted = [word for chunk in chunks for word in chunk.content.split()]
    assert set(extracted) == set(words)
    assert all(len(chunk.content) <= 28 for chunk in chunks)
    assert any(chunks[i].content.split()[-1] == chunks[i + 1].content.split()[0]
               for i in range(len(chunks) - 1))


def test_relevance_validation_rejects_unrelated_chunks() -> None:
    evidence = [
        {"content": "Acme revenue was 125 dollars in 2024.", "_rerank_score": 0.8},
        {"content": "The office cafeteria serves vegetarian lunch.", "_rerank_score": 0.05},
    ]

    relevant = validate_relevant_chunks("What was Acme revenue?", evidence)

    assert len(relevant) == 1
    assert "125 dollars" in relevant[0]["content"]
    assert relevance_score("What was Acme revenue?", "The office cafeteria") < 0.20


def test_chunking_bounds_a_long_unit_after_a_short_one_and_keeps_line_breaks() -> None:
    long_line = "abcdefghijklmnopqrstuvwxyz"
    chunks = chunk_text(f"Start.\n{long_line}\nFinish.", 3, "Terms", 10, 3)
    assert all(0 < len(chunk.content) <= 10 for chunk in chunks)
    assert [chunk.content for chunk in chunks[1:4]] == [
        "abcdefghij", "hijklmnopq", "opqrstuvwx",
    ]

    text = "First sentence. Second sentence.\nAcknowledgment number:\n1234567890"
    assert chunk_text(text, 3, "Terms", 100, 0)[0].content == text


@pytest.mark.parametrize("unavailable", ["embeddings", "qdrant"])
async def test_search_uses_keyword_results_when_dense_retrieval_fails(
    monkeypatch, unavailable,
) -> None:
    from app.core.config import get_settings
    monkeypatch.setattr(get_settings(), "embedding_model", "test")

    async def fail(*args, **kwargs):
        raise httpx.ConnectError("service unavailable")

    embedding = AsyncMock(return_value=[[1.0]])
    monkeypatch.setattr(
        service.LocalEmbeddingProvider, "embed", fail if unavailable == "embeddings" else embedding
    )
    monkeypatch.setattr(service, "dense_search", fail)
    document_id = uuid4()
    rows = [
        SimpleNamespace(
            id=uuid4(), document_id=document_id, original_filename="budget.csv",
            content=content, page_number=2, section_name=None, embedding_model=None,
        )
        for content in ("The office was renovated.", "Budget: 125 dollars.")
    ]
    session = SimpleNamespace(execute=AsyncMock(return_value=rows))

    results = await service.search_workspace_chunks(
        session, "What was the budget?", uuid4(), uuid4(), 1, [document_id], [2]
    )

    assert [result["content"] for result in results] == ["Budget: 125 dollars."]
    sql = session.execute.call_args.args[0]
    params = sql.compile().params
    assert [document_id] in params.values()
    assert [2] in params.values()


async def test_dense_search_uses_live_chunks_and_discards_stale_points(monkeypatch) -> None:
    organization_id, workspace_id, document_id, chunk_id = (uuid4() for _ in range(4))
    from app.core.config import get_settings
    monkeypatch.setattr(get_settings(), "embedding_model", "test")
    model = service.LocalEmbeddingProvider().model

    def point(identifier, score, **metadata):
        return {
            "id": str(identifier),
            "score": score,
            "payload": {
                "document_id": str(document_id),
                "organization_id": str(organization_id),
                "workspace_id": str(workspace_id),
                "page_number": 2,
                "content": "Stale Qdrant text",
                **metadata,
            },
        }

    dense = AsyncMock(return_value=[
        point(uuid4(), 0.99),
        point(chunk_id, 0.98, workspace_id=str(uuid4())),
        point(chunk_id, 0.97, page_number=1),
        point(chunk_id, 0.80),
    ])
    monkeypatch.setattr(service.LocalEmbeddingProvider, "embed", AsyncMock(return_value=[[1.0]]))
    monkeypatch.setattr(service, "dense_search", dense)
    row = SimpleNamespace(
        id=chunk_id, document_id=document_id, original_filename="office.pdf",
        content="The lease runs through December.", page_number=2, section_name="Terms",
        embedding_model=model,
    )
    session = SimpleNamespace(execute=AsyncMock(return_value=[row]))
    results = await service.search_workspace_chunks(
        session, "When does the rental agreement end?", organization_id, workspace_id, 5,
        [document_id], [2],
    )

    assert [(item["chunk_id"], item["content"]) for item in results] == [
        (str(chunk_id), row.content)
    ]
    assert results[0]["document_name"] == "office.pdf"
    assert dense.call_args.args[-2:] == ([document_id], [2])


def test_relevance_checks_actual_similarity_and_ignores_blank_text() -> None:
    evidence = [
        {"content": "The lease runs through December.", "_dense_score": 0.8},
        {"content": "The office was renovated.", "_rerank_score": 0.9},
        {"content": " ", "_dense_score": 0.9},
    ]
    assert validate_relevant_chunks("When does the agreement end?", evidence) == evidence[:1]


async def test_qdrant_filters_document_and_page_before_limiting_hits(monkeypatch) -> None:
    organization_id, workspace_id, document_id = (uuid4() for _ in range(3))

    def respond(request):
        assert request.method == "POST"
        assert request.url.path == "/collections/documind-chunks-1/points/search"
        body = json.loads(request.content)
        assert body["limit"] == 5
        assert body["filter"]["must"] == [
            {"key": "organization_id", "match": {"value": str(organization_id)}},
            {"key": "workspace_id", "match": {"value": str(workspace_id)}},
            {"key": "document_id", "match": {"any": [str(document_id)]}},
            {"key": "page_number", "match": {"any": [2, 3]}},
        ]
        return httpx.Response(200, json={"result": [{"id": "selected", "score": 0.8}]})

    client = httpx.AsyncClient
    transport = httpx.MockTransport(respond)
    monkeypatch.setattr(qdrant.httpx, "AsyncClient", lambda **options: client(
        transport=transport, **options
    ))

    hits = await qdrant.dense_search(1, [1.0], organization_id, workspace_id, 5, [document_id], [2, 3])
    assert [hit["id"] for hit in hits] == ["selected"]
