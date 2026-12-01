
import pytest

from app.rag.providers import FixedAnswerProvider
from app.rag.agent import verify_answer
from app.rag.gateway import Action, CloudUnavailable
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
    ([], None),
    ([{"text": "The fee is 250 dollars.", "source": 2, "quote": "Annual fee: 125 dollars."}], None),
    ([{"text": "The fee is 125 dollars.", "source": 1, "quote": "Annual fee: 125 dollars."}], None),
    ([{"text": "The fee is 125 dollars.", "source": 8, "quote": "Annual fee: 125 dollars."}], None),
    ([{"text": "The fee is 125 dollars.", "source": 2, "quote": "The annual fee is just 125 dollars."}], None),
])
async def test_model_grounding_checks_source_and_quote_before_attaching_it(points, expected):
    action = Action(action="answer", claims=points)
    evidence = [
        {"content": "Opening hours are 9 to 5."},
        {"content": "Annual fee:\n125 dollars.\nAdditional terms apply."},
    ]
    if expected is None:
        with pytest.raises(CloudUnavailable):
            verify_answer(action, evidence, {})
        return
    result = verify_answer(action, evidence, {})
    assert expected in result.text
    assert [item["excerpt"] for item in result.sources] == [point["quote"] for point in points]



@pytest.mark.parametrize("question", ["PROFESSIONAL SUMMARY", "tell me professional summary"])
async def test_professional_summary_stops_at_skills_heading(question):
    evidence = [
        {"document_id": "a", "page_number": 1, "content": "PROFESSIONAL SUMMARY\nExperienced engineer."},
        {"document_id": "a", "page_number": 1, "content": "Builds reliable APIs.\nTECHNICAL SKILLS\nPython"},
    ]
    result = await FixedAnswerProvider().generate_grounded(
        "Respond with concise bullet points.", evidence, question,
    )
    assert result.text == "- Experienced engineer.\n- Builds reliable APIs."
    assert len(result.sources) == 2



def test_project_skill_comparison_only_cites_explicit_matches_in_the_same_document():
    from app.rag.providers import compare_project_skills
    from app.retrieval.sections import requested_headings, section_chunks

    chunks = [
        {"document_id": "a", "content": "TECHNICAL SKILLS\nLanguages: Python, Rust"},
        {"document_id": "a", "content": "KEY PROJECTS\nBuilt a Python service.\nEDUCATION\nRust course"},
        {"document_id": "b", "content": "PROJECTS\nRust command-line tool."},
    ]
    skills = section_chunks(chunks, requested_headings("technical skills"))
    projects = section_chunks(chunks, requested_headings("projects"))
    answer = compare_project_skills(skills, projects)
    assert answer and "Built a Python service." in answer.text
    assert "Rust" not in answer.text
    assert len(answer.sources) == 2



def test_project_skill_comparison_suppresses_chunk_overlap_and_formats_separator():
    from app.rag.providers import compare_project_skills

    skills = [{"document_id": "a", "content": "Languages: Python"}]
    projects = [
        {"document_id": "a", "content": "Cedar Dashboard built a Python reporting service."},
        {"document_id": "a", "content": "Built a Python reporting service."},
    ]
    answer = compare_project_skills(skills, projects)
    assert answer is not None
    assert answer.text.splitlines()[1:] == [
        "- Python: Cedar Dashboard built a Python reporting service."
    ]



def test_comparison_label_is_verified_and_used_as_a_prefix():
    evidence = [{"content": "Cedar Dashboard used Python for reporting."}]
    quote = "Cedar Dashboard used Python for reporting."
    verified = Action(action="answer", claims=[
        {"label": "Cedar Dashboard", "text": "Used Python for reporting.",
         "source": 1, "quote": quote},
    ])
    assert verify_answer(verified, evidence, {}).text == "Cedar Dashboard: Used Python for reporting."
    verified.claims[0].label = "An invented project"
    with pytest.raises(CloudUnavailable, match="Unverified comparison label"):
        verify_answer(verified, evidence, {})



async def test_carryover_expiry_matches_policy_wording():
    evidence = [{
        "content": "Cedarworks Company Policy\nEmployees may carry over up to five unused days. Carryover expires on March 31.",
    }]
    answer = await FixedAnswerProvider().generate_grounded(
        "", evidence, "When does carried-over leave expire?",
    )
    assert answer.text == "Carryover expires on March 31."
    assert answer.sources[0]["excerpt"] == answer.text


def test_related_passages_rank_relevant_text_and_remove_repeated_page_titles():
    from app.rag.providers import related_semantic_passages

    result = related_semantic_passages([
        {"content": "Cedarworks Company Policy\nEmployees become eligible after 90 calendar days.",
         "_semantic_match": True},
        {"content": "Cedarworks Company Policy\nCarryover expires on March 31.",
         "_semantic_match": True},
    ], "When does carried-over leave expire?")
    assert result is not None
    assert result.text.splitlines()[1] == "- Carryover expires on March 31."
    assert "Cedarworks Company Policy" not in result.text



