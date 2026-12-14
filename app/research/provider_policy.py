import re


class PrivateProviderPayload(ValueError):
    pass


def protect_provider_payload(settings, values: list[str]) -> None:
    for name in ("groq_api_key", "gemini_api_key", "openai_api_key", "jwt_secret", "postgres_password",
                 "redis_password", "rustfs_access_key", "rustfs_secret_key", "qdrant_api_key"):
        secret = getattr(settings, name, None)
        key = secret.get_secret_value() if hasattr(secret, "get_secret_value") else secret
        if key and any(key in value for value in values):
            raise PrivateProviderPayload("Credential-bearing content was withheld")


def provider_failure(exc: Exception) -> str:
    if isinstance(exc, TimeoutError):
        return "timeout"
    if isinstance(exc, PrivateProviderPayload):
        return "private_content_blocked"
    body = getattr(exc, "body", None)
    error = body.get("error", {}) if isinstance(body, dict) else {}
    if isinstance(error, dict) and (
        error.get("type") == "insufficient_quota"
        or error.get("code") == "credit_balance_exhausted"
    ):
        return "provider_billing_unavailable"
    code = (getattr(exc, "status_code", None) or getattr(exc, "code", None)
            or getattr(getattr(exc, "response", None), "status_code", None)
            or getattr(exc.__cause__, "code", None))
    if code == 413 and isinstance(error, dict) and error.get("code") == "rate_limit_exceeded":
        return "rate_limited"
    return {
        401: "provider_authentication_failed", 403: "provider_access_denied",
        404: "model_unavailable", 429: "rate_limited", 502: "provider_unavailable",
        503: "provider_unavailable", 504: "provider_unavailable",
    }.get(code, "provider_error")


def provider_diagnostic(exc: Exception) -> dict:
    """Return content-free provider failure fields suitable for a local trace."""
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", {}) or {}
    body = getattr(exc, "body", None)
    error = body.get("error", {}) if isinstance(body, dict) else {}
    status = getattr(exc, "status_code", None) or getattr(response, "status_code", None)
    status = status if isinstance(status, int) and 100 <= status <= 599 else None
    code = error.get("code") if isinstance(error, dict) else None
    category = provider_failure(exc)
    if isinstance(error, dict) and error.get("code") == "tool_use_failed":
        category = "provider_tool_call_rejected"
    safe_messages = {
        "provider_authentication_failed": "Provider rejected authentication.",
        "provider_access_denied": "Provider denied access to the requested model.",
        "model_unavailable": "The requested provider model was not found.",
        "rate_limited": "Provider rate limit reached.",
        "provider_unavailable": "Provider service is unavailable.",
        "timeout": "Provider request timed out.",
        "private_content_blocked": "Provider payload was blocked by the privacy boundary.",
        "provider_tool_call_rejected": "Provider rejected its generated tool call.",
        "provider_billing_unavailable": "Provider billing is unavailable for this account.",
    }
    message = safe_messages.get(category, "Provider rejected or failed the request.")
    if status == 400 and category != "provider_tool_call_rejected":
        message = "Provider rejected the request format (HTTP 400)."
    elif status == 413:
        message = "Provider rejected the request size (HTTP 413)."
    elif status == 429 and category == "rate_limited":
        message = "Provider rate limit reached (HTTP 429)."
    if isinstance(code, str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", code):
        message += f" Error code: {code}."

    request_id = (
        headers.get("x-request-id") or headers.get("request-id")
        or getattr(exc, "request_id", None)
    )
    if not isinstance(request_id, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", request_id):
        request_id = None

    rate_limit = {}
    for name, key in (
        ("x-ratelimit-limit-requests", "request_limit"),
        ("x-ratelimit-remaining-requests", "requests_remaining"),
        ("x-ratelimit-reset-requests", "requests_reset"),
        ("x-ratelimit-limit-tokens", "token_limit"),
        ("x-ratelimit-remaining-tokens", "tokens_remaining"),
        ("x-ratelimit-reset-tokens", "tokens_reset"),
        ("retry-after", "retry_after"),
    ):
        value = headers.get(name)
        if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_.:/-]{1,64}", value):
            rate_limit[key] = value

    usage = body.get("usage", {}) if isinstance(body, dict) else {}
    token_usage = {}
    if isinstance(usage, dict):
        for name in ("prompt_tokens", "completion_tokens", "total_tokens",
                     "input_tokens", "output_tokens"):
            value = usage.get(name)
            if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
                token_usage[name] = value

    return {
        "exception_type": type(exc).__name__,
        "upstream_status": status,
        "error_category": category,
        "sanitized_error_message": message,
        "provider_request_id": request_id,
        "token_usage": token_usage or None,
        "rate_limit": rate_limit or None,
    }


def retry_delay(exc: Exception) -> float | None:
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", {}) or {}
    # Retrying an unchanged oversized payload cannot correct a size rejection.
    if getattr(exc, "status_code", None) == 413 or getattr(response, "status_code", None) == 413:
        return None
    if provider_failure(exc) not in ("rate_limited", "provider_unavailable"):
        return None
    try:
        delay = float(headers.get("retry-after", "1"))
    except (ValueError, TypeError):
        return None
    return max(.5, delay) if 0 <= delay <= 3 else None
