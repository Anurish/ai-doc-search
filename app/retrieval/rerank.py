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
            dense_score = candidate.get("score")
            dense = float(dense_score) if isinstance(dense_score, (int, float)) else 0.0
            candidate["_rerank_score"] = 0.65 * dense + 0.35 * lexical
        candidates.sort(
            key=lambda candidate: (
                candidate["_rerank_score"],
                candidate.get("_rrf_score", 0.0),
            ),
            reverse=True,
        )
        return candidates[:limit]