async def test_missing_benefit_abstains_without_showing_unrelated_passages():
    from app.rag.providers import related_semantic_passages

    question = "Does the company offer paid parental leave?"
    evidence = [{"content": "Full-time employees receive 18 paid annual leave days per calendar year.",
                 "_semantic_match": True}]
    answer = await FixedAnswerProvider().generate_grounded("", evidence, question)
    assert "couldn't verify this benefit" in answer.text
    assert answer.sources == [] and related_semantic_passages(evidence, question) is None


@pytest.mark.parametrize("claim", [
    "The policy does not specify paid parental leave.",
    "The company offers paid parental leave.",
])
def test_cloud_rejects_unrelated_quote_for_benefit_presence_or_absence(claim):
    quote = "Full-time employees receive 18 paid annual leave days per calendar year."
    action = Action(action="answer", claims=[{"text": claim, "quote": quote, "source": 1}])
    with pytest.raises(CloudUnavailable):
        verify_answer(action, [{"content": quote}], {}, question="Does the company offer paid parental leave?")


async def test_benefit_answer_cites_explicit_rule():
    quote = "Full-time employees receive six weeks of paid parental leave."
    question = "Does the company offer paid parental leave?"
    answer = await FixedAnswerProvider().generate_grounded("", [{"content": quote}], question)
    assert answer.text == quote and answer.sources[0]["excerpt"] == quote



def test_strict_fallback_keeps_topic_matched_context_only():
    from app.rag.providers import related_semantic_passages

    evidence = [
        {"content": "Remote work abroad requires written approval from HR and IT."},
        {"content": "A manager must approve equipment purchases before they are made.", "_semantic_match": True},
    ]
    result = related_semantic_passages(
        evidence, "Why does the policy require remote work abroad approval?", require_topic_match=True,
    )
    assert result and "couldn't verify" in result.text
    assert "remote work abroad" in result.text.lower()
    assert "equipment" not in result.text.lower()



def test_application_authorization_is_not_a_document_claim():
    from app.rag.agent import verify_answer
    from app.rag.gateway import Action, CloudUnavailable

    quote = "Remote work requires manager approval."
    evidence = [{"content": quote}]
    for text, reason in (
        ("I cannot access documents outside this workspace.", "handled by the server"),
        ("The policy does not mention sick leave.", "absence claim"),
    ):
        action = Action(action="answer", claims=[{"text": text, "source": 1, "quote": quote}])
        with pytest.raises(CloudUnavailable, match=reason):
            verify_answer(action, evidence, {})



def test_policy_overview_heading_cannot_replace_qualified_evidence():
    quote = "Full-time employees may work remotely up to two days per week with manager approval."
    decision = Action(action="answer", claims=[{
        "label": "Remote work restrictions", "text": "May work remotely up to two days per week.",
        "source": 1, "quote": quote,
    }])
    evidence = [{"content": quote}]
    answer = verify_answer(decision, evidence, {}, question="Explain the complete remote work policy.")
    assert answer.text == quote
    with pytest.raises(CloudUnavailable, match="Unverified comparison label"):
        verify_answer(decision, evidence, {}, question="Compare the remote work policies.")



def test_eligibility_negative_requires_a_cited_threshold_and_current_tenure():
    quote = "Employees become eligible after 90 calendar days of employment."
    evidence = [{"content": "Training. " + quote}]
    scenario = (
        "I joined 60 days ago. I want to purchase a laptop and enroll in training. "
        "Prepare an action plan for eligibility."
    )
    from app.rag.agent import eligibility_wait
    assert eligibility_wait(scenario, quote) == (60, 90, 30)
    # Use an exact policy excerpt that covers both action scopes in the positive case.
    evidence = [{"content": "Laptop purchases and training: Employees become eligible after 90 calendar days."}]
    quote = evidence[0]["content"]
    decision = Action(action="answer", claims=[{
        "source": 1, "quote": quote, "text": "At 60 days you are not yet eligible for training.",
    }])
    assert "30 calendar days remain" in verify_answer(decision, evidence, {}, question=scenario).text
    with pytest.raises(CloudUnavailable, match="Unverified negative claim"):
        verify_answer(decision, evidence, {}, question=scenario.replace("60 days", "100 days"))
    decision.claims[0].text = "You are not yet eligible for training and cannot buy a laptop."
    with pytest.raises(CloudUnavailable, match="Unverified negative claim"):
        verify_answer(decision, evidence, {}, question=scenario)
