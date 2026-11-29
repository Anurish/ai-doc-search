from pathlib import Path

from pypdf import PdfReader

from app.rag.totals import answer_total, total_parts


QUESTION = (
    "How much can a full-time employee claim for home-office equipment and "
    "approved training in total, assuming both benefits are available and approved?"
)


def policy_page() -> dict:
    pdf = Path(__file__).resolve().parents[1] / "samples" / "Cedarworks-Company-Policy.pdf"
    return {"chunk_id": "policy-p2", "page_number": 2,
            "content": PdfReader(pdf).pages[1].extract_text()}


def test_policy_total_preserves_both_quotes_even_in_the_same_chunk():
    parts = total_parts(QUESTION)
    assert parts == ("home-office equipment", "approved training")
    page = policy_page()
    result = answer_total(parts, ([page], [page]))
    assert "$300 + $750 = $1,050" in result.text
    assert "every 24 months" in result.text and "annual budget" in result.text
    assert len(result.sources) == 1 and result.sources[0]["page_number"] == 2
    assert "$300" in result.sources[0]["excerpt"] and "$750" in result.sources[0]["excerpt"]


def test_policy_total_returns_partial_evidence_and_withholds_total():
    parts = total_parts(QUESTION)
    page = policy_page()
    result = answer_total(parts, ([page], []))
    assert "could not verify a limit for approved training" in result.text
    assert "$300" in result.text and "$1,050" not in result.text
    assert len(result.sources) == 1


def test_shared_cap_is_not_counted_twice():
    item = {"chunk_id": "shared", "content": "Employees have a $300 combined budget for equipment and training."}
    result = answer_total(("equipment", "training"), ([item], [item]))
    assert "could not verify a separate amount for training" in result.text
    assert "= $600" not in result.text



def test_decimal_amounts_at_sentence_end_keep_cents():
    equipment = {"chunk_id": "a", "content": "The equipment budget is $1,250.50."}
    training = {"chunk_id": "b", "content": "The training budget is $75.25."}
    result = answer_total(("equipment", "training"), ([equipment], [training]))
    assert "$1,250.50 + $75.25 = $1,325.75" in result.text


def test_conflicting_limits_do_not_produce_a_total():
    equipment = [{"chunk_id": "a", "content": "The equipment budget is $300."},
                 {"chunk_id": "b", "content": "The equipment budget is $500."}]
    training = [{"chunk_id": "c", "content": "The training budget is $750."}]
    result = answer_total(("equipment", "training"), (equipment, training))
    assert "conflicting amounts for equipment" in result.text
    assert "$750" in result.text and "Combined amount:" not in result.text
