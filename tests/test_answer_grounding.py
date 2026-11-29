import json

import httpx
import pytest

from app.rag.providers import FixedAnswerProvider, GeminiAnswerProvider
from app.retrieval.relevance import validate_relevant_chunks


async def test_generic_read_instruction_cannot_turn_tax_fragment_into_a_fact():
    question = "only read me the resume pdf"
    evidence = [{"content": "on dividend (available only if"}]
    assert validate_relevant_chunks(question, evidence) == []
    result = await FixedAnswerProvider().generate_grounded("", evidence, question)
    assert "couldn't identify" in result.text
    assert result.sources == []


async def test_factual_answer_cites_only_matching_passage_and_keeps_wrapped_amount():
    result = await FixedAnswerProvider().generate_grounded("", [
        {"content": "The annual meeting is in June.", "document_name": "calendar.pdf"},
        {"content": "Terms and conditions.\nThe annual fee is\n125 dollars.\nOther charges may apply.",
         "document_name": "contract.pdf"},
    ], "What is the annual fee on page 2?")
    assert result.text == "The annual fee is 125 dollars."
    assert [(s["document_name"], s["excerpt"]) for s in result.sources] == [
        ("contract.pdf", "The annual fee is 125 dollars.")
    ]


async def test_extractor_does_not_substitute_the_wrong_year():
    result = await FixedAnswerProvider().generate_grounded("", [
        {"content": "Acme revenue was 125 dollars in 2024."},
    ], "What was Acme revenue in 2023?")
    assert result.sources == []


async def test_scoped_followup_preserves_the_fact_when_the_name_is_on_another_line():
    result = await FixedAnswerProvider().generate_grounded("", [
        {"content": "Morgan Rivera\nBuilt Python pipelines and PostgreSQL reporting systems."},
    ], "What systems did Morgan build?")
    assert result.text == "Built Python pipelines and PostgreSQL reporting systems."
    assert [source["excerpt"] for source in result.sources] == [result.text]


async def test_section_question_uses_its_values_and_excludes_neighbouring_sections():
    result = await FixedAnswerProvider().generate_grounded("", [
        {"content": "Skills\nPython, SQL\nEducation\nBachelor of Science"},
    ], "What are their skills?")
    assert result.text == "- Python, SQL"
    assert [source["excerpt"] for source in result.sources] == ["Python, SQL"]


async def test_conflicting_fees_keep_both_quotes_instead_of_silently_choosing_one():
    result = await FixedAnswerProvider().generate_grounded("", [
        {"content": "Annual fee: $125."}, {"content": "Annual fee: $300."},
    ], "What is the annual fee?")
    assert "$125" in result.text and "$300" in result.text
    assert len(result.sources) == 2


@pytest.mark.parametrize("points, expected", [
    ([{"text": "The fee is 125 dollars.", "source": 2, "quote": "Annual fee: 125 dollars."}],
     "The fee is 125 dollars."),
    ([], "couldn't identify"),
    ([{"text": "The fee is 250 dollars.", "source": 2, "quote": "Annual fee: 125 dollars."}], None),
    ([{"text": "The fee is 125 dollars.", "source": 1, "quote": "Annual fee: 125 dollars."}], None),
    ([{"text": "The fee is 125 dollars.", "source": 8, "quote": "Annual fee: 125 dollars."}], None),
    ([{"text": "The fee is 125 dollars.", "source": 2, "quote": "The annual fee is just 125 dollars."}], None),
])
async def test_model_grounding_checks_source_and_quote_before_attaching_it(monkeypatch, points, expected):
    def respond(request):
        body = json.loads(request.content)
        assert body["generationConfig"]["responseMimeType"] == "application/json"
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [
            {"text": json.dumps({"points": points})}
        ]}}]})

    client = httpx.AsyncClient
    monkeypatch.setattr("app.rag.providers.httpx.AsyncClient", lambda **kw: client(
        transport=httpx.MockTransport(respond), **kw
    ))
    provider = GeminiAnswerProvider(api_key="test")
    evidence = [
        {"content": "Opening hours are 9 to 5."},
        {"content": "Annual fee:\n125 dollars.\nAdditional terms apply."},
    ]
    if expected is None:
        with pytest.raises(RuntimeError):
            await provider.generate_grounded("", evidence, "What is the fee?")
        return
    result = await provider.generate_grounded("", evidence, "What is the fee?")
    assert expected in result.text
    assert [item["excerpt"] for item in result.sources] == [point["quote"] for point in points]
