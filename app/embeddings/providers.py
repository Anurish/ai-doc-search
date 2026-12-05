import asyncio
from importlib.metadata import PackageNotFoundError, version
from math import isfinite
from threading import Lock
from typing import Protocol

from app.core.config import get_settings


class EmbeddingProvider(Protocol):
    dimensions: int

    async def embed(self, texts: list[str]) -> list[list[float]]:
        ...


_model_lock = Lock()
_loaded_model = None
_loaded_identity = None


class LocalEmbeddingProvider:
    def __init__(self, model_name: str | None = None) -> None:
        settings = get_settings()
        self.enabled = bool(model_name or settings.embedding_model)
        self.name = model_name or settings.embedding_model
        self.batch_size = settings.embedding_batch_size
        self.cache_dir = settings.embedding_cache_dir
        try:
            runtime = version("fastembed") if self.enabled else "disabled"
        except PackageNotFoundError:
            runtime = "unavailable"
        self.model = f"local:{self.name}:fastembed-{runtime}"

    def _encode(self, texts: list[str], query: bool) -> list[list[float]]:
        global _loaded_model, _loaded_identity
        try:
            from fastembed import TextEmbedding
        except ImportError:
            raise RuntimeError("Install the semantic extra to enable local embeddings") from None

        try:
            with _model_lock:
                if _loaded_identity != (self.model, self.cache_dir):
                    _loaded_model = TextEmbedding(
                        model_name=self.name, cache_dir=self.cache_dir, threads=2,
                        providers=["CPUExecutionProvider"],
                    )
                    _loaded_identity = (self.model, self.cache_dir)
                encoder = _loaded_model.query_embed if query else _loaded_model.passage_embed
                vectors = [vector.tolist() for vector in encoder(texts, batch_size=self.batch_size)]
                dimensions = _loaded_model.get_embedding_size(self.name)
        except Exception as exc:
            raise RuntimeError("Local embedding inference failed") from exc
        if len(vectors) != len(texts) or any(
            len(vector) != dimensions or not all(isfinite(value) for value in vector)
            for vector in vectors
        ):
            raise RuntimeError("Local embedding inference returned invalid vectors")
        return vectors

    async def embed(self, texts: list[str], *, query: bool = False) -> list[list[float]]:
        if not texts or not self.enabled:
            return []
        return await asyncio.to_thread(self._encode, texts, query)


class FixedEmbeddingProvider:
    dimensions = 8

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [
            [float((sum(text.encode("utf-8")) + offset) % 100) / 100 for offset in range(8)]
            for text in texts
        ]
