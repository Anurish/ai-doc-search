from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.core.config import get_settings
from app.rag.agent import add_evidence, research, verify_answer
from app.rag.gateway import Action, CloudGateway, CloudUnavailable
from app.rag.query_plan import corrective_query, question_parts, standalone_query
from app.retrieval.rerank import Reranker


def test_planning_is_bounded_and_rewrites_explicit_followups():
    assert question_parts("What is the cap and when does it renew?") == (
        "What is the cap", "when does it renew",
    )
    assert "prior benefit" in standalone_query("When does it renew?", "What is the prior benefit?")
    assert corrective_query("When does the benefit renew?") == "benefit renew"


async def test_second_stage_can_change_fused_order():
    first = {"id": "generic", "payload": {"content": "Payroll registry"}, "_rrf_score": 0.03}
    second = {"id": "specific", "payload": {"content": "Annual leave is 24 days"}, "_rrf_score": 0.01}
    ranked = await Reranker().rerank("annual leave", [first, second], 2)
    assert [item["id"] for item in ranked] == ["specific", "generic"]


def test_stronger_evidence_replaces_full_seed():
    doc = uuid4()
    weak = [
        {"chunk_id": str(i), "document_id": str(doc), "content": f"Unrelated details {i}. More words."}
        for i in range(6)
    ]
    strong = {"chunk_id": "new", "document_id": str(doc), "content": "Annual leave is 24 days. Fictional."}
    evidence = []
    add_evidence(evidence, weak, [doc], True, question="annual leave")
    add_evidence(evidence, [strong], [doc], True, question="annual leave")
    assert len(evidence) == 6
    assert evidence[0]["chunk_id"] == "new"


async def test_invalid_answer_gets_one_repair_with_current_context(monkeypatch):
    doc = uuid4()
    item = {"chunk_id": "a", "document_id": str(doc), "content": "Annual leave is 24 days. Fictional."}
    gateway = CloudGateway(get_settings().model_copy(update={"max_agent_iterations": 4}), True)
    choose = AsyncMock(side_effect=[
        Action(action="answer", claims=[{"text": "Annual leave is 99 days.", "source": 1,
                                        "quote": "Annual leave is 24 days."}]),
        Action(action="answer", claims=[{"text": "Annual leave is 24 days.", "source": 1,
                                        "quote": "Annual leave is 24 days."}]),
    ])
    monkeypatch.setattr(gateway, "choose", choose)
    answer = await research(gateway, "How much annual leave?", AsyncMock(return_value=[doc]),
                            AsyncMock(), seed=[item])
    assert answer.answer.text == "Annual leave is 24 days."
    assert choose.await_count == 2
    assert "Unverified numeric claim" in choose.await_args.args[0]["last_tool"]["status"]


def test_workspace_cloud_policy_is_opt_out_per_workspace():
    workspace_id = uuid4()
    settings = get_settings().model_copy(update={"cloud_blocked_workspaces": str(workspace_id)})
    assert not settings.allows_workspace_cloud(workspace_id)
    assert settings.allows_workspace_cloud(uuid4())


def test_same_number_with_wrong_unit_is_rejected():
    quote = "Coverage lasts 12 months."
    action = Action(action="answer", claims=[{
        "text": "Coverage lasts 12 years.", "source": 1, "quote": quote,
    }])
    with pytest.raises(CloudUnavailable, match="Unverified unit"):
        verify_answer(action, [{"content": quote}], {})


def test_compound_generation_cannot_drop_unanswered_part():
    quote = "The warranty lasts 12 months."
    action = Action(action="answer", claims=[{"text": quote, "source": 1, "quote": quote}])
    with pytest.raises(CloudUnavailable, match="cover every"):
        verify_answer(action, [{"content": quote}], {},
                      question="How long is the warranty and what is the receipt deadline?")



