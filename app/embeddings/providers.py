from math import isfinite
from typing import Protocol

import httpx

from app.core.config import get_settings


class EmbeddingProvider(Protocol):
    dimensions: int

    async def embed(self, texts: list[str]) -> list[list[float]]:
        ...


class GeminiEmbeddingProvider:
    dimensions = 3072

    def __init__(self, api_key: str | None = None) -> None:
        settings = get_settings()
        self.api_key = settings.gemini_api_key if api_key is None else api_key
        self.model = settings.gemini_embedding_model

    async def embed(self, texts: list[str]) -> list[list[float]]:
        if not self.api_key:
            raise RuntimeError("GEMINI_API_KEY is not configured")
        if not texts:
            return []

        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model}:embedContent"
        )
        async with httpx.AsyncClient(timeout=60.0) as client:
            values = []
            for text in texts:
                response = await client.post(
                    url,
                    headers={"x-goog-api-key": self.api_key},
                    json={
                        "model": f"models/{self.model}",
                        "content": {"parts": [{"text": text}]},
                    },
                )
                response.raise_for_status()
                try:
                    data = response.json()
                except ValueError as exc:
                    raise RuntimeError("Gemini returned an invalid embedding") from exc
                result = data.get("embedding") if isinstance(data, dict) else None
                embedding = result.get("values") if isinstance(result, dict) else None
                if (
                    not isinstance(embedding, list)
                    or not embedding
                    or any(
                        type(value) not in (int, float) or not isfinite(value)
                        for value in embedding
                    )
                    or (values and len(embedding) != len(values[0]))
                ):
                    raise RuntimeError("Gemini returned an invalid embedding")
                values.append([float(value) for value in embedding])
        return values


class FixedEmbeddingProvider:
    dimensions = 8

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [
            [float((sum(text.encode("utf-8")) + offset) % 100) / 100 for offset in range(8)]
            for text in texts
        ]
