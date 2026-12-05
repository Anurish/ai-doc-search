"""Run independent retrieval judgments against the isolated Phase 2 API."""

import math
import statistics
import os
import time
from pathlib import Path
from uuid import uuid4
import json

import httpx


def request(client, method, path, **kwargs):
    response = client.request(method, path, **kwargs)
    response.raise_for_status()
    return response.json()


def percentile(values, percentile):
    return sorted(values)[max(0, math.ceil(len(values) * percentile) - 1)]


def metrics(judgments):
    size = len(judgments)
    return {
        **{
            f"recall@{k}": round(sum(bool(rank and rank <= k) for rank, _ in judgments) / size, 4)
            for k in (1, 5, 10)
        },
        "mrr": round(sum(1 / rank for rank, _ in judgments if rank) / size, 4),
        "ndcg@10": round(sum(
            1 / math.log2(rank + 1) for rank, _ in judgments if rank and rank <= 10
        ) / size, 4),
        "median_ms": round(statistics.median(ms for _, ms in judgments), 1),
        "p95_ms": round(percentile([ms for _, ms in judgments], .95), 1),
    }


def main():
    fixture = json.loads(Path(__file__).with_name("retrieval-fixtures.json").read_text("utf-8"))
    run = uuid4().hex
    auth = {"email": f"eval-{run}@example.com", "password": uuid4().hex}
    with httpx.Client(base_url=os.environ["DOCUMIND_EVAL_URL"], timeout=90) as client:
        request(client, "POST", "/auth/register", json={**auth, "display_name": "Retrieval evaluation"})
        token = request(client, "POST", "/auth/login", json=auth)["access_token"]
        client.headers["Authorization"] = f"Bearer {token}"
        org = request(client, "POST", "/organizations", json={
            "name": "Synthetic evaluation", "slug": f"evaluation-{run}",
        })["id"]
        workspace = request(client, "POST", f"/organizations/{org}/workspaces", json={
            "name": "Corpus", "slug": "corpus",
        })["id"]
        prefix = f"/organizations/{org}/workspaces/{workspace}"
        ids = {}
        started = time.perf_counter()
        for doc in fixture["documents"]:
            ext = "csv" if doc["category"] == "Structured CSV data" else "txt"
            uploaded = request(client, "POST", prefix + "/documents", files={
                "file": (f"{doc['id']}.{ext}", doc["text"].encode()),
            })
            ids[uploaded["id"]] = doc["id"]
        deadline = time.monotonic() + 300
        while True:
            documents = request(client, "GET", prefix + "/documents")
            if any(doc["status"] == "failed" for doc in documents):
                raise RuntimeError(f"Evaluation ingestion failed: {documents}")
            if len(documents) == len(ids) and all(doc["status"] == "completed" for doc in documents):
                break
            if time.monotonic() > deadline:
                raise TimeoutError("Corpus failed to finish ingestion")
            time.sleep(.5)
        report = {"document_count": len(ids), "indexing_seconds": round(time.perf_counter() - started, 2)}
        for name in ("development", "held_out"):
            report[name] = {"queries": len(fixture[name]), "strategies": {}}
            rankings = {}
            for strategy in ("semantic", "keyword", "hybrid"):
                judgments = []
                rankings[strategy] = []
                misses = []
                for row in fixture[name]:
                    tick = time.perf_counter()
                    hits = request(client, "POST", prefix + "/search", json={
                        "query": row["question"], "document_ids": list(ids),
                        "strategy": strategy, "limit": 10,
                    })
                    elapsed = (time.perf_counter() - tick) * 1000
                    rank = next((n for n, hit in enumerate(hits, 1)
                                 if ids[hit["document_id"]] in row["relevant"]), None)
                    judgments.append((rank, elapsed))
                    rankings[strategy].append({
                        "rank": rank, "top": [ids[hit["document_id"]] for hit in hits[:3]],
                    })
                    if rank is None:
                        misses.append(row["question"])
                report[name]["strategies"][strategy] = {**metrics(judgments), "misses": misses}
            report[name]["hybrid_rank_regressions"] = [
                {
                    "question": row["question"],
                    "relevant": row["relevant"],
                    **{strategy: data[index] for strategy, data in rankings.items()},
                }
                for index, row in enumerate(fixture[name])
                if (rankings["hybrid"][index]["rank"] or 11)
                > (rankings["semantic"][index]["rank"] or 11)
            ]
        unsupported, = fixture["unsupported"]
        hits = request(client, "POST", prefix + "/search", json={
            "query": unsupported["question"], "document_ids": list(ids), "limit": 10,
        })
        assert all("text" in hit and "answer" not in hit and "supports" not in hit for hit in hits)
        report["unsupported"] = {
            "question": unsupported["question"], "directly_relevant": unsupported["relevant"],
            "unverified_candidates": [ids[hit["document_id"]] for hit in hits],
        }
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
