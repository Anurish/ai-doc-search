class PrivateProviderPayload(ValueError):
    pass


def protect_provider_payload(settings, values: list[str]) -> None:
    for name in ("groq_api_key", "gemini_api_key", "jwt_secret", "postgres_password",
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
    code = (getattr(exc, "status_code", None) or getattr(exc, "code", None)
            or getattr(exc.__cause__, "code", None))
    return {
        401: "provider_authentication_failed", 403: "provider_access_denied",
        404: "model_unavailable", 429: "rate_limited", 502: "provider_unavailable",
        503: "provider_unavailable", 504: "provider_unavailable",
    }.get(code, "provider_error")


def retry_delay(exc: Exception) -> float | None:
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", {}) or {}
    if provider_failure(exc) not in ("rate_limited", "provider_unavailable"):
        return None
    try:
        delay = float(headers.get("retry-after", "1"))
    except (ValueError, TypeError):
        return None
    return max(.5, delay) if 0 <= delay <= 3 else None
