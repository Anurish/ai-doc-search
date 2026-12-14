import asyncio
from collections import OrderedDict
from hashlib import sha256
from time import monotonic
from uuid import UUID
from importlib.metadata import PackageNotFoundError, version
from math import isfinite
from threading import Lock
from typing import Protocol

from app.core.timing import measure
from app.core.config import get_settings


class EmbeddingProvider(Protocol):
    dimensions: int

    async def embed(self, texts: list[str]) -> list[list[float]]:
        ...


_model_lock = Lock()
_loaded_model = None
_loaded_identity = None


# Process-local vectors only. No queries, excerpts, permissions or search results.
# Cap memory at ~25 MiB for 384-dimensional BGE Python floats.
_vectors: OrderedDict[tuple, tuple[float, tuple[float, ...]]] = OrderedDict()
_cache_lock = Lock()
_MAX_VECTORS = 2048
_TTL = 900


class LocalEmbeddingProvider:
    def __init__(self, model_name: str | None = None, *, scope: tuple[UUID, UUID] | None = None) -> None:
        self.scope = scope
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
        with measure("query_embedding" if query else "passage_embedding"):
            if self.scope is None:
                return await asyncio.to_thread(self._encode, texts, query)
            return await asyncio.to_thread(self._cached_encode, texts, query)

    def _cached_encode(self, texts: list[str], query: bool) -> list[list[float]]:
        # Serialize cache misses alongside the single local encoder, off the event loop.
        with _cache_lock:
            keys = [(self.scope, self.model, self.cache_dir, query, sha256(t.encode()).digest()) for t in texts]
            hits = {}
            now = monotonic()
            for key in keys:
                cached = _vectors.get(key)
                if cached and cached[0] > now:
                    hits[key] = cached[1]
                    _vectors.move_to_end(key)
            missing = {key: t for key, t in zip(keys, texts, strict=True) if key not in hits}
            if missing:
                vectors = self._encode(list(missing.values()), query)
                for key, vector in zip(missing, vectors, strict=True):
                    hits[key] = tuple(vector)
                    _vectors[key] = (monotonic() + _TTL, hits[key])
                    _vectors.move_to_end(key)
                while len(_vectors) > _MAX_VECTORS:
                    _vectors.popitem(last=False)
            return [list(hits[key]) for key in keys]


class FixedEmbeddingProvider:
    dimensions = 8

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [
            [float((sum(text.encode("utf-8")) + offset) % 100) / 100 for offset in range(8)]
            for text in texts
        ]
