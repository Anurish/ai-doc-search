"""Build a cited, conditional local answer for explicit scenario actions."""
import re
from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from app.rag.agent import VerifiedCalculation, scenario_context
from app.rag.providers import GroundedAnswer, Point, _clean_source, _grounded, _sentences
from app.rag.query_plan import eligibility_wait, scenario_actions
from app.retrieval.hybrid import query_terms

_MONEY = re.compile(r"\$\s*(\d[\d,]*(?:\.\d{1,2})?)")
_ELIGIBLE = re.compile(r"\b(?:eligible|eligibility)\b.{0,25}\bafter\s+(\d+)\s+(?:calendar\s+)?days?\b", re.I)
_RULE = re.compile(r"\b(?:approv\w*|authoriz\w*|eligible|eligibility|reimburs\w*|covered|budget)\b", re.I)
_CAP = re.compile(r"\b(?:up to|(?:annual|maximum) budget|maximum|cap)\b", re.I)
_NEGATED = re.compile(r"\b(?:not|never|no longer|excluded|ineligible)\b", re.I)
_CONTEXT = re.compile(r"\b(?:training|course|enroll\w*|registration|certification|enrollment)\b", re.I)
_SPECIAL = re.compile(r"\b(?:another|foreign|overseas|abroad)\b", re.I)


@dataclass
class ScenarioAnswer(GroundedAnswer):
    financial_summary: str = ""
    complete: bool = False
    calculations: tuple[VerifiedCalculation, ...] = ()


def scenario_local_answer(question: str, hits: list[dict], document_ids: list[UUID]) -> ScenarioAnswer:
    lines = ["Policy rules and conditional estimates based on the scenario you provided:"]
    points = []
    evidence = []
    planned_costs = 0
    all_approvals = True
    eligibility_checked = False
    eligibility_unresolved = False
    actions = scenario_actions(question)
    calculations = []
    estimates: list[tuple[Decimal, Decimal, int | None]] = []
    for part, original in actions:
        costs = _MONEY.findall(original)
        planned_costs += bool(costs)
        selected, _ = scenario_context(hits, (part,), document_ids, True)
        terms = query_terms(part) - {"purchase", "register", "enroll", "travel", "work", "another", "professional"}
        sentences = _sentences(_clean_source(selected[0]["content"])) if selected else []
        rules = []
        anchored = False
        for sentence in sentences:
            if re.match(r"^\d+\.\s", sentence):
                anchored = False
            match = terms & set(word for word in query_terms(sentence))
            if match:
                anchored = True
            if not _RULE.search(sentence):
                continue
            related_condition = anchored and _CONTEXT.search(part) and (
                _ELIGIBLE.search(sentence) or _CONTEXT.search(sentence)
            )
            if (match or related_condition) and (not _SPECIAL.search(part) or _SPECIAL.search(sentence)):
                rules.append(sentence)
        if not rules:
            lines.append(f"- {part}: I couldn't verify a policy rule.")
            continue

        source = selected[0]
        evidence.append(source)
        all_approvals &= any(re.search(r"\b(?:approv\w*|authoriz\w*)\b", rule, re.I) for rule in rules)
        lines.append(f"\n{part.capitalize()}")
        for rule in dict.fromkeys(rules):
            lines.append(f"- {rule}")
            points.append(Point(text=rule, quote=rule, source=len(evidence)))

        days = eligibility_wait(question, " ".join(rule for rule in rules if not _NEGATED.search(rule)))
        wait = days[2] if days else None
        if wait is not None and days is not None:
            eligibility_checked = True
            elapsed, threshold, _ = days
            threshold_quote = next(rule for rule in rules if _ELIGIBLE.search(rule) and not _NEGATED.search(rule))
            calculations.append(VerifiedCalculation(
                "days until eligibility threshold", "remaining_days", (threshold, elapsed), wait,
                source["chunk_id"], threshold_quote,
            ))
            lines.append(f"- Given your stated tenure, {wait} more calendar days remain before the cited threshold.")
        elif _CONTEXT.search(part) and re.search(r"\beligib", question, re.I):
            eligibility_unresolved = True

        caps = {
            Decimal(amount.replace(",", "")) for rule in rules if _CAP.search(rule) and not _NEGATED.search(rule)
            for amount in _MONEY.findall(rule)
        }
        if len(costs) == 1 and len(caps) == 1:
            amount = Decimal(costs[0].replace(",", ""))
            cap = next(iter(caps))
            covered = min(amount, cap)
            cap_quote = next(rule for rule in rules if _CAP.search(rule) and not _NEGATED.search(rule) and _MONEY.search(rule))
            calculations.append(VerifiedCalculation(
                "eligible out-of-pocket cost", "capped_cost", (float(amount), float(cap)),
                float(amount - covered), source["chunk_id"], cap_quote,
            ))
            estimates.append((amount, covered, wait))
            lines.append(
                f"- If eligible and approved, estimated coverage is ${covered:,.2f} and "
                f"your estimated share is ${amount - covered:,.2f}."
            )
            if wait:
                lines.append(f"- Before the threshold, paying now without coverage would cost ${amount:,.2f}.")
        elif costs:
            lines.append("- I couldn't establish an applicable cap from the cited rules.")
    financial_summary = ""
    if planned_costs > 1 and len(estimates) == planned_costs:
        total = sum(amount for amount, _, _ in estimates)
        covered = sum(cap for _, cap, _ in estimates)
        financial_summary = (
            f"Combined financial estimate: ${total:,.2f} in planned spending. "
            f"If eligible and approved for all items, estimated coverage is ${covered:,.2f} "
            f"and your combined out-of-pocket cost is ${total - covered:,.2f}."
        )
        if any(wait for _, _, wait in estimates):
            unready = sum(cap for _, cap, wait in estimates if wait)
            financial_summary += (
                " If you pay before the cited waiting period ends, and the other items are eligible "
                f"and approved, your combined out-of-pocket cost would be ${total - covered + unready:,.2f}."
            )
        lines.extend(["", financial_summary])
    answer = _grounded("\n".join(lines), points, evidence)
    asks_approval = bool(re.search(r"\b(?:approvals?|authorizations?)\b", question, re.I))
    asks_eligibility = bool(re.search(r"\beligib", question, re.I))
    complete = bool(
        financial_summary and len(evidence) == len(actions)
        and (all_approvals or not asks_approval)
        and (not asks_eligibility or (eligibility_checked and not eligibility_unresolved))
    )
    return ScenarioAnswer(answer.text, answer.sources, financial_summary, complete, tuple(calculations))
