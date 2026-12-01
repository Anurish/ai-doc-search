"""Bounded agent decisions. All tools receive server-bound authorization."""
import asyncio
import json
import math
import operator
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from threading import BoundedSemaphore
from uuid import UUID

from app.rag.gateway import Action, CalculationJob, CloudGateway, CloudUnavailable, InvalidResearchAction, MAX_RESEARCH_CLAIMS, minimize_text
from app.rag.query_plan import eligibility_wait, question_parts, scenario_objectives
from app.rag.objectives import research_objective
from app.rag.providers import GroundedAnswer, Point, _grounded, policy_offer_terms
from app.retrieval.hybrid import tokenize
from app.retrieval.relevance import relevance_score

_NUMBERS = re.compile(r"(?<!\w)-?\d[\d,]*(?:\.\d+)?")
_MEASURE = re.compile(
    r"(?<!\w)(-?\d[\d,]*(?:\.\d+)?)\s*"
    r"(minutes?|hours?|days?|weeks?|months?|years?|dollars?|percent|%)(?!\w)", re.I,
)
_APPLICATION_STATEMENT = re.compile(
    r"\b(?:i|we|documind|the (?:assistant|app|application))\s+"
    r"(?:can(?:not|'t)?|(?:do|does)(?: not)?|(?:am|are|is)(?: not)?)\s+"
    r"(?:(?:able|allowed|authorized|permitted|configured)\s+to\s+)?"
    r"(?:access|search|retrieve|browse|send|upload|read|see|disclose|share|permission|have (?:access|permission))\b", re.I,
)
_DOCUMENT_ABSENCE = re.compile(
    r"\b(?:no (?:information|mention|details)|not (?:specified|mentioned|stated|addressed)|"
    r"(?:does|do) not (?:mention|contain|specify|address|discuss|include)|"
    r"(?:doesn.t|don.t) (?:mention|contain|specify|address|discuss|include))\b", re.I,
)
_NEGATION = re.compile(r"\b(?:no|not|never|cannot|can't|isn't|aren't|doesn't|don't)\b", re.I)
_ELIGIBILITY_NEGATION = re.compile(r"\bnot (?:yet |currently )?eligible\b", re.I)
_ELIGIBILITY_SCOPE = re.compile(r"\b(?:training|certification|education|tuition|membership|course)\b", re.I)
_RELATIVE_MAGNITUDE = re.compile(r"\b(?:higher|lower|faster|slower|larger|smaller|greater|cheaper|costlier)\b", re.I)
_COMPARATIVE_PREMISE = re.compile(r"\b(?:than|versus|vs\.?|compared (?:with|to))\b|%", re.I)
_CERTAINTY = re.compile(r"\b(?:guarantee[sd]?|guaranteeing|always|never|impossible)\b", re.I)

_OPERATIONS = {
    "add": operator.add, "subtract": operator.sub,
    "multiply": operator.mul, "divide": operator.truediv,
}
Search = Callable[[str, str, list[UUID]], Awaitable[list[dict]]]
Documents = Callable[[], Awaitable[list[UUID]]]
_CLOUD_TURNS = BoundedSemaphore(2)


@dataclass
class VerifiedCalculation:
    label: str
    operation: str
    operands: tuple[float, float]
    value: float
    chunk_id: str
    quote: str


@dataclass
class ResearchResult:
    answer: GroundedAnswer
    steps: list[str]
    requests: int
    tokens: int
    partial_reason: str | None = None
    provider: str | None = None


def numbers(text: str) -> set[float]:
    return {float(value.replace(",", "")) for value in _NUMBERS.findall(text)}


def calculate(
    action: Action | CalculationJob, evidence: list[dict], *, scenario_values: set[float] | None = None,
) -> float | None:
    operation = _OPERATIONS.get(action.operation)
    supported = numbers(" ".join(item["content"] for item in evidence))
    if operation is None or len(action.operands) != 2 or any(
        operand not in supported | (scenario_values or set()) or abs(operand) > 1e12 for operand in action.operands
    ) or not supported.intersection(action.operands):
        return None
    try:
        result = round(operation(*action.operands), 8)
    except ArithmeticError:
        return None
    return result if math.isfinite(result) and abs(result) <= 1e15 else None


