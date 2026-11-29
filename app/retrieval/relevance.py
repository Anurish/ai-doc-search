from typing import Any

from app.retrieval.hybrid import query_terms, tokenize


def relevance_score(query: str, content: str) -> float:
    keywords = query_terms(query)
    if not keywords:
        return 0.0
    return len(keywords.intersection(tokenize(content))) / len(keywords)


def validate_relevant_chunks(
    query: str,
    evidence: list[dict[str, Any]],
    threshold: float = 0.35,
    dense_threshold: float = 0.55,
) -> list[dict[str, Any]]:
    relevant = []
    if not query_terms(query):
        return relevant
    for item in evidence:
        content = item.get("content")
        if not isinstance(content, str) or not content.strip():
            continue
        lexical = relevance_score(query, content)
        dense_score = item.get("_dense_score")
        if lexical >= threshold or (
            isinstance(dense_score, (int, float)) and dense_score >= dense_threshold
        ):
            relevant.append(item)
    return relevant
