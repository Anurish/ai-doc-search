from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.core.config import get_settings
from app.rag.agent import calculate, research
from app.rag.gateway import Action, CloudGateway, CloudUnavailable
from app.retrieval.qdrant import collection_name


def test_collections_isolate_models_with_equal_dimensions():
    assert len({collection_name(384), collection_name(384, "local:a"),
                collection_name(384, "local:b")}) == 3


async def test_gateway_rejects_request_without_consent():
    settings = get_settings().model_copy(update={"llm_provider": "gemini", "gemini_api_key": "fake"})
    gateway = CloudGateway(settings, False)
    with pytest.raises(CloudUnavailable, match="disabled"):
        await gateway.choose({"question": "Test"})
    assert gateway.requests == 0


async def test_agent_refines_search_and_cites_authorized_evidence(monkeypatch):
    doc = uuid4()
    gateway = CloudGateway(get_settings(), True)
    choose = AsyncMock(side_effect=[
        Action(action="keyword_search", query="fees"),
        Action(action="semantic_search", query="annual subscription charges"),
        Action(action="answer", claims=[{
            "text": "The annual charge is 125 dollars.", "source": 1,
            "quote": "Annual charge: 125 dollars.",
        }]),
    ])
    monkeypatch.setattr(gateway, "choose", choose)
    search = AsyncMock(side_effect=[[], [{
        "chunk_id": str(uuid4()), "document_id": str(doc),
        "content": "Annual charge: 125 dollars. Contact jane@example.com for details.",
    }]])
    result = await research(gateway, "What is the annual charge?", AsyncMock(return_value=[doc]), search)
    assert search.await_args_list[0].args == ("fees", "basic", [doc])
    assert search.await_args_list[1].args == ("annual subscription charges", "semantic", [doc])
    assert "125 dollars" in result.answer.text and len(result.answer.sources) == 1
    assert "jane@example.com" not in str(choose.await_args)


async def test_agent_limits_duplicate_calls_and_rejects_unknown_document(monkeypatch):
    gateway = CloudGateway(get_settings(), True)
    duplicate = Action(action="search_document", query="fee", document="D9")
    monkeypatch.setattr(gateway, "choose", AsyncMock(side_effect=[duplicate] * 4))
    search = AsyncMock()
    with pytest.raises(CloudUnavailable, match="step limit"):
        await research(gateway, "fee", AsyncMock(return_value=[uuid4()]), search)
    search.assert_not_awaited()


def test_calculator_uses_only_supported_operands():
    evidence = [{"content": "Year one is 125 dollars and year two is 75 dollars."}]
    assert calculate(Action(action="calculator", operation="add", operands=[125, 75]), evidence) == 200
    assert calculate(Action(action="calculator", operation="add", operands=[125, 99]), evidence) is None
    assert calculate(Action(action="calculator", operation="pow", operands=[125, 75]), evidence) is None

async def test_agent_drops_mismatched_retrieval_rows(monkeypatch):
    gateway = CloudGateway(get_settings(), True)
    choose = AsyncMock(side_effect=[
        Action(action="hybrid_search", query="contract"),
        Action(action="insufficient"),
    ])
    monkeypatch.setattr(gateway, "choose", choose)
    search = AsyncMock(return_value=[{
        "chunk_id": str(uuid4()), "document_id": str(uuid4()),
        "content": "This row is outside the authorized scope.",
    }])
    result = await research(gateway, "contract", AsyncMock(return_value=[uuid4()]), search)
    assert not result.answer.sources
    assert choose.await_args.args[0]["evidence"] == []


@pytest.mark.parametrize("failure", ["quota", "read timeout"])
async def test_gemini_gateway_retries_once_and_counts_usage(monkeypatch, failure):
    from types import SimpleNamespace

    genai = pytest.importorskip("google.genai")
    import httpx

    response = SimpleNamespace(
        text='{"action":"insufficient"}', usage_metadata=SimpleNamespace(total_token_count=25),
    )
    error = (
        genai.errors.ClientError(429, {"error": {}}, httpx.Response(429))
        if failure == "quota" else httpx.ReadTimeout("Synthetic timeout")
    )
    call = AsyncMock(side_effect=[error, response])

    class Client:
        def __init__(self, **options):
            assert options["vertexai"] is False
            self.aio = self
            self.models = SimpleNamespace(generate_content=call)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

    monkeypatch.setattr(genai, "Client", Client)
    settings = get_settings().model_copy(update={"llm_provider": "gemini", "gemini_api_key": "mock"})
    gateway = CloudGateway(settings, True)
    decision = await gateway.choose({"question": "Test"})
    assert decision.action == "insufficient" and gateway.requests == 2 and gateway.tokens == 25
    config = call.await_args.kwargs["config"]
    assert config.response_mime_type == "application/json"
    assert config.max_output_tokens == settings.max_output_tokens