def verify_answer(
    action: Action, evidence: list[dict], calculations: dict[float, list[Point]],
    *, question: str = "", calculation_inputs: dict[float, set[float]] | None = None,
) -> GroundedAnswer:
    parts = question_parts(question) or scenario_objectives(question)
    comparison = not question or bool(re.search(
        r"\b(?:compare|contrast|versus|vs|difference|differences|similarities)\b", question, re.I,
    ))
    points = []
    calculation_sources = []
    lines = []
    offer_terms = policy_offer_terms(question)
    for claim in action.claims:
        if _APPLICATION_STATEMENT.search(claim.text):
            raise CloudUnavailable("Application access and capability statements are handled by the server; return document facts only")
        if claim.source > len(evidence):
            raise CloudUnavailable("Unverified source")
        quote = " ".join(claim.quote.split())
        if not quote or quote not in " ".join(evidence[claim.source - 1]["content"].split()):
            raise CloudUnavailable("Unverified quotation")
        if _DOCUMENT_ABSENCE.search(claim.text) and not _DOCUMENT_ABSENCE.search(quote):
            raise CloudUnavailable("The retrieved excerpt does not support the absence claim")
        if offer_terms and not offer_terms <= set(tokenize(quote)):
            raise CloudUnavailable("The cited excerpt does not address the requested benefit")
        eligibility = None
        if _NEGATION.search(claim.text) and not _NEGATION.search(quote):
            premise = _ELIGIBILITY_NEGATION.search(claim.text)
            eligibility = eligibility_wait(question, quote) if premise and scenario_objectives(question) else None
            scope = {word.casefold() for word in _ELIGIBILITY_SCOPE.findall(claim.text)}
            source_scope = {word.casefold() for word in _ELIGIBILITY_SCOPE.findall(evidence[claim.source - 1]["content"])}
            if (
                not eligibility or not eligibility[2] or not scope <= source_scope
                or _NEGATION.search(_ELIGIBILITY_NEGATION.sub("", claim.text))
                or not numbers(claim.text) <= set(eligibility) | numbers(quote)
            ):
                raise CloudUnavailable("Unverified negative claim")
        extra_values = numbers(claim.text) - numbers(quote)
        if eligibility:
            extra_values -= set(eligibility)
        verified_results = extra_values & calculations.keys()
        if verified_results and re.search(r"\b(?:given|assuming|your stated|you said)\b", claim.text, re.I):
            operands = {
                operand for result in verified_results
                for operand in (calculation_inputs or {}).get(result, set())
            }
            extra_values -= numbers(question) & operands
            extra_values |= verified_results
        if not extra_values <= calculations.keys():
            raise CloudUnavailable("Unverified numeric claim")
        quote_units = {(float(value.replace(",", "")), unit.lower().rstrip("s"))
                       for value, unit in _MEASURE.findall(quote)}
        claim_units = {(float(value.replace(",", "")), unit.lower().rstrip("s"))
                       for value, unit in _MEASURE.findall(claim.text)}
        for value, unit in claim_units:
            supported_units = {quoted_unit for amount, quoted_unit in quote_units if amount == value}
            if supported_units and unit not in supported_units:
                raise CloudUnavailable("Unverified unit for numeric claim")
        for value in extra_values:
            calculation_sources.extend(calculations[value])
        label = " ".join(claim.label.split())
        text = claim.text
        if label and not re.search(r"(?<!\w)" + re.escape(label) + r"(?!\w)", quote, re.I):
            if comparison:
                raise CloudUnavailable("Unverified comparison label")
            # A summary heading can contain a condition omitted from the paraphrase.
            # Use the verified quote so that condition is preserved.
            label, text = "", quote
        if eligibility:
            elapsed, threshold, remaining = eligibility
            label = ""
            text = f"{quote} Given your stated tenure of {elapsed} days, you are not yet eligible. {remaining} calendar days remain to reach {threshold} days."
        lines.append(f"{label}: {text}" if label else text)
        points.append(Point(text=text, quote=quote, source=claim.source))
    if not points:
        raise CloudUnavailable("No cited claims")
    for part in parts:
        objective = research_objective(part)
        supported = (
            any(objective.supports(point.quote) for point in points) if objective
            else any(relevance_score(part, point.quote) >= 0.35 for point in points)
        )
        if not supported:
            raise CloudUnavailable("The cited answer does not cover every requested question")
    text = lines[0] if len(lines) == 1 else "\n".join(f"- {line}" for line in lines)
    return _grounded(text, [*points, *calculation_sources], evidence)


