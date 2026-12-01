import re
from dataclasses import dataclass
from itertools import zip_longest

from pydantic import BaseModel, Field

from app.retrieval.hybrid import query_terms, tokenize
from app.retrieval.sections import SECTION_HEADINGS, requested_headings, section_chunks

_EMAIL = re.compile(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b")
_URL = re.compile(r"\b(?:https?://|www\.)\S+", re.IGNORECASE)
_PHONE = re.compile(
    r"(?<!\w)(?:\+\d(?:[ \t().-]?\d){9,14}|"
    r"(?:\(\d{3}\)|\d{3})[ .-]\d{3}[ .-]\d{4})(?!\w)"
)
_ROLE = re.compile(
    r"\b(?:developer|engineer|consultant|analyst|designer|architect|specialist|manager)\b",
    re.IGNORECASE,
)
_ACTION = re.compile(
    r"\b(?:built|created|customized|designed|developed|implemented|integrated|"
    r"led|maintained|managed|optimized|delivered|collaborated|improved)\b",
    re.IGNORECASE,
)
_ACKNOWLEDGMENT_NUMBER = re.compile(
    r"\backnowledg(?:e)?ment\s+(?:number|no\.?)(?![a-z])",
    re.IGNORECASE,
)
_ACKNOWLEDGMENT_VALUE = re.compile(r"^\s*[:#=-]?\s*(\d(?:[ \t-]?\d){5,})")
_ACKNOWLEDGMENT_VALUE_LINE = re.compile(r"\s*[:#=-]?\s*(\d(?:[ \t-]?\d){5,})\s*")
_ANSWER_SENTENCE = re.compile(r"(?<=[.!?])\s+")
_DANGLING = re.compile(r"(?:[,;:]|\b(?:if|or|and|of|with|in|the|at|to|is|was|for))$", re.I)
_NUMBER = re.compile(r"(?<!\w)[−-]?\d+(?:[.,]\d+)*")
_NO_ANSWER = "I couldn't identify an answer to that question in the retrieved evidence."
_NO_POINTS = "I couldn't identify any relevant points in the retrieved evidence."
_SECTION_HEADINGS = SECTION_HEADINGS


@dataclass
class GroundedAnswer:
    text: str
    sources: list[dict[str, object]]


class Point(BaseModel):
    text: str = Field(min_length=1, max_length=600)
    source: int = Field(ge=1)
    quote: str = Field(min_length=1, max_length=800)


def _grounded(
    text: str, points: list[Point], evidence: list[dict[str, object]]
) -> GroundedAnswer:
    excerpts: dict[int, list[str]] = {}
    for point in points:
        quotations = excerpts.setdefault(point.source, [])
        if point.quote not in quotations:
            quotations.append(point.quote)
    sources = [
        {**evidence[number - 1], "excerpt": "\n…\n".join(quotes)}
        for number, quotes in excerpts.items()
    ]
    return GroundedAnswer(text, sources)


def _acknowledgment_number_answer(
    evidence: list[dict[str, object]],
    question: str,
) -> GroundedAnswer | None:
    if _ACKNOWLEDGMENT_NUMBER.search(question) is None:
        return None

    points = []
    for number, item in enumerate(evidence, start=1):
        lines = str(item.get("content", "")).splitlines()
        for index, line in enumerate(lines):
            field = _ACKNOWLEDGMENT_NUMBER.search(line)
            if field is None:
                continue

            suffix = line[field.end() :]
            value = _ACKNOWLEDGMENT_VALUE.match(suffix)
            excerpt = line.strip()
            if value is None and not suffix.strip(" :#=-\t") and index + 1 < len(lines):
                value = _ACKNOWLEDGMENT_VALUE_LINE.fullmatch(lines[index + 1])
                excerpt += "\n" + lines[index + 1].strip()
            if value is not None and len(value.group(1)) <= 80:
                points.append(Point(
                    text=re.sub(r"\D", "", value.group(1)), source=number,
                    quote=excerpt[excerpt.index(field.group()):][:800],
                ))

    unique_values = list(dict.fromkeys(point.text for point in points))
    if not unique_values:
        return GroundedAnswer("I couldn't find an acknowledgment number in the retrieved evidence.", [])
    if len(unique_values) > 1:
        return _grounded(
            "I found multiple acknowledgment numbers in the retrieved evidence. "
            "Please specify the relevant page.", points, evidence,
        )
    return _grounded(f"Acknowledgment number: {unique_values[0]}", points[:1], evidence)


def _sentences(lines: list[str]) -> list[str]:
    # PDF extraction often inserts a line break inside a sentence or after a field label.
    joined: list[str] = []
    for line in lines:
        if joined and _DANGLING.search(joined[-1]) and len(joined[-1]) + len(line) < 500:
            joined[-1] += " " + line
        else:
            joined.append(line)
    return [
        sentence for line in joined for sentence in _ANSWER_SENTENCE.split(line)
        if 3 <= len(sentence) <= 500 and not _DANGLING.search(sentence)
        and sentence.casefold().rstrip(":") not in _SECTION_HEADINGS
    ]


def _answer_from_evidence(evidence: list[dict[str, object]], question: str) -> GroundedAnswer:
    question = re.sub(r"\bpage\s+\d+\b", "", question, flags=re.I)
    keywords = query_terms(question)
    required_numbers = set(_NUMBER.findall(question))
    candidates = []
    for number, item in enumerate(evidence, start=1):
        lines = _clean_source(str(item.get("content", "")))
        for sentence in _sentences(lines):
            matches = keywords.intersection(tokenize(sentence))
            if not matches or len(matches) < min(2, len(keywords)) or 2 * len(matches) < len(keywords):
                continue
            if not required_numbers.issubset(_NUMBER.findall(sentence)):
                continue
            point = Point(text=sentence, quote=sentence, source=number)
            candidates.append(((len(matches), -number), point))
    if not candidates:
        return GroundedAnswer(_NO_ANSWER, [])
    candidates.sort(key=lambda candidate: candidate[0], reverse=True)
    score, point = candidates[0]
    figures = set(_NUMBER.findall(point.text)) - required_numbers
    alternatives = [point]
    for other_score, alternative in candidates[1:]:
        numbers = set(_NUMBER.findall(alternative.text)) - required_numbers
        if other_score[0] != score[0] or not numbers or not figures or len(alternatives) == 3:
            continue
        if numbers.isdisjoint(figures):
            alternatives.append(alternative)
            figures.update(numbers)
    if len(alternatives) > 1:
        text = "\n".join("- " + alternative.text for alternative in alternatives)
        return _grounded(text, alternatives, evidence)
    return _grounded(point.text, [point], evidence)


def _clean_source(content: str) -> list[str]:
    content = _EMAIL.sub("", content)
    content = _URL.sub("", content)
    content = _PHONE.sub("", content)
    content = re.sub(r"(?im)^\s*(?:contact|email|phone|linkedin|website)\b[^\n]*", "", content)
    lines = []
    for line in content.splitlines():
        cleaned = re.sub(r"^[-•*]\s+", "", " ".join(line.split()))
        if not cleaned:
            continue
        lines.append(cleaned)
    return lines


def _section_lines(lines: list[str], headings: set[str]) -> list[str]:
    start = next(
        (
            index
            for index, line in enumerate(lines)
            if line.casefold().rstrip(":")
            in headings
        ),
        None,
    )
    if start is None:
        return lines
    end = next(
        (
            index
            for index in range(start + 1, len(lines))
            if lines[index].casefold().rstrip(":") in _SECTION_HEADINGS
        ),
        len(lines),
    )
    return lines[start + 1 : end]


def _concise_bullets(
    evidence: list[dict[str, object]], question: str, overview: bool
) -> GroundedAnswer:
    terms = query_terms(question)
    experience = "experience" in terms and not overview
    by_source = []
    for number, item in enumerate(evidence, start=1):
        lines = _clean_source(str(item.get("content", "")))
        bullets = []
        if experience:
            in_section = "experience" in str(item.get("section_name", "")).casefold() or any(
                line.casefold().rstrip(":") in {"experience", "work experience", "professional experience"}
                for line in lines
            )
            lines = _section_lines(lines, {"experience", "professional experience", "work experience"})
            for index, line in enumerate(lines):
                if not _ROLE.search(line) or len(line) > 320 or _DANGLING.search(line):
                    continue
                group = [line]
                for following in lines[index + 1:]:
                    if _ROLE.search(following) or following.casefold().rstrip(":") in _SECTION_HEADINGS:
                        break
                    if len(" — ".join([*group, following])) > 320:
                        break
                    group.append(following)
                bullets.append(Point(text=" — ".join(group), source=number, quote="\n".join(group)))
            if not bullets and not in_section:
                lines = [line for line in lines if _ACTION.search(line) or _ROLE.search(line)]
        if not bullets:
            section_terms = query_terms(str(item.get("section_name") or ""))
            headings = {heading for heading in _SECTION_HEADINGS if heading in terms}
            has_heading = any(line.casefold().rstrip(":") in headings for line in lines)
            if not overview and has_heading:
                lines = _section_lines(lines, headings)
                section_terms.update(headings)
            for sentence in _sentences(lines):
                words = tokenize(sentence)
                if len(words) < 3 and ":" not in sentence and not terms.intersection(section_terms):
                    continue
                if overview or experience or terms.intersection(set(words) | section_terms):
                    bullets.append(Point(text=sentence, source=number, quote=sentence))
        by_source.append(bullets)

    chosen: list[Point] = []
    seen: set[str] = set()
    # Take one point per retrieved passage before using more from its neighbours.
    for row in zip_longest(*by_source):
        for point in row:
            if point and point.text.casefold() not in seen and len(chosen) < 4:
                chosen.append(point)
                seen.add(point.text.casefold())
    if not chosen:
        return GroundedAnswer(_NO_POINTS, [])
    heading = "Key points from the experience section:\n" if experience else ""
    text = heading + "\n".join(f"- {point.text}" for point in chosen)
    return _grounded(text, chosen, evidence)


class AnswerProvider:
    async def generate(
        self, system_prompt: str, evidence: list[dict[str, object]], question: str
    ) -> str:
        return (await self.generate_grounded(system_prompt, evidence, question)).text

    async def generate_grounded(
        self, system_prompt: str, evidence: list[dict[str, object]], question: str
    ) -> GroundedAnswer:
        raise NotImplementedError


_POLICY_OFFER = re.compile(r"^(?:does|do)\s+.{1,75}?\b(?:offer|provide|cover)\s+([^?]+)\??$", re.I)


def policy_offer_terms(question: str) -> set[str]:
    match = _POLICY_OFFER.fullmatch(" ".join(question.split()))
    return query_terms(match[1]) if match else set()


class FixedAnswerProvider(AnswerProvider):
    async def generate_grounded(
        self,
        system_prompt: str,
        evidence: list[dict[str, object]],
        question: str,
    ) -> GroundedAnswer:
        offer_terms = policy_offer_terms(question)
        if offer_terms:
            for index, item in enumerate(evidence, 1):
                lines = _clean_source(str(item.get("content", "")))
                for sentence in _sentences(lines):
                    if offer_terms <= set(tokenize(sentence)):
                        point = Point(text=sentence, source=index, quote=sentence)
                        return _grounded(sentence, [point], evidence)
            return GroundedAnswer("I couldn't verify this benefit in the selected sources.", [])
        if not evidence:
            return GroundedAnswer(
                "Insufficient evidence. I could not find a supporting passage in the selected sources.", []
            )
        acknowledgment_answer = _acknowledgment_number_answer(evidence, question)
        if acknowledgment_answer is not None:
            return acknowledgment_answer
        headings = requested_headings(question)
        if headings:
            sections = [item for item in evidence if item.get("_section_match")]
            sections = sections or section_chunks(evidence, headings)
            if sections:
                points = [
                    Point(text=line, quote=line, source=index)
                    for index, item in enumerate(sections, start=1)
                    for line in _clean_source(str(item["content"]))
                    if 1 <= len(line) <= 600
                ]
                unique = {point.text.casefold(): point for point in reversed(points)}
                chosen = [point for point in points if unique.pop(point.text.casefold(), None)]
                if chosen:
                    return _grounded("\n".join(f"- {point.text}" for point in chosen), chosen, sections)
                return GroundedAnswer(_NO_POINTS, [])
        topic = query_terms(question)
        if "bullet points" in system_prompt.lower() or (topic and topic <= _SECTION_HEADINGS):
            return _concise_bullets(evidence, question, "whole-document overview" in system_prompt)
        return _answer_from_evidence(evidence, question)

def related_semantic_passages(
    evidence: list[dict[str, object]], question: str, *, require_topic_match: bool = False,
) -> GroundedAnswer | None:
    if policy_offer_terms(question):
        return None
    terms = query_terms(question)
    if require_topic_match:
        terms -= {"approve", "approval", "company", "policy", "employee", "employees", "require", "must", "did"}
    candidates = []
    for index, item in enumerate(evidence, 1):
        if not require_topic_match and not item.get("_semantic_match"):
            continue
        for line in _sentences(_clean_source(str(item["content"]))):
            words = tokenize(line)
            matches = len(terms.intersection(words))
            if len(words) >= 5 and (not require_topic_match or matches >= 2):
                candidates.append((matches, index, line))
    candidates.sort(key=lambda candidate: -candidate[0])
    points = []
    seen = set()
    sources = set()
    for _, index, line in candidates:
        key = " ".join(tokenize(line))
        if key in seen or index in sources:
            continue
        points.append(Point(text=line, quote=line, source=index))
        seen.add(key)
        sources.add(index)
        if len(points) == 3:
            break
    if not points:
        return None
    heading = (
        "I couldn't verify a complete answer. These passages may help:"
        if require_topic_match else "I found these related passages:"
    )
    text = heading + "\n" + "\n".join(f"- {point.text}" for point in points)
    return _grounded(text, points, evidence)


def compare_project_skills(skills: list[dict], projects: list[dict]) -> GroundedAnswer | None:
    """Cite explicit mentions in project passages and the corresponding skills list."""
    evidence = skills + projects
    candidates: dict[str, list[tuple[str, int, str]]] = {}
    for index, passage in enumerate(skills, 1):
        matches = candidates.setdefault(passage["document_id"], [])
        for line in _clean_source(str(passage["content"])):
            for entry in re.split(r"[,;|]", line):
                name = entry.rsplit(":", 1)[-1].strip(" .")
                if 2 <= len(name) <= 45 and 1 <= len(name.split()) <= 4 and len(line) <= 800:
                    matches.append((name, index, line))

    points = []
    answers = []
    seen: dict[str, list[str]] = {}
    for index, passage in enumerate(projects, len(skills) + 1):
        terms = candidates.get(passage["document_id"], ())
        previous = seen.setdefault(passage["document_id"], [])
        for line in _clean_source(str(passage["content"])):
            normalized = " " + " ".join(tokenize(line)) + " "
            if len(line) > 500 or any(normalized in other or other in normalized for other in previous):
                continue
            matched = {
                name: (source, quote) for name, source, quote in terms
                if re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", line, re.I)
            }
            if not matched:
                continue
            previous.append(normalized)
            answers.append(f"- {', '.join(matched)}: {line}")
            points.append(Point(text=line, quote=line, source=index))
            for source, quote in matched.values():
                points.append(Point(text=quote[:600], quote=quote, source=source))
            if len(answers) == 5:
                break
        if len(answers) == 5:
            break
    if answers:
        return _grounded(
            "The project descriptions explicitly mention these listed skills:\n" + "\n".join(answers),
            points, evidence,
        )
    return None
