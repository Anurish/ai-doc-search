from app.research.provider_policy import provider_diagnostic, provider_failure


class ProviderResponse:
    def __init__(self, status_code, headers):
        self.status_code = status_code
        self.headers = headers


class ProviderError(Exception):
    def __init__(self, status_code, headers, body):
        super().__init__("untrusted document excerpt and secret-key-value")
        self.status_code = status_code
        self.response = ProviderResponse(status_code, headers)
        self.body = body


def test_provider_diagnostic_redacts_error_text_and_keeps_safe_metadata():
    error = ProviderError(400, {
        "x-request-id": "req_abc12345",
        "x-ratelimit-limit-tokens": "6000",
        "x-ratelimit-remaining-tokens": "3170",
        "x-ratelimit-reset-tokens": "4.5s",
        "retry-after": "2",
    }, {
        "error": {
            "code": "invalid_tool_result",
            "message": "untrusted document excerpt and secret-key-value",
        },
        "usage": {"prompt_tokens": 120, "completion_tokens": 0, "total_tokens": 120},
    })

    result = provider_diagnostic(error)

    assert result == {
        "exception_type": "ProviderError",
        "upstream_status": 400,
        "error_category": "provider_error",
        "sanitized_error_message": (
            "Provider rejected the request format (HTTP 400). Error code: invalid_tool_result."
        ),
        "provider_request_id": "req_abc12345",
        "token_usage": {"prompt_tokens": 120, "completion_tokens": 0, "total_tokens": 120},
        "rate_limit": {
            "token_limit": "6000", "tokens_remaining": "3170",
            "tokens_reset": "4.5s", "retry_after": "2",
        },
    }
    assert "untrusted document excerpt" not in str(result)
    assert "secret-key-value" not in str(result)


def test_provider_diagnostic_classifies_rate_limit_without_raw_body():
    error = ProviderError(429, {"x-request-id": "req_rate123", "retry-after": "17"}, {
        "error": {"code": "rate_limit_exceeded", "message": "private payload echoed"},
    })

    result = provider_diagnostic(error)

    assert result["error_category"] == "rate_limited"
    assert result["exception_type"] == "ProviderError"
    assert result["sanitized_error_message"] == (
        "Provider rate limit reached (HTTP 429). Error code: rate_limit_exceeded."
    )
    assert result["provider_request_id"] == "req_rate123"
    assert result["rate_limit"] == {"retry_after": "17"}
    assert "private payload" not in str(result)


def test_provider_diagnostic_classifies_rejected_model_tool_call():
    error = ProviderError(400, {"x-request-id": "req_tool123"}, {
        "error": {
            "code": "tool_use_failed",
            "message": "sensitive generated content must not be logged",
        },
    })

    result = provider_diagnostic(error)

    assert result["error_category"] == "provider_tool_call_rejected"
    assert result["sanitized_error_message"] == (
        "Provider rejected its generated tool call. Error code: tool_use_failed."
    )
    assert result["provider_request_id"] == "req_tool123"
    assert "sensitive generated content" not in str(result)


def test_provider_credit_exhaustion_is_not_misclassified_as_rate_limiting():
    error = ProviderError(429, {"x-request-id": "req_credit123"}, {
        "error": {
            "type": "insufficient_quota",
            "code": "credit_balance_exhausted",
            "message": "No credits remain.",
        },
    })

    result = provider_diagnostic(error)

    assert provider_failure(error) == "provider_billing_unavailable"
    assert result["error_category"] == "provider_billing_unavailable"
    assert result["sanitized_error_message"] == (
        "Provider billing is unavailable for this account. Error code: credit_balance_exhausted."
    )
    assert "No credits remain" not in str(result)
