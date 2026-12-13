from datetime import UTC, date, datetime

import pytest

from app.api.schemas import ChatRequest
from app.research.temporal import resolve_scope


@pytest.mark.parametrize(("expression", "expected"), [
    ("on July 1st, 2024?", "2024-07-01"), ("on 1 Jul 2024", "2024-07-01"),
    ("on 2031-07-12", "2031-07-12"), ("currently", "2028-03-01"),
    ("yesterday", "2028-02-29"), ("tomorrow", "2028-03-02"),
    ("2 weeks ago", "2028-02-16"), ("in 3 months", "2028-06-01"),
    ("next year", "2029-03-01"),
])
def test_question_date(expression, expected):
    scope = resolve_scope(ChatRequest(question=expression, utc_offset_minutes=330),
                          datetime(2028, 2, 29, 22, tzinfo=UTC))
    assert scope.day == date.fromisoformat(expected)


def test_comparison_and_manual_precedence():
    assert resolve_scope(ChatRequest(question="Compare today and July 1, 2022")).comparison
    assert resolve_scope(ChatRequest(question="Across versions how did rates change?")).day is None
    manual = resolve_scope(ChatRequest(question="On June 1, 2031?", effective_on=date(2032, 1, 1)))
    assert manual.day == date(2032, 1, 1) and manual.warning
    assert resolve_scope(ChatRequest(question="On June 1, 2031?", mode="basic")).day is None


@pytest.mark.asyncio
async def test_conflicting_numeric_clauses_are_not_sufficient():
    from uuid import uuid4
    from app.api.routes.retrieval import Source
    from app.research.local_evidence import select_local_evidence, render_local_findings

    sources = [
        Source(source_id=uuid4(), document_id=uuid4(), document_name="Terms",
               text=f"Standard workstation credit is limited to USD {amount} per year.",
               page=1, section=None, position=0)
        for amount in (317, 428)
    ]
    evidence = await select_local_evidence("What is the standard workstation credit?", sources, None)
    assert evidence.conflict and not evidence.sufficient
    assert all(str(n) in render_local_findings(evidence) for n in (317, 428))


@pytest.mark.asyncio
async def test_revisions_retain_repeated_findings_and_wrapped_deadlines():
    from uuid import uuid4
    from app.api.routes.retrieval import Source
    from app.research.local_evidence import select_local_evidence, render_local_findings

    sources = [
        Source(source_id=uuid4(), document_id=uuid4(), document_name="Terms",
               text=f"1. Access\nAccess expires before\nApril {day} of the following year. The cutoff is excluded.",
               page=1, section=None, position=0)
        for day in (6, 8, 12)
    ]
    evidence = await select_local_evidence("Compare access cutoff dates", sources, None, comparison=True)
    answer = render_local_findings(evidence)
    assert all(f"before April {n}" in answer for n in (6, 8, 12))
    assert answer.count("1. Access:") == 3
