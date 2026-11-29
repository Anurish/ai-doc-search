"""Bounded agent decisions. All tools receive server-bound authorization."""
import asyncio
import json
import math
import operator
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from uuid import UUID

from app.rag.gateway import Action, CloudGateway, CloudUnavailable, minimize_text
from app.rag.providers import GroundedAnswer, Point, _grounded, policy_offer_terms
from app.retrieval.hybrid import tokenize

_NUMBERS = re.compile(r"(?<!\w)-?\d[\d,]*(?:\.\d+)?")
_DOCUMENT_ABSENCE = re.compile(
    r"\b(?:no (?:information|mention|details)|not (?:specified|mentioned|stated|addressed)|"
    r"(?:does|do) not (?:mention|contain|specify|address|discuss|include)|"
    r"(?:doesn.t|don.t) (?:mention|contain|specify|address|discuss|include))\b", re.I,
)
_OPERATIONS = {
    "add": operator.add, "subtract": operator.sub,
    "multiply": operator.mul, "divide": operator.truediv,
}
Search = Callable[[str, str, list[UUID]], Awaitable[list[dict]]]
Documents = Callable[[], Awaitable[list[UUID]]]


@dataclass
class ResearchResult:
    answer: GroundedAnswer
    steps: list[str]
    requests: int
    tokens: int


def numbers(text: str) -> set[float]:
    return {float(value.replace(",", "")) for value in _NUMBERS.findall(text)}


def calculate(action: Action, evidence: list[dict]) -> float | None:
    operation = _OPERATIONS.get(action.operation)
    supported = numbers(" ".join(item["content"] for item in evidence))
    if operation is None or len(action.operands) != 2 or any(
        operand not in supported or abs(operand) > 1e12 for operand in action.operands
    ):
        return None
    try:
        result = round(operation(*action.operands), 8)
    except ArithmeticError:
        return None
    return result if math.isfinite(result) and abs(result) <= 1e15 else None


def verify_answer(
    action: Action, evidence: list[dict], calculations: dict[float, list[Point]],
    *, question: str = "",
) -> GroundedAnswer:
    points = []
    calculation_sources = []
    lines = []
    offer_terms = policy_offer_terms(question)
    for claim in action.claims:
        if claim.source > len(evidence):
            raise CloudUnavailable("Unverified source")
        quote = " ".join(claim.quote.split())
        if not quote or quote not in " ".join(evidence[claim.source - 1]["content"].split()):
            raise CloudUnavailable("Unverified quotation")
        if _DOCUMENT_ABSENCE.search(claim.text) and not _DOCUMENT_ABSENCE.search(quote):
            raise CloudUnavailable("The retrieved excerpt does not support the absence claim")
        if offer_terms and not offer_terms <= set(tokenize(quote)):
            raise CloudUnavailable("The cited excerpt does not address the requested benefit")
        extra_values = numbers(claim.text) - numbers(quote)
        if not extra_values <= calculations.keys():
            raise CloudUnavailable("Unverified numeric claim")
        for value in extra_values:
            calculation_sources.extend(calculations[value])
        label = " ".join(claim.label.split())
        if label and not re.search(r"(?<!\w)" + re.escape(label) + r"(?!\w)", quote, re.I):
            raise CloudUnavailable("Unverified comparison label")
        lines.append(f"{label}: {claim.text}" if label else claim.text)
        points.append(Point(text=claim.text, quote=quote, source=claim.source))
    if not points:
        raise CloudUnavailable("No cited claims")
    text = lines[0] if len(lines) == 1 else "\n".join(f"- {line}" for line in lines)
    return _grounded(text, [*points, *calculation_sources], evidence)


def add_evidence(evidence: list[dict], results: list[dict], allowed_ids: list[UUID],
                 redact_contacts: bool, *, limit: int = 1100, excerpt_limit: int = 360) -> None:
    allowed = {str(doc_id) for doc_id in allowed_ids}
    known = {item["chunk_id"] for item in evidence}
    remaining = limit - sum(len(item["content"]) for item in evidence)
    for item in results:
        if len(evidence) >= 6 or remaining <= 0:
            break
        if item.get("document_id") not in allowed or item["chunk_id"] in known:
            continue
        raw = str(item["content"])
        preferred = str(item.get("excerpt") or raw)
        excerpt = minimize_text(preferred, redact_contacts).strip()[
            :min(excerpt_limit, remaining, max(0, len(raw) - 1))
        ]
        if not excerpt:
            continue
        evidence.append({**item, "content": excerpt})
        known.add(item["chunk_id"])
        remaining -= len(excerpt)


