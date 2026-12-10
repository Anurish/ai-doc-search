"""Measure retrieval and collect live answers for human scoring on synthetic Phase 8 cases."""

import argparse
import hashlib
import json
import math
import os
import statistics
import time
from collections import Counter
from pathlib import Path
from uuid import uuid4

import httpx

HERE = Path(__file__).parent
SPLITS = ("development", "held-out", "historical")


def read_fixture(split):
    path = HERE / f"{split}.json"
    raw = path.read_bytes()
    return json.loads(raw), hashlib.sha256(raw).hexdigest()


def request(client, method, path, **kwargs):
    response = client.request(method, path, **kwargs)
    response.raise_for_status()
    return response.json()


def provision(client, documents):
    run = uuid4().hex
    credentials = {"email": f"phase8-{run}@example.com", "password": uuid4().hex}
    request(client, "POST", "/auth/register", json={
        **credentials, "display_name": "Phase 8 synthetic evaluation",
    })
    login = request(client, "POST", "/auth/login", json=credentials)
    client.headers["Authorization"] = f"Bearer {login['access_token']}"
    organization = request(client, "POST", "/organizations", json={
        "name": "Phase 8 verification", "slug": f"phase8-{run}",
    })["id"]
    root = f"/organizations/{organization}/workspaces"
    workspace = request(client, "POST", root, json={"name": "Evaluation", "slug": "evaluation"})["id"]
    prefix = f"{root}/{workspace}"
    ids = {}
    start = time.monotonic()
    for doc in documents:
        uploaded = request(client, "POST", prefix + "/documents", files={
            "file": (doc["id"] + ".txt", doc["content"].encode()),
        })
        ids[doc["id"]] = uploaded["id"]
    deadline = time.monotonic() + 300
    while time.monotonic() < deadline:
        statuses = request(client, "GET", prefix + "/documents")
        if any(row["status"] == "failed" for row in statuses):
            raise RuntimeError("Synthetic document ingestion failed")
        if len(statuses) == len(ids) and all(row["status"] == "completed" for row in statuses):
            return prefix, ids, round(time.monotonic() - start, 3)
        time.sleep(.5)
    raise TimeoutError("Synthetic documents did not finish indexing")


def latency(values):
    if not values:
        return {"median_ms": None, "p95_ms": None}
    return {
        "median_ms": round(statistics.median(values), 2),
        "p95_ms": round(sorted(values)[math.ceil(.95 * len(values)) - 1], 2),
    }


def retrieval(client, base, ids, fixture):
    reverse_ids = {value: key for key, value in ids.items()}
    results = []
    for case in fixture["cases"]:
        required = case.get("required", [])
        scope = case.get("scope", ids)
        started = time.monotonic()
        hits = request(client, "POST", base + "/search", json={
            "query": case["question"], "document_ids": [ids[key] for key in scope],
            "strategy": "hybrid", "limit": 5,
        })
        retrieved = [reverse_ids[hit["document_id"]] for hit in hits]
        assert set(retrieved) <= set(scope)
        first = next((i for i, name in enumerate(retrieved, 1) if name in required), None)
        results.append({
            "id": case["id"], "required": required, "retrieved": retrieved, "first_relevant_rank": first,
            "all_required_found": set(required) <= set(retrieved) if required else None,
            "milliseconds": round(1000 * (time.monotonic() - started), 2),
        })
    judged = [row for row in results if row["required"]]
    summary = {
        "cases": len(results), "cases_with_document_labels": len(judged),
        "first_relevant_found": sum(row["first_relevant_rank"] is not None for row in judged),
        "all_required_found": sum(row["all_required_found"] for row in judged),
        "mrr": round(sum(1 / row["first_relevant_rank"] for row in judged
                         if row["first_relevant_rank"]) / len(judged), 4) if judged else None,
        **latency([row["milliseconds"] for row in results]),
    }
    return results, summary


