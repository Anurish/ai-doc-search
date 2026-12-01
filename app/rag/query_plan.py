"""Conservative query planning for explicit follow-ups and compound questions."""
import re

from app.retrieval.hybrid import query_terms, tokenize

_INTERROGATIVE = r"(?:what|which|when|where|who|why|how|does|do|is|are|can|must)"
_SPLIT = re.compile(rf"(?:[?;]\s*|\s+(?:and|also)\s+)(?={_INTERROGATIVE}\b)", re.I)
_FOLLOWUP = re.compile(
    r"^(?:and\b|what about\b|how about\b)|\b(?:it|they|that (?:one|policy|project)|those)\b", re.I
)


def is_followup(question: str) -> bool:
    return bool(_FOLLOWUP.search(question))


def standalone_query(question: str, previous: str | None) -> str:
    if not previous or not is_followup(question):
        return question
    return f"{question}\nPrevious question for context: {previous[:300]}"


_SCENARIO_ACTIONS = re.compile(
    r"\b(?:i|we)\s+(?:want|plan|intend|need|hope)\s+to\s+((?:[^.!?;]|\.(?=\d))+)", re.I,
)
_DELIVERABLE = re.compile(r"\b(?:action plan|eligibility|approvals?|requirements?|costs?|expenses?|reimbursements?)\b", re.I)
_SCENARIO_SEPARATOR = re.compile(
    r"(?:(?<!\d),|,(?!\d))\s*|\s+and\s+(?=(?:apply|buy|claim|enroll|join|move|pay|purchase|register|request|take|travel|use|work)\b)",
    re.I,
)
_SCENARIO_AMOUNT = re.compile(r"(?:[$\u20ac\u00a3]\s*\d[\d,]*(?:\.\d+)?|\b\d[\d,]*(?:\.\d+)?\s+(?:business |calendar )?(?:days?|weeks?|months?|years?)\b)", re.I)


def scenario_actions(question: str) -> tuple[tuple[str, str], ...]:
    """Return the retrieval objective and its original user-supplied action."""
    match = _SCENARIO_ACTIONS.search(question)
    if not match or not _DELIVERABLE.search(question[match.end():]):
        return ()
    parts = [
        (" ".join(_SCENARIO_AMOUNT.sub("", part).strip(" ,").split()), part.strip(" ,"))
        for part in _SCENARIO_SEPARATOR.split(match[1]) if part.strip(" ,")
    ]
    return tuple(parts) if 2 <= len(parts) <= 4 and all(len(query_terms(part)) >= 2 for part, _ in parts) else ()


_ELIGIBILITY_THRESHOLD = re.compile(
    r"\b(?:eligible|eligibility)\b.{0,25}\bafter\s+(\d+)\s+(?:calendar\s+)?days?\b", re.I,
)
_STATED_TENURE = re.compile(r"\bjoined\b[^.!?;\n]{0,45}?\b(\d+)\s+(?:calendar\s+)?days?\s+ago\b", re.I)


def eligibility_wait(question: str, quote: str) -> tuple[int, int, int] | None:
    tenure = _STATED_TENURE.search(question)
    thresholds = {int(match[1]) for match in _ELIGIBILITY_THRESHOLD.finditer(quote)}
    if not tenure or len(thresholds) != 1:
        return None
    threshold = next(iter(thresholds))
    elapsed = int(tenure[1])
    return elapsed, threshold, max(threshold - elapsed, 0)


def scenario_objectives(question: str) -> tuple[str, ...]:
    return tuple(objective for objective, _ in scenario_actions(question))


def question_parts(question: str) -> tuple[str, ...]:
    parts = tuple(dict.fromkeys(piece.strip(" ?;") for piece in _SPLIT.split(question.strip())))
    return parts if 2 <= len(parts) <= 4 and all(query_terms(part) for part in parts) else ()



def corrective_query(question: str) -> str:
    terms = query_terms(question)
    return " ".join(dict.fromkeys(word for word in tokenize(question) if word in terms)) or question
