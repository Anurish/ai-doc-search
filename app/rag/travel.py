"""Retrieve and cite the individual rules in explicit travel-expense questions."""
import re
from collections.abc import Awaitable, Callable, Sequence
from pathlib import PurePath
from uuid import UUID

from app.models.documents import Document
from app.rag.providers import GroundedAnswer, Point, _clean_source, _grounded, _sentences
from app.retrieval.hybrid import query_terms

_MEAL = re.compile(r"\bmeals?\b", re.I)
_DAILY = re.compile(r"\b(?:daily|per day|each day|a day)\b", re.I)
_CAP = re.compile(r"\b(?:caps?|limits?|maximum|up to)\b", re.I)
_RECEIPT = re.compile(r"\bitemi[sz]ed receipts?\b", re.I)
_MONEY = re.compile(r"\$\s*\d[\d,]*(?:\.\d{2})?")
_COMPARISON = re.compile(r"^\s*compare\b.*?\b(?:in|between)\s+(.+?)\s+and\s+(.+?)[?.!]*\s*$", re.I)


async def travel_rules(
    question: str,
    documents: Sequence[Document],
    search: Callable[[str, str, list[UUID]], Awaitable[list]],
) -> GroundedAnswer | None:
    if not all(pattern.search(question) for pattern in (_MEAL, _DAILY, _CAP)):
        return None

    both_rules = _RECEIPT.search(question) and re.search(r"\band\b", question, re.I)
    if both_rules:
        ids = [document.id for document in documents]
        parts = [
            ("Daily meal cap", "meals reimbursed per day", ids, (_MEAL, _DAILY, _CAP)),
            ("Itemized receipt threshold", "itemized receipt expense", ids, (_RECEIPT,)),
        ]
    elif match := _COMPARISON.match(question):
        parts = []
        for label in match.groups():
            terms = query_terms(label)
            matches = [
                document for document in documents
                if terms and terms <= query_terms(PurePath(document.original_filename).stem)
            ]
            if len(matches) != 1:
                return None
            document = matches[0]
            parts.append((
                document.original_filename, "meals reimbursed per day", [document.id],
                (_MEAL, _DAILY, _CAP),
            ))
        if parts[0][2] == parts[1][2]:
            return None
    else:
        return None

    lines = []
    points = []
    sources: list[dict] = []
    for label, query, ids, patterns in parts:
        candidates = {}
        for passage in await search(query, "basic", ids):
            for sentence in _sentences(_clean_source(str(passage["content"]))):
                amounts = _MONEY.findall(sentence)
                if len(amounts) == 1 and all(pattern.search(sentence) for pattern in patterns):
                    candidates.setdefault(amounts[0].replace(" ", ""), (passage, sentence))
        if len(candidates) != 1:
            reason = "I found conflicting amounts." if candidates else "I couldn't verify an amount."
            lines.append(f"- {label} - {reason}")
            continue
        passage, quote = next(iter(candidates.values()))
        if passage not in sources:
            sources.append(passage)
        points.append(Point(text=quote, quote=quote, source=sources.index(passage) + 1))
        lines.append(f"- {label} - {quote}")

    return _grounded("\n".join(lines), points, sources)
