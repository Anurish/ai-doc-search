import re
from typing import Iterable


def tokenize(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def retrieval_metrics(expected_ids: Iterable[str], retrieved_ids: Iterable[str]) -> dict:
    expected = set(expected_ids)
    retrieved = set(retrieved_ids)
    relevant_retrieved = expected & retrieved
    precision = len(relevant_retrieved) / len(retrieved) if retrieved else 0.0
    recall = len(relevant_retrieved) / len(expected) if expected else 0.0
    f1 = (
        2 * precision * recall / (precision + recall)
        if precision + recall
        else 0.0
    )
    return {
        "precision": round(precision, 6),
        "recall": round(recall, 6),
        "f1": round(f1, 6),
        "expected_count": len(expected),
        "retrieved_count": len(retrieved),
    }


def answer_evidence_coverage(answer: str, evidence: Iterable[str]) -> float:
    answer_terms = tokenize(answer)
    evidence_terms = set().union(*(tokenize(item) for item in evidence)) if evidence else set()
    if not answer_terms:
        return 0.0
    return round(len(answer_terms & evidence_terms) / len(answer_terms), 6)
