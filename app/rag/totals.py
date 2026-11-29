"""Resolve explicit two-part dollar totals from independently retrieved evidence."""
import re
from decimal import Decimal

from app.rag.providers import GroundedAnswer, Point, _clean_source, _grounded, _sentences
from app.retrieval.hybrid import query_terms, tokenize

_TOTAL = re.compile(
    r"^(?:how much\b.{0,110}?\bfor\s+(?P<after>.+?)\s+in total\b"
    r"|what is the (?:combined|total) (?:amount|limit|allowance) for\s+(?P<before>[^?,]+))",
    re.I,
)
_AMOUNT = re.compile(r"(?<![\w$])(?:USD\s*|\$\s*)((?:\d{1,3}(?:,\d{3})+|\d{1,12})(?:\.\d{1,2})?)(?!\d|[.,]\d)")
_LIMIT = re.compile(r"\b(?:up to|maximum|limit|allowance|budget|reimburs\w*|receive\w*|cover\w*)\b", re.I)
_OTHER_CURRENCY = re.compile(r"\b(?:CAD|AUD|NZD|SGD|HKD)\b|(?:CA|AU|NZ|SG|HK)\$", re.I)
_NEGATION = re.compile(r"\b(?:cannot|never|not|ineligible|excluded|exclude\w*)\b", re.I)


def total_parts(question: str) -> tuple[str, str] | None:
    match = _TOTAL.match(" ".join(question.strip().split()))
    if not match:
        return None
    parts = re.split(r"\s+and\s+", match["after"] or match["before"], flags=re.I)
    if len(parts) != 2 or any(not query_terms(part) or len(part) > 100 for part in parts):
        return None
    return parts[0], parts[1]


def _money(value: Decimal) -> str:
    return f"${value:,.0f}" if value == value.to_integral_value() else f"${value:,.2f}"


def answer_total(
    parts: tuple[str, str], retrieved: tuple[list[dict], list[dict]],
) -> GroundedAnswer:
    sources: list[dict] = []
    source_ids = {}
    points: list[Point] = []
    values = []
    lines = []
    for part, passages in zip(parts, retrieved, strict=True):
        terms = query_terms(part)
        candidates = {}
        for passage in passages:
            for sentence in _sentences(_clean_source(str(passage["content"]))):
                amounts = _AMOUNT.findall(sentence)
                if (
                    len(amounts) == 1 and terms <= set(tokenize(sentence))
                    and _LIMIT.search(sentence) and not _OTHER_CURRENCY.search(sentence)
                    and not _NEGATION.search(sentence)
                ):
                    amount = Decimal(amounts[0].replace(",", ""))
                    candidates.setdefault(amount, (passage, sentence))
        if len(candidates) != 1:
            reason = "found conflicting amounts for" if candidates else "could not verify a limit for"
            lines.append(f"- I {reason} {part}.")
            continue
        value, (passage, quote) = next(iter(candidates.items()))
        if any(point.quote == quote for point in points):
            lines.append(f"- I could not verify a separate amount for {part}.")
            continue
        values.append(value)
        key = passage["chunk_id"]
        if key not in source_ids:
            sources.append(passage)
            source_ids[key] = len(sources)
        points.append(Point(text=quote, source=source_ids[key], quote=quote))
        lines.append(f"- {quote}")

    if len(values) == len(parts):
        first, second = values
        title = f"Combined amount: {_money(first)} + {_money(second)} = {_money(first + second)}."
    else:
        title = "I could not verify the full combined amount."
    return _grounded(title + "\n\n" + "\n".join(lines), points, sources)
