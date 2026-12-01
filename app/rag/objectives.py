"""Bounded local evidence checks for research objectives."""
import re
from dataclasses import dataclass
from collections.abc import Sequence

from app.rag.providers import GroundedAnswer, Point, _clean_source, _grounded, _sentences
from app.retrieval.hybrid import query_terms, tokenize

_CUES = {
    "time": re.compile(r"\b(?:when|how soon|how long|by what date)\b", re.I),
    "amount": re.compile(r"\b(?:how many|how much|what (?:(?:is|was) the )?(?:(?:approved|maximum) )?(?:amount|budget|cost|limit|cap))\b", re.I),
    "approval": re.compile(r"\bwho\b.{0,45}\b(?:approve|approves|authorize|sign off)\b", re.I),
}
_ANSWERS = {
    "time": re.compile(
        r"\b(?:january|february|march|april|may|june|july|august|september|october|november|december)"
        r"\s+\d{1,2}\b|\b(?:within|after|before|every|first|last|next)\b.{0,24}"
        r"\b(?:hours?|days?|weeks?|months?|years?|business close|midnight)\b", re.I,
    ),
    "amount": re.compile(
        r"[$\u20ac\u00a3]\s*\d|\b\d[\d,.]*\s*(?:(?:paid|annual|leave|business|calendar)\s+){0,3}"
        r"(?:%|percent|days?|hours?|units?|dollars?)", re.I,
    ),
    "approval": re.compile(
        r"\b(?:approval|authorization) (?:from|by) [\w-]+|"
        r"\b(?:manager|director|supervisor|lead|hr|it) (?:must )?(?:approv\w*|authoriz\w*|sign.off)",
        re.I,
    ),
}
_EQUIVALENTS = {
    "laptop": "device", "notified": "report", "notify": "report", "reporting": "report",
    "missing": "lost", "goes": "", "funds": "budget", "funding": "budget",
    "joining": "employment", "foreign": "abroad", "country": "abroad",
    "eligible": "eligibility", "qualify": "eligibility",
    "remotely": "remote", "working": "work", "requires": "require",
    "approve": "approval", "approved": "approval", "approves": "approval",
}
_GENERIC = set("must should employee employees require before after how long soon wait what amount".split())


def _terms(text: str) -> set[str]:
    return {_EQUIVALENTS.get(word, word) for word in query_terms(text) - _GENERIC} - {""}


@dataclass(frozen=True)
class ResearchObjective:
    question: str
    kind: str

    def supports(self, text: str) -> bool:
        terms = _terms(self.question)
        evidence_terms = _terms(text)
        required = terms & {"abroad", "lost"}
        if self.kind == "time" and "eligibility" in terms:
            required |= terms & {"training", "budget"}
        if not required <= evidence_terms:
            return False
        overlap = terms & evidence_terms
        return len(overlap) >= min(2, len(terms)) and bool(overlap) and bool(_ANSWERS[self.kind].search(text))

    def rewrite(self) -> str:
        words = dict.fromkeys(_EQUIVALENTS.get(word, word) for word in tokenize(self.question))
        terms = _terms(self.question)
        hints = {"time": "within deadline", "amount": "amount limit", "approval": "approval required"}
        return " ".join([*(word for word in words if word in terms), hints[self.kind]])


def research_objective(question: str) -> ResearchObjective | None:
    return next((ResearchObjective(question, kind) for kind, cue in _CUES.items() if cue.search(question)), None)


def objective_answer(
    objective: ResearchObjective, retrieved: Sequence[dict],
) -> GroundedAnswer:
    candidates = []
    for number, item in enumerate(retrieved, 1):
        sentences = _sentences(_clean_source(str(item.get("content", ""))))
        for index, sentence in enumerate(sentences):
            quote = sentence
            if (index and objective.kind == "time" and "eligibility" in _terms(quote)
                    and not objective.supports(quote)):
                quote = f"{sentences[index - 1]} {sentence}"
            if objective.supports(quote):
                candidates.append((len(_terms(objective.question) & _terms(quote)), number, quote))
    if not candidates:
        return GroundedAnswer("I couldn't verify the requested information in the selected sources.", [])
    best = max(score for score, _, _ in candidates)
    matches = list(dict.fromkeys(
        (number, sentence) for score, number, sentence in candidates if score == best
    ))[:3]
    points = [Point(text=sentence, source=number, quote=sentence) for number, sentence in matches]
    text = points[0].text if len(points) == 1 else "\n".join(f"- {point.text}" for point in points)
    return _grounded(text, points, list(retrieved))
