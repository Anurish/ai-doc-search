from typing import Literal

from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_groq import ChatGroq

from app.core.config import Settings


def configured_providers(settings: Settings) -> list[str]:
    if not settings.research_cloud_enabled:
        return []
    return [
        name for name, secret, model in (
            ("groq", settings.groq_api_key, settings.groq_model),
            ("gemini", settings.gemini_api_key, settings.gemini_model),
        )
        if secret and model
    ]


def provider_model(settings: Settings, provider: Literal["groq", "gemini"]):
    if provider == "groq":
        return ChatGroq(
            model=settings.groq_model, api_key=settings.groq_api_key, temperature=0,
            max_tokens=2400, max_retries=0, timeout=settings.research_timeout,
        )
    return ChatGoogleGenerativeAI(
        model=settings.gemini_model, api_key=settings.gemini_api_key, vertexai=False,
        temperature=0, max_output_tokens=2400, max_retries=0, timeout=settings.research_timeout,
    )