@pytest.mark.parametrize("consent", [False, True])
async def test_review_approval_and_cloud_consent_are_independent(monkeypatch, consent):
    from types import SimpleNamespace
    from unittest.mock import Mock

    from app.api.routes import workflows
    from app.api.schemas import WorkflowResumeRequest

    run = SimpleNamespace(
        id=uuid4(), organization_id=uuid4(), workspace_id=uuid4(),
        status="waiting_approval",
        state={"input": {"conversation_id": str(uuid4()), "question": "Fixture?", "mode": "agent"},
               "history": [{"node": "research_gate", "status": "waiting_approval"}]},
    )
    session = SimpleNamespace(refresh=AsyncMock(), add=Mock())
    monkeypatch.setattr(workflows, "research_clarification", AsyncMock(return_value=None))

    async def execute(*args, on_answer):
        assert args[3].allow_cloud is consent
        on_answer(SimpleNamespace(id=uuid4()))

    monkeypatch.setattr(workflows, "execute_chat_turn", execute)
    request = WorkflowResumeRequest(approved=True, **({"allow_cloud": True} if consent else {}))
    assert (await workflows.resume_research(run, request, object(), session)).status == "completed"


async def test_cumulative_cloud_budget_blocks_another_provider_request():
    pytest.importorskip("google.genai")
    settings = get_settings().model_copy(update={
        "llm_provider": "gemini", "gemini_api_key": "synthetic-test", "max_cloud_payload_bytes": 1024,
    })
    gateway = CloudGateway(settings, True, payload_bytes=1024)
    with pytest.raises(CloudUnavailable, match="Cloud data limit"):
        await gateway.choose({"question": "Fictional fixture"})
    assert gateway.requests == 0



def test_time_objective_requires_a_deadline_and_matches_paraphrases():
    from app.rag.objectives import objective_answer, research_objective

    objective = research_objective("After a laptop goes missing, how soon should IT be notified?")
    assert objective
    assert not objective.supports("Report a lost device to IT.")
    evidence = [{"content": "Report a lost or stolen company device to IT within one hour of discovering the loss."}]
    assert "within one hour" in objective_answer(objective, evidence).text


def test_approval_objective_requires_a_named_approver():
    from app.rag.objectives import research_objective

    objective = research_objective("Who must approve working remotely from a foreign country?")
    assert objective
    assert not objective.supports("Remote work from another country requires approval.")
    assert objective.supports("Remote work from another country requires advance written approval from HR and IT.")



def test_scenario_plan_keeps_separate_actions_and_excludes_prices_from_search():
    from app.rag.query_plan import scenario_objectives

    assert scenario_objectives(
        "I want to travel for fieldwork, purchase $260 of protective equipment and "
        "register for a $520 certification course. Prepare an action plan covering approvals and expenses."
    ) == ("travel for fieldwork", "purchase of protective equipment", "register for a certification course")


def test_scenario_calculator_requires_policy_provenance():
    from app.rag.agent import calculate
    from app.rag.gateway import CalculationJob

    job = CalculationJob(operation="subtract", operands=[260, 180])
    assert calculate(job, [{"content": "The policy cap is $180."}], scenario_values={260}) == 80
    assert calculate(job, [], scenario_values={260, 180}) is None



def test_local_scenario_dates_costs_and_citations_are_conditional():
    from uuid import uuid4

    from app.rag.scenarios import scenario_local_answer

    doc = uuid4()
    text = (
        "Fieldwork travel requires written approval from the director. "
        "Protective equipment requires supervisor approval and is reimbursed up to $180. "
        "Certification courses require manager approval. Members become eligible after 45 days. "
        "Approved certification courses are covered up to $400."
    )
    request = (
        "I joined 20 days ago. I want to travel for fieldwork, purchase $260 of protective equipment "
        "and register for a $520 certification course. Prepare an action plan for costs and approvals."
    )
    result = scenario_local_answer(request, [{
        "document_id": str(doc), "chunk_id": "fictional", "content": text,
    }], [doc])
    assert "$80.00" in result.text and "$120.00" in result.text
    assert "25 more calendar days" in result.text
    assert "If eligible and approved" in result.text
    assert "$780.00" in result.financial_summary
    assert "$200.00" in result.financial_summary
    assert "$600.00" in result.financial_summary
    assert result.sources and "director" in result.text


    assert result.complete
    assert {calculation.operation for calculation in result.calculations} == {"remaining_days", "capped_cost"}
    incomplete = scenario_local_answer(request, [{
        "document_id": str(doc), "chunk_id": "fictional",
        "content": text.replace("Fieldwork travel requires written approval from the director. ", ""),
    }], [doc])
    assert not incomplete.complete


