import re
from collections import Counter
from typing import Any
from uuid import UUID


_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "can", "could", "did", "do",
    "does", "for", "from", "give", "how", "i", "in", "is", "it", "me", "of",
    "on", "or", "please", "tell", "the", "to", "was", "were", "what", "when",
    "where", "which", "who", "why", "will", "with", "you",
    "about", "according", "any", "based", "document", "documents", "few", "file",
    "files", "hey", "hi", "its", "just", "key", "my", "only", "our", "pdf",
    "points", "read", "section", "show", "summarize", "summarise", "summary",
    "that", "their", "these", "this", "those", "us", "your",
}

_FORMS = {
    "acknowledgement": "acknowledgment", "built": "build",
    "expires": "expire", "expired": "expire", "expiration": "expire", "expiry": "expire",
}
_CARRYOVER = re.compile(r"\b(?:carry|carried)[\s\-\u2010-\u2015]+over\b", re.I)


def tokenize(text: str) -> list[str]:
    return [
        _FORMS.get(word, word)
        for word in re.findall(r"[^\W_]+", _CARRYOVER.sub("carryover", text).casefold())
    ]


def query_terms(text: str) -> set[str]:
    return set(tokenize(text)) - _STOPWORDS


def lexical_score(query: str, content: str) -> float:
    keywords = query_terms(query)
    if not keywords:
        return 0.0
    terms = tokenize(content)
    frequencies = Counter(terms)
    length = len(terms)
    if length == 0:
        return 0.0
    score = 0.0
    for term in keywords:
        frequency = frequencies.get(term, 0)
        if frequency:
            score += (frequency * 2.2) / (frequency + 1.2 * (0.25 + 0.75 * length / 100))
    return score


def reciprocal_rank_fusion(
    ranked_lists: list[list[dict[str, Any]]],
    limit: int,
    constant: int = 60,
) -> list[dict[str, Any]]:
    fused: dict[str, dict[str, Any]] = {}
    scores: dict[str, float] = {}

    for ranked in ranked_lists:
        seen = set()
        for rank, result in enumerate(ranked, start=1):
            identifier = str(result["payload"].get("chunk_id") or result["id"])
            if identifier in seen:
                continue
            seen.add(identifier)
            scores[identifier] = scores.get(identifier, 0.0) + 1.0 / (constant + rank)
            if identifier not in fused:
                fused[identifier] = dict(result)

    return [
        {**fused[identifier], "_rrf_score": scores[identifier]}
        for identifier in sorted(scores, key=scores.get, reverse=True)[:limit]
    ]


def sparse_rank(
    query: str,
    candidates: list[dict[str, Any]],
    limit: int,
) -> list[dict[str, Any]]:
    scored = []
    for candidate in candidates:
        payload = candidate.get("payload", candidate)
        content = str(payload.get("content", ""))
        score = lexical_score(query, content)
        if score > 0:
            scored.append(
                {
                    **candidate,
                    "_sparse_score": score,
                    "payload": payload,
                }
            )
    scored.sort(key=lambda item: item["_sparse_score"], reverse=True)
    return scored[:limit]


def metadata_matches(
    payload: dict[str, Any],
    organization_id: UUID,
    workspace_id: UUID,
    document_ids: list[UUID],
    page_numbers: list[int] | None,
) -> bool:
    if payload.get("organization_id") != str(organization_id):
        return False
    if payload.get("workspace_id") != str(workspace_id):
        return False
    if document_ids and payload.get("document_id") not in {
        str(document_id) for document_id in document_ids
    }:
        return False
    if page_numbers and payload.get("page_number") not in page_numbers:
        return False
    return True