async def test_calculated_comparison_cites_both_input_sources(monkeypatch):
    docs = [uuid4(), uuid4()]
    gateway = CloudGateway(get_settings(), True)
    monkeypatch.setattr(gateway, "choose", AsyncMock(side_effect=[
        Action(action="compare_document_evidence", query="annual charge"),
        Action(action="calculator", operation="add", operands=[125, 75]),
        Action(action="answer", claims=[{
            "text": "The combined charge is 200 dollars.",
            "source": 1, "quote": "Annual charge: 125 dollars.",
        }]),
    ]))
    search = AsyncMock(return_value=[
        {"document_id": str(doc), "chunk_id": str(uuid4()),
         "content": f"Annual charge: {value} dollars. Renewed in April."}
        for doc, value in zip(docs, [125, 75], strict=True)
    ])
    result = await research(gateway, "What is the combined charge?",
                            AsyncMock(return_value=docs), search)
    assert {source["document_id"] for source in result.answer.sources} == {str(doc) for doc in docs}



async def test_seeded_agent_can_answer_with_one_request(monkeypatch):
    doc = uuid4()
    gateway = CloudGateway(get_settings(), True)
    choose = AsyncMock(return_value=Action(action="answer", claims=[{
        "text": "Cedar used Python.", "source": 1, "quote": "Cedar used Python.",
    }]))
    monkeypatch.setattr(gateway, "choose", choose)
    search = AsyncMock()
    answer = await research(
        gateway, "Which project used Python?", AsyncMock(return_value=[doc]), search,
        seed=[{"document_id": str(doc), "chunk_id": "a", "content": "Cedar used Python. Fictional."}],
    )
    assert answer.answer.text == "Cedar used Python."
    assert answer.answer.sources
    choose.assert_awaited_once()
    search.assert_not_awaited()



def test_seed_prioritizes_verified_excerpt_over_page_prefix():
    from app.rag.agent import add_evidence

    doc = uuid4()
    evidence = []
    quote = "Carryover expires on March 31."
    add_evidence(evidence, [{
        "document_id": str(doc), "chunk_id": "a",
        "content": "Policy title and unrelated introduction. " * 15 + quote,
        "excerpt": quote,
    }], [doc], True, excerpt_limit=220)
    assert [item["content"] for item in evidence] == [quote]



@pytest.mark.parametrize("authorize_fallback", [False, True])
async def test_groq_quota_only_switches_to_explicitly_authorized_gemini(monkeypatch, authorize_fallback):
    from types import SimpleNamespace
    from google import genai
    from app.rag import gateway as module

    payload = {"question": "Why did Cedar choose SQLite?", "evidence": []}
    requests = []

    class GroqClient:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, url, *, headers, json):
            requests.append(("groq", json["messages"][-1]["content"]))
            assert json["model"] == "openai/gpt-oss-120b"
            assert url == "https://api.groq.com/openai/v1/chat/completions"
            return SimpleNamespace(status_code=429)

    class GeminiClient:
        def __init__(self, **kwargs):
            self.aio = self
            self.models = self

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def generate_content(self, *, contents, **kwargs):
            requests.append(("gemini", contents))
            return SimpleNamespace(text='{"action":"insufficient"}', usage_metadata=None)

    monkeypatch.setattr(module, "AsyncClient", GroqClient)
    monkeypatch.setattr(genai, "Client", GeminiClient)
    settings = get_settings().model_copy(update={
        "llm_provider": "groq", "llm_fallback_provider": "gemini",
        "groq_api_key": "synthetic-groq-key", "gemini_api_key": "synthetic-gemini-key",
    })
    allowed = ("groq", "gemini") if authorize_fallback else ("groq",)
    gateway = CloudGateway(settings, True, authorized_providers=allowed)
    if authorize_fallback:
        assert (await gateway.choose(payload)).action == "insufficient"
        assert gateway.answer_provider == "gemini"
        assert requests[0][1] == requests[1][1]
        assert gateway.provider_calls == {"groq": 1, "gemini": 1}
    else:
        with pytest.raises(CloudUnavailable, match="Groq rate limit"):
            await gateway.choose(payload)
        assert gateway.provider_calls == {"groq": 1}



async def test_malformed_actions_receive_one_shared_bounded_repair(monkeypatch):
    import json
    from app.rag.gateway import InvalidResearchAction

    for provider in ("Groq", "Gemini"):
        row = {"source": 1, "text": "Policy applies.", "quote": "Policy applies."}
        assert len(CloudGateway._parse_action(json.dumps({"action": "answer", "claims": [row] * 7}), provider).claims) == 7
        with pytest.raises(InvalidResearchAction, match="claims: too_long"):
            CloudGateway._parse_action(json.dumps({"action": "answer", "claims": [row] * 9}), provider)
        with pytest.raises(InvalidResearchAction):
            CloudGateway._parse_action('{"action":"calculator","operation":"subtract","operands":[450]}', provider)
        normalized = CloudGateway._parse_action('{"action":"calculator","operation":"subtract","operands":[450,300]}', provider)
        assert normalized.calculator_jobs[0].operands == [450, 300]

    gateway = CloudGateway(get_settings().model_copy(update={"max_agent_iterations": 4}), True)
    choose = AsyncMock(side_effect=[
        InvalidResearchAction("Groq action schema mismatch (claims: too_long)"),
        InvalidResearchAction("Groq action schema mismatch (claims: too_long)"),
    ])
    monkeypatch.setattr(gateway, "choose", choose)
    with pytest.raises(InvalidResearchAction):
        await research(gateway, "A question", AsyncMock(return_value=[]), AsyncMock())
    assert choose.await_count == 2
    assert "at most 8 claims" in choose.await_args.args[0]["last_tool"]["instruction"]
    assert gateway.tool_trace.count("Requested one bounded action-schema correction") == 1