async def research(
    gateway: CloudGateway, question: str, authorized_documents: Documents, search: Search,
    *, seed: list[dict] | None = None,
) -> ResearchResult:
    settings = gateway.settings
    safe_question = minimize_text(question, True)[:600]
    evidence: list[dict] = []
    aliases: dict[str, UUID] = {}
    actions: set[str] = set()
    calculations: dict[float, list[Point]] = {}
    steps: list[str] = []
    feedback: dict = {}
    async with asyncio.timeout(settings.agent_timeout):
        if seed:
            add_evidence(
                evidence, seed, await authorized_documents(), settings.redact_cloud_text,
                limit=660, excerpt_limit=220,
            )
            if evidence:
                steps.append("Loaded matching local evidence")
                feedback = {"status": "Use the supplied evidence if sufficient; search only for missing facts."}
        for iteration in range(settings.max_agent_iterations):
            # Include only the evidence copied into this request. Source IDs never shift.
            payload = {
                "question": safe_question, "last_tool": feedback,
                "final_step": iteration == settings.max_agent_iterations - 1,
                "evidence": [
                    {"source": i, "excerpt": item["content"]}
                    for i, item in enumerate(evidence, 1)
                ],
            }
            decision = await gateway.choose(payload)
            if decision.action == "answer":
                answer = verify_answer(decision, evidence, calculations, question=question)
                return ResearchResult(answer, [*steps, "Verified citations"], gateway.requests, gateway.tokens)
            if decision.action == "insufficient":
                return ResearchResult(
                    GroundedAnswer("I couldn't find enough evidence to answer this question.", []),
                    steps, gateway.requests, gateway.tokens,
                )
            if iteration == settings.max_agent_iterations - 1:
                break
            signature = json.dumps({
                "action": decision.action, "query": " ".join(decision.query.casefold().split()),
                "document": decision.document, "operands": decision.operands,
                "operation": decision.operation,
            }, sort_keys=True)
            if signature in actions:
                feedback = {"status": "duplicate tool call; choose a different action"}
                continue
            actions.add(signature)
            document_ids = await authorized_documents()
            for doc_id in document_ids:
                if doc_id not in aliases.values():
                    aliases[f"D{len(aliases) + 1}"] = doc_id
            if decision.action in {"list_authorized_documents", "retrieve_document_metadata"}:
                requested = aliases.get(decision.document)
                feedback = {
                    "documents": [
                        alias for alias, doc_id in aliases.items() if doc_id in document_ids
                        and (decision.action == "list_authorized_documents" or doc_id == requested)
                    ]
                }
                steps.append("Checked authorized documents")
                continue
            if decision.action == "calculator":
                result = calculate(decision, evidence)
                if result is not None:
                    calculations[result] = [
                        Point(text=item["content"], quote=item["content"], source=index)
                        for index, item in enumerate(evidence, 1)
                        if numbers(item["content"]).intersection(decision.operands)
                    ]
                feedback = {"calculation": result}
                steps.append("Checked a calculation")
                continue
            if decision.action == "search_document":
                target = aliases.get(decision.document)
                document_ids = [target] if target in document_ids else []
            if not document_ids:
                feedback = {"status": "no authorized documents match"}
                continue
            mode = {"keyword_search": "basic", "semantic_search": "semantic"}.get(
                decision.action, "hybrid"
            )
            query = decision.query.strip() or question
            results = await search(query, mode, document_ids)
            add_evidence(evidence, results, document_ids, settings.redact_cloud_text)
            feedback = {"status": "retrieval completed", "new_matches": len(results)}
            steps.append("Searched authorized documents")
    raise CloudUnavailable("Research reached its step limit")
