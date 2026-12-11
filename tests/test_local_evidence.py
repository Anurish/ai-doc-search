from uuid import uuid4

import pytest

from app.api.routes.retrieval import Source
from app.research.local_evidence import render_local_findings, select_local_evidence


class FixedSemanticProvider:
    async def embed(self, texts: list[str], *, query: bool = False) -> list[list[float]]:
        if query:
            return [[1.0, 0.0] for _ in texts]
        return [
            [0.9, 0.1] if "$750" in text.lower()
            else [0.73, 0.68] if "another country" in text.lower()
            else [0.82, 0.57] if "annual leave" in text.lower()
            else [0.88, 0.48] if "90 calendar days" in text.lower()
            else [0.85, 0.53] if "approval is required" in text.lower()
            else [0.05, 0.99]
            for text in texts
        ]


class ContextSemanticProvider:
    """Small deterministic stand-in for context window contract tests."""
    async def embed(self, texts: list[str], *, query: bool = False) -> list[list[float]]:
        if query:
            return [[1.0, 0.0] for _ in texts]
        vectors = []
        for text in texts:
            lowered = text.lower()
            if ("manager approval" in lowered or "manager must approve" in lowered) and not any(
                term in lowered for term in ("meal", "carry over", "carryover", "training")
            ):
                vectors.append([0.0, 1.0])
            else:
                vectors.append([0.96, 0.28])
        return vectors


def source(text: str, page: int = 2) -> Source:
    return Source(
        source_id=uuid4(), document_id=uuid4(), document_name="Policy.pdf",
        page=page, section=None, text=text, position=0,
    )


@pytest.mark.asyncio
async def test_local_answer_selects_relevant_sentence_and_keeps_source_passage():
    original = source(
        "5. Professional development\nFull-time employees receive a $750 annual budget for approved training and exams.\n"
        "Manager approval is required before enrollment.\n6. Travel\nMeals are reimbursed up to $60 per day."
    )
    result = await select_local_evidence(
        "What is the annual professional training budget?", [original], FixedSemanticProvider(),
    )

    assert result.sufficient is True
    assert result.sources == [original]
    assert any("$750 annual budget" in finding.text for finding in result.findings)
    assert all("Meals are reimbursed" not in finding.text for finding in result.findings)
    rendered = render_local_findings(result)
    assert "$750" in rendered
    assert len(original.text) > max(len(finding.text) for finding in result.findings)


@pytest.mark.asyncio
async def test_related_leave_passage_does_not_support_unmentioned_maternity_entitlement():
    original = source(
        "2. Annual leave\nFull-time employees receive 18 paid annual leave days per calendar year."
    )
    result = await select_local_evidence(
        "What is the company's paid maternity leave entitlement?", [original], FixedSemanticProvider(),
    )

    assert result.findings == []
    assert result.sufficient is False
    assert "18 paid annual leave days" not in render_local_findings(result)


@pytest.mark.asyncio
async def test_semantic_similarity_without_any_explicit_lexical_anchor_is_not_support():
    original = source("Global expatriate stipend guidance is reviewed annually.")
    result = await select_local_evidence(
        "What authorization is necessary before an employee performs duties in a foreign country?",
        [original], FixedSemanticProvider(),
    )

    assert result.findings == []
    assert result.sufficient is False


@pytest.mark.asyncio
async def test_foreign_country_paraphrase_has_local_anchor_and_selected_condition():
    original = source(
        "1. Hybrid work\nRemote work from another country requires advance written approval from HR and IT.\n"
        "Employees may work remotely up to two days per week with manager approval.", page=1,
    )
    result = await select_local_evidence(
        "What authorization is necessary before an employee performs their duties from a foreign country?",
        [original], FixedSemanticProvider(),
    )

    assert result.sufficient is True
    assert any("advance written approval from HR and IT" in finding.text for finding in result.findings)


@pytest.mark.asyncio
async def test_training_requirements_keep_the_tenure_and_prior_approval_conditions():
    original = source(
        "5. Professional development\nFull-time employees receive a $750 annual budget for approved training and exams.\n"
        "Employees become eligible after 90 calendar days of employment.\n"
        "Manager approval is required before enrollment. Unused funds do not carry over."
    )
    result = await select_local_evidence(
        "What are the eligibility and approval requirements for professional training?",
        [original], FixedSemanticProvider(),
    )

    text = render_local_findings(result)
    assert result.sufficient is True
    assert "90 calendar days of employment" in text
    assert "approval is required before enrollment" in text
    assert "unused funds do not carry over" not in text.lower()


@pytest.mark.asyncio
async def test_short_exclusion_is_kept_with_its_reimbursement_context():
    original = source(
        "3. Business travel and expenses\nA manager must approve all overnight business trips before booking.\n"
        "Meals are reimbursed up to $60 per day. Alcohol is excluded."
    )
    result = await select_local_evidence(
        "Are alcoholic beverages covered under the company's business travel meal allowance?",
        [original], ContextSemanticProvider(),
    )
    text = render_local_findings(result)
    assert result.sufficient is True
    assert "$60 per day" in text
    assert "Alcohol is excluded" in text
    assert "overnight business trips" not in text


@pytest.mark.asyncio
async def test_contextual_deadline_is_kept_but_unrelated_neighbor_is_not():
    original = source(
        "2. Annual leave\nEmployees may carry over up to five unused days. Carryover expires on March 31.\n"
        "A manager approval is required for travel bookings.\n"
        "3. Training\nUnused professional training funds do not carry over."
    )
    result = await select_local_evidence(
        "What happens to unused annual leave days and unused professional training funds at the end of the year?",
        [original], ContextSemanticProvider(),
    )
    text = render_local_findings(result)
    assert result.sufficient is True
    assert "five unused days" in text
    assert "March 31" in text
    assert "training funds do not carry over" in text
    assert "manager approval" not in text