def live(client, base, ids, fixture, args):
    available = request(client, "GET", "/research/status")["cloud_providers"]
    conversations = {}
    results = []
    consecutive_blocked = 0
    content = {doc["id"]: doc["content"] for doc in fixture["documents"]}
    selected = set(args.case)
    for case in fixture["cases"]:
        row = {"id": case["id"], "expected": case["expected"], "attempted": False}
        results.append(row)
        if selected and case["id"] not in selected:
            row.update(status="not_run", reason="outside_selected_sample")
            continue
        if args.provider not in available or consecutive_blocked >= args.blocked_limit:
            row.update(status="blocked", reason="provider_unavailable_or_circuit_open")
            continue
        group = case.get("conversation", case["id"])
        if group not in conversations:
            conversations[group] = request(client, "POST", base + "/conversations", json={
                "title": f"Phase 8 {group}",
            })["id"]
        path = f"{base}/conversations/{conversations[group]}"
        scope = case.get("scope", ids)
        correlation = str(uuid4())
        headers = {"X-Request-ID": correlation}
        payload = {
            "question": case["question"], "mode": "agent", "request_id": correlation,
            "cloud_providers": [args.provider], "document_ids": [ids[name] for name in scope],
            "cloud_data_categories": ["question", "document_evidence", "earlier_questions"],
        }
        started = time.monotonic()
        row["attempted"] = True
        approval = request(client, "POST", path + "/research-approval", json=payload, headers=headers)
        response = client.post(path + "/chat", headers=headers, json={
            **payload, "allow_cloud": True, "approval_id": approval["approval_id"],
        })
        row.update(http_status=response.status_code,
                   milliseconds=round(1000 * (time.monotonic() - started), 2))
        if not response.is_success:
            row.update(status="blocked" if response.status_code in (429, 503) else "failed",
                       reason=f"http_{response.status_code}")
        else:
            answer = response.json()
            trace = answer["execution_trace"]
            assert trace["correlation_id"] == correlation == response.headers["x-request-id"]
            citations = []
            for citation in answer["citations"]:
                name = citation["document_name"].removesuffix(".txt")
                citations.append({
                    "document": name, "excerpt": citation["excerpt"],
                    "scope_and_excerpt_match": name in scope and citation["document_id"] == ids[name]
                    and citation["excerpt"] in content[name],
                })
            row.update(status=trace["status"], reason=trace["outcome"], answer=answer["content"],
                       citations=citations, trace=trace)
        consecutive_blocked = consecutive_blocked + 1 if row["status"] == "blocked" else 0
        if args.pause:
            time.sleep(args.pause)
    attempts = [row for row in results if row["attempted"]]
    traces = [row["trace"] for row in attempts if "trace" in row]
    usage = [trace["reported_tokens"] for trace in traces if trace["reported_tokens"] is not None]
    citations = [citation for row in attempts for citation in row.get("citations", [])]
    summary = {
        "release_cases": len(results),
        "attempted": len(attempts),
        "case_status": dict(Counter(row["status"] for row in results)),
        "attempt_status": dict(Counter(row["status"] for row in attempts)),
        "provider_calls": sum(trace["provider_calls"] for trace in traces),
        "tokens_reported": sum(usage) if usage else None,
        "turns_with_token_usage": len(usage),
        "discovered_passages": sum(trace["discovered"] for trace in traces),
        "citation_identity_checks": len(citations),
        "citation_identity_mismatches": sum(not cite["scope_and_excerpt_match"] for cite in citations),
        **latency([row["milliseconds"] for row in attempts]),
    }
    return results, summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("retrieval", "live"))
    parser.add_argument("split", choices=SPLITS)
    parser.add_argument("--provider", default="gemini", choices=("gemini", "groq"))
    parser.add_argument("--case", action="append", default=[])
    parser.add_argument("--blocked-limit", type=int, default=1)
    parser.add_argument("--pause", type=float, default=5)
    args = parser.parse_args()
    fixture, digest = read_fixture(args.split)
    ids = {case["id"] for case in fixture["cases"]}
    if set(args.case) - ids or args.blocked_limit <= 0 or args.pause < 0:
        parser.error("Unknown case or invalid provider limits")
    if args.case and args.mode != "live":
        parser.error("Retrieval always runs the full split")
    with httpx.Client(base_url=os.environ["DOCUMIND_EVAL_URL"], timeout=120) as client:
        base, docs, elapsed = provision(client, fixture["documents"])
        if args.mode == "retrieval":
            rows, summary = retrieval(client, base, docs, fixture)
        else:
            rows, summary = live(client, base, docs, fixture, args)
    print(json.dumps({
        "split": args.split, "fixture_sha256": digest, "mode": args.mode,
        "provider": args.provider if args.mode == "live" else None, "documents": len(docs),
        "indexing_seconds": elapsed, "summary": summary, "cases": rows,
    }, indent=2))


if __name__ == "__main__":
    main()