def scenario_context(
    results: list[dict], objectives: tuple[str, ...], allowed_ids: list[UUID], redact_contacts: bool,
) -> tuple[list[dict], list[str]]:
    """Choose bounded, contiguous windows by objective from authorized chunks."""
    allowed = {str(item) for item in allowed_ids}
    available = {
        (item["chunk_id"], item["content"]): item for item in results
        if item.get("document_id") in allowed
    }.values()
    selected = []
    missing = []
    for objective in objectives:
        candidates = []
        for item in available:
            raw = str(item["content"])
            boundaries = [0, *(m.end() for m in re.finditer(r"\n|(?<=[.!?]) +", raw)), len(raw)]
            for start in boundaries[:-1]:
                end = max((point for point in boundaries if start < point <= start + 390), default=start)
                excerpt = raw[start:min(end, len(raw) - 1)].strip()
                score = relevance_score(objective, excerpt)
                if score > 0:
                    candidates.append((score, len(excerpt), item, excerpt))
        best = max(candidates, key=lambda item: item[:2], default=None)
        if best is None or best[0] < 0.30:
            missing.append(objective)
            continue
        _, _, item, excerpt = best
        safe = minimize_text(excerpt, redact_contacts)
        if not any(old["chunk_id"] == item["chunk_id"] and safe == old["content"] for old in selected):
            selected.append({**item, "content": safe})
    return selected, missing


def add_evidence(evidence: list[dict], results: list[dict], allowed_ids: list[UUID],
                 redact_contacts: bool, *, limit: int = 1100, excerpt_limit: int = 360,
                 question: str = "") -> None:
    allowed = {str(doc_id) for doc_id in allowed_ids}
    candidates = {item["chunk_id"]: item for item in evidence if item["document_id"] in allowed}
    for item in results:
        if item.get("document_id") not in allowed:
            continue
        raw = str(item["content"])
        preferred = str(item.get("excerpt") or raw)
        if not item.get("excerpt") and re.search(r"\bcomplete .{1,45} policy\b", question, re.I):
            offsets = [0, *(match.end() for match in re.finditer(r"\n|(?<=[.!?]) +", preferred))]
            preferred = max(
                (preferred[start:start + excerpt_limit] for start in offsets),
                key=lambda window: relevance_score(question, window),
            )
        excerpt = minimize_text(preferred, redact_contacts).strip()[
            :min(excerpt_limit, max(0, len(raw) - 1))
        ]
        if not excerpt:
            continue
        current = candidates.get(item["chunk_id"])
        if current is None or relevance_score(question, excerpt) > relevance_score(question, current["content"]):
            candidates[item["chunk_id"]] = {**item, "content": excerpt}

    evidence.clear()
    remaining = limit
    seen = set()
    ranked = sorted(candidates.values(), key=lambda item: relevance_score(question, item["content"]), reverse=True)
    for item in ranked:
        excerpt = item["content"][:remaining].rstrip()
        normalized = " ".join(excerpt.casefold().split())
        identity = (item["document_id"], normalized)
        if not normalized or identity in seen:
            continue
        evidence.append({**item, "content": excerpt})
        seen.add(identity)
        remaining -= len(excerpt)
        if len(evidence) == 6 or remaining <= 0:
            break


class ClaimRejected(CloudUnavailable):
    def __init__(self, index: int, reason: str, remedy: str = "revise", *, provider_generated: bool = False) -> None:
        super().__init__(f"Claim {index}: {reason}")
        self.index, self.reason, self.remedy = index, reason, remedy
        self.provider_generated = provider_generated


