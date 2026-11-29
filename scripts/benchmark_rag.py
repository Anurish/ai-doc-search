"""Small synthetic retrieval benchmark for the optional CPU embedding provider."""
import asyncio
import json
import sys
from pathlib import Path
from statistics import mean
from time import perf_counter

from app.embeddings.providers import LocalEmbeddingProvider
from app.retrieval.hybrid import reciprocal_rank_fusion, sparse_rank


async def main(path: Path) -> None:
    dataset = json.loads(path.read_text(encoding="utf-8"))
    documents = dataset["documents"]
    candidates = [
        {"id": doc["id"], "payload": {"content": doc["text"]}} for doc in documents
    ]
    provider = LocalEmbeddingProvider()
    if not provider.enabled:
        raise SystemExit("Set EMBEDDING_MODEL before running the benchmark.")
    started = perf_counter()
    vectors = await provider.embed([doc["text"] for doc in documents])
    elapsed = (perf_counter() - started) * 1000
    metrics = {mode: [] for mode in ("keyword", "semantic", "hybrid")}
    for item in dataset["questions"]:
        query = item["query"]
        expected = set(item["expected"])
        started = perf_counter()
        keyword = sparse_rank(query, candidates, len(candidates))
        keyword_ms = (perf_counter() - started) * 1000
        started = perf_counter()
        vector, = await provider.embed([query], query=True)
        ranked = sorted(
            zip(candidates, vectors, strict=True),
            key=lambda pair: sum(a * b for a, b in zip(vector, pair[1], strict=True)),
            reverse=True,
        )
        semantic = [record for record, _ in ranked]
        semantic_ms = (perf_counter() - started) * 1000
        started = perf_counter()
        hybrid = reciprocal_rank_fusion([keyword, semantic], limit=2)
        hybrid_ms = (perf_counter() - started) * 1000 + keyword_ms + semantic_ms
        for name, hits, elapsed_ms in (
            ("keyword", keyword, keyword_ms), ("semantic", semantic, semantic_ms),
            ("hybrid", hybrid, hybrid_ms),
        ):
            ids = [record["id"] for record in hits[:2]]
            recall = len(expected.intersection(ids)) / len(expected)
            reciprocal = next((1 / rank for rank, ID in enumerate(ids, 1) if ID in expected), 0)
            metrics[name].append((recall, reciprocal, elapsed_ms))
    print(f"Model: {provider.model}. Cold indexing: {elapsed:.2f} ms.")
    for mode, values in metrics.items():
        recall, mrr, latency = (mean(column) for column in zip(*values, strict=True))
        print(f"{mode}: Recall@2={recall:.3f}, MRR@2={mrr:.3f}, mean search={latency:.2f} ms")
    if sys.platform == "linux":
        import resource

        print(f"Peak process RSS: {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024:.1f} MiB")


if __name__ == "__main__":
    asyncio.run(main(Path(sys.argv[1])))
