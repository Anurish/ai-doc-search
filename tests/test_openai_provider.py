from types import SimpleNamespace

from langchain_core.tools import StructuredTool
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, SecretStr

from app.research.providers import configured_providers, provider_model


class LookupArguments(BaseModel):
    query: str


def lookup(query: str) -> str:
    return query


def openai_settings():
    return SimpleNamespace(
        research_cloud_enabled=True,
        openai_api_key=SecretStr("test-only-not-a-real-key"),
        openai_model="gpt-5.4-mini",
        research_timeout=45,
        groq_api_key=None,
        groq_model="openai/gpt-oss-20b",
        gemini_api_key=None,
        gemini_model="gemini-3.1-flash-lite",
    )


def test_openai_is_optional_and_uses_configured_model_without_fallback():
    settings = openai_settings()

    assert configured_providers(settings) == ["openai"]
    model = provider_model(settings, "openai")

    assert isinstance(model, ChatOpenAI)
    assert model.model_name == "gpt-5.4-mini"
    assert model.max_retries == 0


def test_openai_adapter_binds_native_structured_tools_and_tool_free_json_synthesis():
    model = provider_model(openai_settings(), "openai")
    tool = StructuredTool.from_function(
        func=lookup, name="hybrid_search", description="Search the authorized source scope.",
        args_schema=LookupArguments,
    )

    native = model.bind_tools([tool])
    tool_schema = native.kwargs["tools"][0]["function"]
    synthesis = model.bind(response_format={"type": "json_object"})

    assert tool_schema["name"] == "hybrid_search"
    assert tool_schema["parameters"]["required"] == ["query"]
    assert synthesis.kwargs["response_format"] == {"type": "json_object"}