async def validate_reasoned_answer(
    gateway: CloudGateway, decision: Action, evidence: list[dict], question: str,
    objectives: list[str], calculations: dict[float, list[Point]],
    *, partials: list[tuple[GroundedAnswer, str | None]] | None = None,
) -> GroundedAnswer:
    reviewed = []
    rejected = []
    claim_points: dict[int, list[Point]] = {}
    premises: dict[str, int] = {}
    lines: dict[int, str] = {}
    for index, claim in enumerate(decision.claims, 1):
        points = []
        try:
            if claim.kind == "restriction" or _APPLICATION_STATEMENT.search(claim.text):
                raise ClaimRejected(index, "Application permissions are decided by the server")
            excerpts = []
            for source, quote in [(claim.source, claim.quote), *[(c.source, c.quote) for c in claim.citations]]:
                quote = " ".join(quote.split())
                if not 1 <= source <= len(evidence):
                    raise ClaimRejected(index, "Citation source does not exist")
                excerpt = " ".join(evidence[source - 1]["content"].split())
                if not quote and claim.kind != "quotation":
                    quote = excerpt
                if not quote or quote not in excerpt:
                    raise ClaimRejected(index, "Citation or quotation does not match evidence")
                excerpts.append(quote)
                points.append(Point(text=quote, quote=quote, source=source))
            if claim.kind == "quotation" and " ".join(claim.text.split()).strip('"') not in excerpts:
                raise ClaimRejected(index, "Quotation must exactly reproduce cited text")
            if claim.kind == "calculation":
                results = numbers(claim.text) & calculations.keys()
                if not results:
                    raise ClaimRejected(index, "Calculation requires a verified backend result", "retrieve")
                points.extend(point for result in results for point in calculations[result])
            else:
                results = set()
            premise_text = " ".join(excerpts)
            if _CERTAINTY.search(claim.text) and not _CERTAINTY.search(premise_text):
                raise ClaimRejected(index, "Absolute certainty is not supported by the cited premises")
            if (_RELATIVE_MAGNITUDE.search(claim.text) and not _COMPARATIVE_PREMISE.search(premise_text)
                    and not results and len(numbers(premise_text)) < 2):
                raise ClaimRejected(index, "Relative magnitude requires comparative evidence or measured values")
            if not numbers(claim.text) <= numbers(premise_text) | results:
                raise ClaimRejected(index, "Unsupported number")
            for match in _MEASURE.finditer(claim.text):
                unit_pairs = {(m[1], m[2].lower().rstrip("s")) for m in _MEASURE.finditer(" ".join(excerpts))}
                if any(number == match[1] for number, _ in unit_pairs) and (
                    match[1], match[2].lower().rstrip("s")
                ) not in unit_pairs:
                    raise ClaimRejected(index, "Unsupported numerical unit")
        except ClaimRejected as exc:
            if partials is None:
                raise
            rejected.append(exc)
            continue
        claim_points[index] = points
        reviewed.append({"index": index, "kind": claim.kind, "text": minimize_text(claim.text, True),
                         "premises": [premises.setdefault(quote, len(premises) + 1) for quote in excerpts],
                         "verified_results": sorted(results)})
        lines[index] = claim.text
    if not reviewed:
        if rejected:
            raise rejected[0]
        raise CloudUnavailable("No cited claims")
    review = await gateway.choose({
        "review_task": True,
        "question": question, "objectives": objectives, "claims": reviewed,
        "premises": {index: quote for quote, index in premises.items()},
    })
    if review.action != "review" or set(review.reviewed_claims) != set(lines):
        raise CloudUnavailable("Semantic review did not cover every claim")
    if any(issue.claim not in lines for issue in review.issues):
        raise CloudUnavailable("Semantic review referenced an unknown claim")
    rejected_indexes = {issue.claim for issue in review.issues}
    supported = [index for index in lines if index not in rejected_indexes]
    answer = _grounded(
        "\n".join(f"- {lines[index]}" for index in supported),
        [point for index in supported for point in claim_points[index]],
        evidence,
    )
    if partials is not None and supported:
        partials.append((answer, getattr(gateway, 'answer_provider', None)))
    if rejected:
        raise rejected[0]
    if review.issues:
        issue = review.issues[0]
        raise ClaimRejected(issue.claim, minimize_text(issue.reason, True)[:240], issue.remedy, provider_generated=True)
    if set(review.covered_objectives) != set(range(1, len(objectives) + 1)):
        missing = sorted(set(range(1, len(objectives) + 1)) - set(review.covered_objectives))
        raise CloudUnavailable(f"Semantic review found incomplete objective coverage (missing: {missing})")
    return answer


