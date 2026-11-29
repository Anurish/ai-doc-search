from typing import Any

from app.retrieval.relevance import relevance_score


class Reranker:
    async def rerank(
        self,
        query: str,
        candidates: list[dict[str, Any]],
        limit: int,
    ) -> list[dict[str, Any]]:
        for candidate in candidates:
            payload = candidate.get("payload", candidate)
            lexical = relevance_score(query, str(payload.get("content", "")))
            candidate["_rerank_score"] = candidate.get("_rrf_score", lexical)
        candidates.sort(
            key=lambda candidate: (
                candidate["_rerank_score"],
                candidate.get("_rrf_score", 0.0),
            ),
            reverse=True,
        )
        return candidates[:limit]
