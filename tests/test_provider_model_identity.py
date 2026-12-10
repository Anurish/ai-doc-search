from langchain_core.messages import AIMessage

from app.research.graph import provider_returned_model


def test_provider_model_identity_uses_returned_model_identifier():
    response = AIMessage(
        content="OK",
        response_metadata={"model_name": "gpt-5.4-mini-2026-03-17"},
    )

    assert provider_returned_model(response) == "gpt-5.4-mini-2026-03-17"


def test_provider_model_identity_never_falls_back_to_requested_alias():
    response = AIMessage(content="OK", response_metadata={"model_name": "invalid model\nkey"})

    assert provider_returned_model(response) is None
