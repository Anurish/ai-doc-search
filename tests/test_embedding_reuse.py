from uuid import uuid4

import pytest

from app.embeddings import providers


@pytest.mark.asyncio
async def test_scoped_batch_cache(monkeypatch):
    scope = uuid4(), uuid4()
    calls = []

    def encode(self, texts, query):
        calls.append((texts, query))
        return [[float(len(text))] for text in texts]

    monkeypatch.setattr(providers.LocalEmbeddingProvider, "_encode", encode)
    monkeypatch.setattr(providers, "monotonic", lambda: 10)
    embedder = providers.LocalEmbeddingProvider("test", scope=scope)
    vectors = await embedder.embed(["one", "four", "one"])
    assert vectors == [[3], [4], [3]]
    vectors[0][0] = 8
    assert await embedder.embed(["one", "x"]) == [[3], [1]]
    assert calls == [(["one", "four"], False), (["x"], False)]
    await embedder.embed(["one"], query=True)
    for other in [(uuid4(), scope[1]), (scope[0], uuid4()), None]:
        await providers.LocalEmbeddingProvider("test", scope=other).embed(["one"])
    await providers.LocalEmbeddingProvider("different", scope=scope).embed(["one"])
    monkeypatch.setattr(providers, "monotonic", lambda: 1000)
    await embedder.embed(["one"])
    assert len(calls) == 8
