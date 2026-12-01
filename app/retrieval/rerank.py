from typing import Any

from app.retrieval.hybrid import tokenize
from app.retrieval.relevance import relevance_score


class Reranker:
    async def rerank(
        self,
        query: str,
        candidates: list[dict[str, Any]],
        limit: int,
    ) -> list[dict[str, Any]]:
        query_phrase = ' '.join(tokenize(query))
        for candidate in candidates:
            payload = candidate.get("payload", candidate)
            content = str(payload.get("content", ""))
            lexical = relevance_score(query, content)
            dense = min(1.0, max(0.0, float(candidate.get("score", 0.0))))
            phrase = bool(query_phrase and query_phrase in " ".join(tokenize(content)))
            candidate["_rerank_score"] = 0.65 * lexical + 0.35 * dense + 0.05 * phrase
        candidates.sort(
            key=lambda candidate: (
                candidate["_rerank_score"],
                candidate.get("_rrf_score", 0.0),
            ),
            reverse=True,
        )
        return candidates[:limit]