def test_provider_validates_only_the_selected_action_parameters():
    import json

    from app.rag.gateway import CloudGateway, InvalidResearchAction

    jobs = [{"operation": "min", "operands": [450, 300]}]
    for provider in ("Groq", "Gemini"):
        answer = CloudGateway._parse_action(json.dumps({
            "action": "answer", "calculator_jobs": jobs,
        }), provider)
        assert answer.action == "answer" and not answer.calculator_jobs
        with pytest.raises(InvalidResearchAction, match="calculator_jobs"):
            CloudGateway._parse_action(json.dumps({
                "action": "calculator", "calculator_jobs": jobs,
            }), provider)


@pytest.mark.asyncio
async def test_typed_research_requires_exact_premises_and_a_complete_separate_review():
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from uuid import uuid4

    from app.rag.agent import ClaimRejected, CloudUnavailable, validate_reasoned_answer
    from app.rag.gateway import Action, Claim, EvidenceCitation, ReviewIssue

    audit = "Slate fails closed during a partition."
    policy = "Regulated tenants require authorization consistency."
    source = [{"content": text, "chunk_id": str(uuid4()), "document_id": str(uuid4())}
              for text in (audit, policy)]
    claim = Claim(kind="recommendation", text="Prefer Slate for regulated tenants.",
                  source=1, quote=audit, citations=[EvidenceCitation(source=2, quote=policy)])
    draft = Action(action="answer", claims=[claim])
    question = "What should regulated tenants deploy?"
    objectives = ["Recommend a deployment option based on the policy and audit."]
    reviewer = SimpleNamespace(choose=AsyncMock(return_value=Action(
        action="review", reviewed_claims=[1], covered_objectives=[1],
    )))
    answer = await validate_reasoned_answer(reviewer, draft, source, question, objectives, {})
    assert "Prefer Slate" in answer.text
    assert len(answer.sources) == 2
    assert reviewer.choose.call_args.args[0]["claims"][0]["premises"] == [1, 2]
    assert reviewer.choose.call_args.args[0]["premises"] == {1: audit, 2: policy}
    reviewer.choose.return_value = Action(action="review", reviewed_claims=[1], issues=[
        ReviewIssue(claim=1, reason="Missing comparison evidence", remedy="retrieve"),
    ])
    with pytest.raises(ClaimRejected) as rejection:
        await validate_reasoned_answer(reviewer, draft, source, question, objectives, {})
    assert rejection.value.index == 1 and rejection.value.remedy == "retrieve"
    reviewer.choose.return_value = Action(action="review", reviewed_claims=[1])
    with pytest.raises(CloudUnavailable, match="incomplete objective coverage"):
        await validate_reasoned_answer(reviewer, draft, source, question, objectives, {})
    reviewer.choose.reset_mock()
    claim.citations[0].quote = "Uncited claim"
    with pytest.raises(ClaimRejected, match="does not match evidence"):
        await validate_reasoned_answer(reviewer, draft, source, question, objectives, {})
    reviewer.choose.assert_not_awaited()
    claim.citations[0].quote = policy
    claim.text = "Slate guarantees consistency and has lower latency."
    with pytest.raises(ClaimRejected, match="Absolute certainty"):
        await validate_reasoned_answer(reviewer, draft, source, question, objectives, {})
    claim.text = "Slate has lower latency."
    with pytest.raises(ClaimRejected, match="Relative magnitude"):
        await validate_reasoned_answer(reviewer, draft, source, question, objectives, {})
    reviewer.choose.assert_not_awaited()