async def research(
    gateway: CloudGateway, question: str, authorized_documents: Documents, search: Search,
    *, seed: list[dict] | None = None, verified_calculations: tuple[VerifiedCalculation, ...] = (),
    plan_research: bool = False,
) -> ResearchResult:
    if not _CLOUD_TURNS.acquire(blocking=False):
        raise CloudUnavailable("Cloud research is busy")
    partials: list[tuple[GroundedAnswer, str | None]] = []
    try:
        return await _research(
            gateway, question, authorized_documents, search, seed=seed,
            verified_calculations=verified_calculations, plan_research=plan_research, partials=partials,
        )
    except (CloudUnavailable, TimeoutError) as exc:
        allowed = {str(doc_id) for doc_id in await authorized_documents()} if partials else set()
        usable = [(answer, provider) for answer, provider in partials
                  if all(source["document_id"] in allowed for source in answer.sources)]
        if not usable:
            raise
        verified, provider = max(reversed(usable), key=lambda item: len(item[0].text.splitlines()))
        reason = str(exc) or "Cloud research timed out"
        answer = GroundedAnswer(
            "Partial answer. The following findings were verified. I couldn't verify the full request.\n\n"
            + verified.text, verified.sources,
        )
        return ResearchResult(
            answer, [*gateway.tool_trace, "Returned only separately verified findings"],
            gateway.requests, gateway.tokens, reason,
            provider,
        )
    finally:
        _CLOUD_TURNS.release()


