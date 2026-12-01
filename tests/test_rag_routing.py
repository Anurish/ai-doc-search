from datetime import datetime, timezone
from types import SimpleNamespace

from app.rag.routing import classify_query, format_document_metadata


def test_query_routing_classifies_all_request_types() -> None:
    assert classify_query("Hello!") == "greeting"
    assert classify_query("What can you do?") == "general"
    assert classify_query("How many documents are uploaded?") == "metadata"
    assert classify_query("Hey, list the PDF filenames") == "metadata"
    assert classify_query("What was the revenue in the report?") == "document"


def test_metadata_formatting_includes_count_names_and_dates() -> None:
    document = type(
        "Document",
        (),
        {
            "original_filename": "annual-report.pdf",
            "created_at": datetime(2026, 11, 20, 10, 30, tzinfo=timezone.utc),
        },
    )()

    assert "1 document" in format_document_metadata("How many documents?", [document])
    assert "annual-report.pdf" in format_document_metadata("List filenames", [document])
    assert "2026-11-20" in format_document_metadata("When were the documents uploaded?", [document])


def test_content_questions_are_not_intercepted_by_greetings_or_metadata() -> None:
    assert classify_query("Hey, what is the revenue?") == "document"
    assert classify_query("What is EBITDA?") == "document"
    assert classify_query("What date does this document say the agreement ends?") == "document"
    assert classify_query("How many documents mention Acme?") == "document"
    assert classify_query("Hey there can you tell me PDF name?") == "metadata"


def test_metadata_counts_only_the_requested_file_type() -> None:
    documents = [
        SimpleNamespace(original_filename="report.PDF"),
        SimpleNamespace(original_filename="payments.csv"),
    ]
    question = "How many PDFs are uploaded?"
    assert classify_query(question) == "metadata"
    assert format_document_metadata(question, documents) == "There is 1 PDF file in this workspace."



def test_simple_arithmetic_routes_away_from_document_retrieval():
    from app.rag.routing import arithmetic_answer, classify_query

    assert classify_query("what is 2+2") == "arithmetic"
    assert arithmetic_answer("what is 2+2") == "4"
    assert arithmetic_answer("Calculate 1.2 * 2?") == "2.4"
    assert arithmetic_answer("What is 3/0?") == "Division by zero is undefined."
    assert classify_query("What is 2+2 in the policy?") == "document"



def test_greeting_variants_do_not_trigger_retrieval():
    for greeting in ("hi,hello", "Hi, DocuMind!", "Hello \U0001f44b", "Hey, how are you doing?"):
        assert classify_query(greeting) == "greeting"
    assert classify_query("Hi, hello, summarize my policy") == "document"
    assert classify_query("Hello there, how many files are uploaded?") == "metadata"