@pytest.mark.asyncio
async def test_planned_research_repairs_a_rejected_multisource_conclusion():
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from uuid import uuid4

    from app.rag.agent import research
    from app.rag.gateway import Action, Claim, EvidenceCitation, ReviewIssue

    ids = [uuid4(), uuid4()]
    hits = [
        {"content": text, "document_id": str(doc_id), "chunk_id": str(doc_id)}
        for doc_id, text in zip(ids, [
            "The equipment tests succeeded only at room temperature.",
            "The operating standard requires successful testing at freezing temperatures.",
        ], strict=True)
    ]
    responses = iter([
        Action(action="hybrid_search", query="operating temperature standard",
               objectives=["Assess temperature testing against the operating standard"]),
        Action(action="answer", claims=[Claim(
            kind="recommendation", text="Approve immediate deployment.", source=1,
            citations=[EvidenceCitation(source=2)],
        )]),
        Action(action="review", reviewed_claims=[1], issues=[
            ReviewIssue(claim=1, reason="Freezing tests have not been evidenced", remedy="revise"),
        ]),
        Action(action="answer", claims=[Claim(
            kind="recommendation", text="Defer deployment pending freezing-temperature testing.",
            source=1, citations=[EvidenceCitation(source=2)],
        )]),
        Action(action="review", reviewed_claims=[1], covered_objectives=[1]),
    ])
    gateway = SimpleNamespace(
        settings=SimpleNamespace(agent_timeout=5, redact_cloud_text=True, max_agent_iterations=4),
        requests=0, tokens=0, tool_trace=[],
    )

    async def choose(payload):
        gateway.requests += 1
        if gateway.requests == 4:
            assert payload["correction"]["claim"] == 1
            assert payload["correction"]["remedy"] == "revise"
        return next(responses)

    gateway.choose = choose
    search = AsyncMock(return_value=hits[1:])
    result = await research(gateway, "Can we deploy the equipment outdoors?",
                            AsyncMock(return_value=ids), search, seed=hits[:1], plan_research=True)
    search.assert_awaited_once_with("operating temperature standard", "hybrid", ids)
    assert result.answer.text == "- Defer deployment pending freezing-temperature testing."
    assert len(result.answer.sources) == 2
    assert result.requests == 5


@pytest.mark.parametrize("provider", ["Groq", "Gemini"])
@pytest.mark.asyncio
async def test_quota_keeps_only_independently_reviewed_findings(provider):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from uuid import uuid4

    from app.rag.agent import CloudUnavailable, research
    from app.rag.gateway import Action, Claim

    doc = uuid4()
    evidence = {"content": "Samples remained stable under refrigeration.", "document_id": str(doc),
                "chunk_id": str(doc)}
    draft = Action(action="answer", objectives=["Assess sample storage"], claims=[
        Claim(kind="fact", source=1, text="Samples remained stable under refrigeration."),
        Claim(kind="fact", source=1, text="Refrigeration guarantees stability forever."),
    ])
    gateway = SimpleNamespace(
        settings=SimpleNamespace(agent_timeout=5, redact_cloud_text=True, max_agent_iterations=4),
        requests=0, tokens=0, tool_trace=[], answer_provider=provider.lower(),
    )

    async def choose(payload):
        gateway.requests += 1
        if gateway.requests == 1:
            return draft
        if gateway.requests == 2:
            assert [claim["index"] for claim in payload["claims"]] == [1]
            return Action(action="review", reviewed_claims=[1])
        assert "Samples remained stable" in payload["correction"]["verified_findings"]
        raise CloudUnavailable(f"{provider} rate limit or quota reached")

    gateway.choose = choose
    result = await research(gateway, "Assess sample storage conditions.", AsyncMock(return_value=[doc]),
                            AsyncMock(), seed=[evidence], plan_research=True)
    assert result.answer.text.startswith("Partial answer")
    assert "Samples remained stable" in result.answer.text
    assert "forever" not in result.answer.text
    assert result.partial_reason == f"{provider} rate limit or quota reached"
    assert result.provider == provider.lower()
    assert result.requests == 3