async def _research(
    gateway: CloudGateway, question: str, authorized_documents: Documents, search: Search,
    *, seed: list[dict] | None = None, verified_calculations: tuple[VerifiedCalculation, ...] = (),
    plan_research: bool = False, partials: list[tuple[GroundedAnswer, str | None]],
) -> ResearchResult:
    settings = gateway.settings
    safe_question = minimize_text(question, True)[:600]
    evidence: list[dict] = []
    aliases: dict[str, UUID] = {}
    actions: set[str] = set()
    calculations: dict[float, list[Point]] = {}
    calculation_inputs: dict[float, set[float]] = {}
    steps = gateway.tool_trace
    feedback: dict = {}
    repair_attempted = False
    action_repair_attempted = False
    recovered_once = False
    scenario = scenario_objectives(question)
    scenario_values = numbers(safe_question) if scenario else set()
    raw_pool = list(seed or [])
    missing: list[str] = []
    objectives: list[str] = []
    correction: dict = {}
    async with asyncio.timeout(settings.agent_timeout):
        if seed and scenario:
            evidence, missing = scenario_context(raw_pool, scenario, await authorized_documents(), settings.redact_cloud_text)
            steps.append(f"Selected evidence windows for {len(scenario) - len(missing)} of {len(scenario)} scenario objectives")
        elif seed:
            comprehensive = bool(re.search(r"\bcomplete .{1,45} policy\b", question, re.I))
            add_evidence(
                evidence, seed, await authorized_documents(), settings.redact_cloud_text,
                limit=980 if comprehensive else 660,
                excerpt_limit=360 if comprehensive else 220, question=question,
            )
            if evidence:
                steps.append("Loaded matching local evidence")
                feedback = {"status": "Use the supplied evidence if sufficient; search only for missing facts."}
        for iteration in range(settings.max_agent_iterations):
            # Source numbers refer to the current evidence snapshot.
            trusted = []
            for verified in verified_calculations:
                source = next((index for index, item in enumerate(evidence, 1)
                    if item["chunk_id"] == verified.chunk_id
                    and " ".join(verified.quote.split()) in " ".join(item["content"].split())), None)
                if source is None:
                    continue
                point = Point(text=verified.quote, quote=verified.quote, source=source)
                ledger = calculations.setdefault(verified.value, [])
                if point not in ledger:
                    ledger.append(point)
                calculation_inputs.setdefault(verified.value, set()).update(verified.operands)
                trusted.append({"label": verified.label, "operation": verified.operation,
                                "operands": verified.operands, "result": verified.value, "source": source})
            payload = {
                "question": safe_question, "last_tool": feedback,
                "final_step": iteration == settings.max_agent_iterations - 1 or (
                    plan_research and repair_attempted and gateway.requests >= settings.max_agent_iterations - 1
                ),
                "evidence": [
                    {"source": i, "excerpt": item["content"]}
                    for i, item in enumerate(evidence, 1)
                ],
            }
            if plan_research:
                # Reserve a draft, review, and one repair pair when a search substantially expands the context.
                if not repair_attempted and (
                    feedback.get("new_matches", 0) >= 2 or feedback.get("new_matches") == 0 and iteration >= 2
                ):
                    payload["final_step"] = True
                allowed = await authorized_documents()
                evidence_now = [item for item in evidence if UUID(item["document_id"]) in allowed]
                if len(evidence_now) != len(evidence):
                    raise CloudUnavailable("Document access changed during research")
                for doc_id in allowed:
                    if doc_id not in aliases.values():
                        aliases[f"D{len(aliases) + 1}"] = doc_id
                visible_aliases = {str(doc_id): alias for alias, doc_id in aliases.items()}
                for item, excerpt in zip(evidence, payload["evidence"], strict=True):
                    excerpt["document"] = visible_aliases[item["document_id"]]
                payload["research_task"] = True
                if payload["final_step"]:
                    payload["allowed_actions"] = ["answer", "insufficient"]
                if feedback.get("new_matches") == 0:
                    payload["search_stalled"] = True
                if feedback.get("new_matches", 0) > 0:
                    payload["evidence_expanded"] = True
                payload["research_objectives"] = objectives
                if correction:
                    payload["correction"] = correction
            if trusted:
                payload["verified_calculations"] = trusted
            if scenario:
                payload["objectives"] = [minimize_text(part, True)[:120] for part in scenario]
                if missing:
                    payload["uncovered_objectives"] = [minimize_text(part, True)[:120] for part in missing]
                payload["scenario_instruction"] = (
                    "Cover each objective. Reuse verified_calculations. Return a calculator JSON action only for gaps. "
                    "Use 'given' for user-supplied operands. State eligibility thresholds positively. "
                    "Copy one exact quote per claim and keep labels empty."
                )
            try:
                decision = await gateway.choose(payload)
            except InvalidResearchAction as exc:
                steps.append(f"Action validation failed: {exc}")
                if action_repair_attempted or payload["final_step"]:
                    raise
                action_repair_attempted = True
                feedback = {
                    "status": str(exc),
                    "instruction": f"Return one valid action with at most {MAX_RESEARCH_CLAIMS} claims and four calculator_jobs.",
                }
                steps.append("Requested one bounded action-schema correction")
                continue
            if plan_research and not objectives:
                objectives = [minimize_text(item.strip(), True)[:160] for item in decision.objectives if item.strip()]
                if not objectives:
                    raise CloudUnavailable("Provider did not supply a research plan")
                steps.append(f"Provider planned {len(objectives)} evidence objectives")
            if decision.action == "answer":
                try:
                    if plan_research:
                        allowed = await authorized_documents()
                        if any(UUID(item["document_id"]) not in allowed for item in evidence):
                            raise CloudUnavailable("Document access changed during research")
                        answer = await validate_reasoned_answer(
                            gateway, decision, evidence, safe_question, objectives, calculations, partials=partials,
                        )
                    else:
                        answer = verify_answer(decision, evidence, calculations, question=question,
                                               calculation_inputs=calculation_inputs)
                except CloudUnavailable as exc:
                    public_reason = str(exc)
                    if plan_research and isinstance(exc, ClaimRejected) and exc.provider_generated:
                        public_reason = f"Claim {exc.index} failed semantic review ({exc.remedy})"
                    steps.append(f"Answer validation rejected: {public_reason}")
                    if (repair_attempted or "rate limit or quota" in public_reason
                            or iteration + 1 == settings.max_agent_iterations
                            or isinstance(exc, ClaimRejected) and exc.remedy == "abstain"):
                        if plan_research and isinstance(exc, ClaimRejected):
                            raise CloudUnavailable(public_reason) from None
                        raise
                    repair_attempted = True
                    if isinstance(exc, ClaimRejected):
                        feedback = {
                            "claim": exc.index, "reason": exc.reason, "remedy": exc.remedy,
                            "rejected_text": minimize_text(decision.claims[exc.index - 1].text, True)[:240],
                            "instruction": "Correct or omit the rejected claim; retrieve support if budget allows.",
                        }
                    else:
                        feedback = {"status": str(exc), "instruction": "Repair the answer or search for support."}
                    if plan_research:
                        correction = dict(feedback)
                        if partials:
                            correction["verified_findings"] = minimize_text(partials[-1][0].text, True)[:360]
                            correction["instruction"] += " Retain the supported findings in the revised draft."
                    steps.append(f"Validation failed: {public_reason}. Requested a bounded correction.")
                    continue
                validation = "Verified citations and separately reviewed claim support and objective coverage" if plan_research else "Verified citations"
                return ResearchResult(answer, [*steps, validation], gateway.requests, gateway.tokens)
            if decision.action == "insufficient":
                if scenario and not recovered_once and iteration + 1 < settings.max_agent_iterations:
                    recovered_once = True
                    ids = await authorized_documents()
                    uncovered = missing or list(scenario)
                    for part in uncovered:
                        raw_pool.extend(await search(part, "basic", ids))
                    evidence, missing = scenario_context(raw_pool, scenario, ids, settings.redact_cloud_text)
                    calculations.clear()
                    calculation_inputs.clear()
                    feedback = {"status": "Rechecked each requested objective. Return supported facts and name any gaps."}
                    steps.append(f"Rechecked {len(uncovered)} scenario objectives after an early insufficient decision")
                    continue
                if partials:
                    raise CloudUnavailable("The remaining objectives could not be verified")
                steps.append("Provider stopped with insufficient evidence")
                return ResearchResult(
                    GroundedAnswer("I couldn't find enough evidence to answer this question.", []),
                    steps, gateway.requests, gateway.tokens,
                )
            if payload["final_step"]:
                break
            signature = json.dumps({
                "action": decision.action, "query": " ".join(decision.query.casefold().split()),
                "document": decision.document, "operands": decision.operands,
                "operation": decision.operation,
                "jobs": [job.model_dump() for job in decision.calculator_jobs],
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
                results = []
                for job in decision.calculator_jobs or [decision]:
                    result = calculate(job, evidence, scenario_values=scenario_values)
                    if result is not None:
                        points = calculations.setdefault(result, [])
                        for index, item in enumerate(evidence, 1):
                            if numbers(item["content"]).intersection(job.operands):
                                point = Point(text=item["content"], quote=item["content"], source=index)
                                if point not in points:
                                    points.append(point)
                        calculation_inputs.setdefault(result, set()).update(job.operands)
                    results.append({"operands": job.operands, "operation": job.operation, "result": result})
                feedback = {"calculations": results} if decision.calculator_jobs else {"calculation": results[0]["result"]}
                steps.append(f"Verified {sum(item['result'] is not None for item in results)} of {len(results)} calculations")
                continue
            if decision.action == "search_document":
                target = aliases.get(decision.document)
                document_ids = [target] if target in document_ids else []
            if not document_ids:
                feedback = {"status": "no authorized documents match"}
                steps.append("Blocked a search tool request outside the authorized document scope")
                continue
            mode = {
                "keyword_search": "basic",
                "semantic_search": "semantic",
                "hybrid_search": "hybrid",
                "search_document": "hybrid",
                "compare_document_evidence": "hybrid",
            }.get(decision.action)
            if mode is None:
                feedback = {"status": "unsupported tool"}
                steps.append("Blocked an unsupported research tool")
                continue
            query = decision.query.strip() or question
            results = await search(query, mode, document_ids)
            previous = [(item["chunk_id"], item["content"]) for item in evidence]
            targets = {str(doc_id) for doc_id in document_ids}
            scoped_results = [item for item in results if item.get("document_id") in targets]
            if scenario:
                raw_pool.extend(scoped_results)
                evidence, missing = scenario_context(
                    raw_pool, scenario, await authorized_documents(), settings.redact_cloud_text,
                )
            else:
                add_evidence(
                    evidence, scoped_results, await authorized_documents(), settings.redact_cloud_text,
                    question=question,
                )
            updated = [(item["chunk_id"], item["content"]) for item in evidence]
            if previous != updated:
                calculations.clear()
                calculation_inputs.clear()
            feedback = {"status": "retrieval completed", "new_matches": len(set(updated) - set(previous))}
            steps.append(f"Executed {decision.action} on authorized documents ({feedback['new_matches']} new excerpts)")
    raise CloudUnavailable("Research reached its step limit")
