from uuid import uuid4

import pytest

from app.api.routes.conversations import _is_overview
from app.models.documents import Document
from app.rag.scope import resolve_document_scope


def document(name: str, status: str = "completed") -> Document:
    return Document(id=uuid4(), original_filename=name, status=status)


@pytest.mark.parametrize("filename", ["JANE_RÉSUMÉ.PDF", "JaneDoeResume.pdf", "JANE-CV.pdf"])
def test_read_named_resume_resolves_an_overview_without_tax_chunks(filename):
    resume, tax = document(filename), document("2024-tax-return.pdf")
    scope = resolve_document_scope("only read me the resume pdf", [tax, resume], None, [tax.id])
    assert scope.document_ids == [resume.id]
    assert scope.clarification is None
    assert _is_overview(scope.question, scope.document_ids)


def test_resume_factual_question_and_unqualified_followups_keep_their_intent():
    resume, tax = document("Ada Résumé.pdf"), document("tax return.pdf")
    scope = resolve_document_scope("What skills are on my résumé?", [tax, resume], None, [])
    assert scope.document_ids == [resume.id]
    assert not _is_overview(scope.question, scope.document_ids)
    followup = resolve_document_scope("What about education?", [tax, resume], None, scope.document_ids)
    assert followup.document_ids == [resume.id]
    topical = resolve_document_scope("Which tools did they use at work?", [tax, resume], None, [resume.id])
    assert topical.document_ids == [resume.id] and not topical.clarification
    assert resolve_document_scope("What about education?", [tax, resume], [], [tax.id]).document_ids == []


def test_ambiguous_missing_and_unavailable_sources_never_broaden_retrieval():
    resume, cv, tax = document("Jane resume.pdf"), document("Sam CV.pdf"), document("tax.pdf")
    docs = [tax, cv, resume]
    ambiguous = resolve_document_scope("read the resume pdf", docs, None, [])
    assert all(doc.original_filename in ambiguous.clarification for doc in (resume, cv))
    missing = resolve_document_scope("read absent.pdf", docs, None, [tax.id])
    assert "couldn't find" in missing.clarification
    conflict = resolve_document_scope("read the resume pdf", docs, [tax.id], [])
    assert "selected sources" in conflict.clarification
    gone = resolve_document_scope("How much?", [tax], None, [resume.id])
    assert gone.clarification and gone.document_ids == [resume.id]
    cv.status = "processing"
    assert "still processing" in resolve_document_scope("read Sam CV.pdf", docs, None, []).clarification


def test_literal_filenames_are_exact_even_when_two_files_have_synonymous_stems():
    resume, cv = document("resume.pdf"), document("cv.pdf")
    docs = [resume, cv]
    assert resolve_document_scope("read CV.pdf", docs, None, []).document_ids == [cv.id]
    both = resolve_document_scope("read resume.pdf and cv.pdf", docs, None, [])
    assert both.document_ids == [resume.id, cv.id]
    one = resolve_document_scope("read resume.pdf, not the cv.pdf", docs, None, [])
    assert one.document_ids == [resume.id]


def test_generic_singular_requires_a_choice_when_several_files_match():
    names = [document("abc.pdf"), document("xyz.pdf")]
    many = resolve_document_scope("Read the PDF", names, None, [])
    assert many.clarification and not many.document_ids
    assert resolve_document_scope("Read the PDF", names[:1], None, []).document_ids == [names[0].id]


def test_extensionless_directive_clarifies_unmatched_names_and_can_read_partial_stems():
    report = document("Company forecast 2025.pdf")
    missing = resolve_document_scope("only read me the budget", [report], None, [])
    assert missing.clarification and "budget" in missing.clarification
    known = resolve_document_scope("Read the forecast", [report], None, [])
    assert known.document_ids == [report.id] and not known.clarification
    bare = resolve_document_scope("Company forecast 2025.pdf", [report], None, [])
    assert bare.document_ids == [report.id] and _is_overview(bare.question, bare.document_ids)


@pytest.mark.parametrize("question", ["what are the main points?", "summarize it", "give me a summary"])
def test_broad_scoped_followups_use_overview_samples(question):
    assert _is_overview(question, [uuid4()])
    assert not _is_overview("what are the main points about dividend income?", [uuid4()])



@pytest.mark.parametrize("name", [
    "Cedarworks-Company-Policy.pdf\u201d",
    "\u201cCedarworks-Company-Policy.pdf\u201d",
    '"Cedarworks-Company-Policy.pdf".',
])
def test_quoted_filename_preserves_overview_intent(name):
    policy = document("Cedarworks-Company-Policy.pdf")
    scope = resolve_document_scope(f"Summarize {name}", [policy], [policy.id], [])
    assert scope.clarification is None
    assert scope.document_ids == [policy.id]
    assert _is_overview(scope.question, scope.document_ids)



def test_summary_with_bare_extra_line_asks_what_to_do():
    from app.api.routes.conversations import resolve_chat_scope

    policy = document("Cedarworks-Company-Policy.pdf")
    question = "Summarize Cedarworks-Company-Policy.pdf"
    scope = resolve_chat_scope(question + "\nDDocuMind", [policy], [policy.id], [])
    assert scope.clarification and "ignore the extra line" in scope.clarification
    for text in (question, question + "\nFocus on annual leave."):
        assert resolve_chat_scope(text, [policy], [policy.id], []).clarification is None
