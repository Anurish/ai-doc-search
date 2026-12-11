"""Run an independent temporal and graph retrieval comparison against an isolated API."""

import json
import os
import statistics
import subprocess
import time
from pathlib import Path
from uuid import uuid4

import httpx


def container_memory(project):
    names = subprocess.run(["docker", "ps", "--filter", f"label=com.docker.compose.project={project}",
                            "--format", "{{.Names}}"], check=True, timeout=20, capture_output=True, text=True).stdout.splitlines()
    if not names:
        raise RuntimeError("No containers found in the evaluation Compose project")
    rows = subprocess.run(["docker", "stats", "--no-stream", "--format", "{{.Name}}|{{.MemUsage}}", *names],
                          check=True, timeout=25, capture_output=True, text=True).stdout.splitlines()
    return dict(row.split("|", 1) for row in rows)


def evaluate(client, fixture):
    def request(method, path, **kwargs):
        return client.request(method, path, **kwargs).raise_for_status().json()

    auth = {"email": f"held-out-{uuid4()}@example.com", "password": uuid4().hex}
    request("POST", "/auth/register", json={**auth, "display_name": "Temporal graph evaluation"})
    client.headers["Authorization"] = "Bearer " + request("POST", "/auth/login", json=auth)["access_token"]
    org = request("POST", "/organizations", json={"name": "Held-out corpus", "slug": f"held-out-{uuid4()}"})["id"]
    workspaces = f"/organizations/{org}/workspaces"
    workspace = request("POST", workspaces, json={"name": "West Berth", "slug": "west-berth"})["id"]
    prefix = f"{workspaces}/{workspace}"
    families, ids = {}, {}
    for item in fixture["documents"]:
        name = item["id"]
        uploaded = request("POST", prefix + "/documents", files={"file": (f"{name}.txt", item["text"].encode())})
        ids[uploaded["id"]] = item
    deadline = time.monotonic() + 120
    while True:
        documents = request("GET", prefix + "/documents")
        if any(item["status"] == "failed" for item in documents):
            raise RuntimeError("Synthetic collection ingestion failed")
        if len(documents) == len(ids) and all(item["status"] == "completed" for item in documents):
            break
        if time.monotonic() >= deadline:
            raise TimeoutError("Synthetic collection did not finish ingestion")
        time.sleep(.25)
    for identifier, item in ids.items():
        if "from" not in item:
            continue
        family = families.setdefault(item["family"], str(uuid4())) if "family" in item else None
        request("PUT", f"{prefix}/documents/{identifier}/policy-metadata", json={
            "document_family_id": family, "version": item.get("version"), "valid_from": item["from"],
            "valid_to": item["to"], "open_ended": item["to"] is None, "verified": True,
        })

    def label(source):
        return ids[source["document_id"]]["id"]

    def eligible(source, day):
        doc = ids[source["document_id"]]
        return "from" in doc and doc["from"] <= day and (doc["to"] is None or day < doc["to"])

    known_relationships = {relation for question in fixture["questions"] for relation in question["relations"]}
    known_relationships.update(fixture["additional_verified_relationships"])

    results = {}
    for name, temporal, graph in [
        ("hybrid", False, False), ("hybrid_temporal", True, False),
        ("hybrid_graph", False, True), ("hybrid_temporal_graph", True, True),
    ]:
        cases = []
        for question in fixture["questions"]:
            body = {"document_ids": list(ids), "query": question["question"]}
            if temporal:
                body["as_of"] = question["date"]
            start = time.perf_counter()
            paths = []
            if graph and question["entity"]:
                graph_result = request("POST", prefix + "/search/graph", json={
                    **body, "entity": question["entity"], "depth": 3,
                })
                sources, paths = graph_result["sources"], graph_result["paths"]
            else:
                sources = request("POST", prefix + "/search", json={**body, "limit": 8})
            latency = (time.perf_counter() - start) * 1000
            evidence = question["evidence"]
            found = {label(source) for source in sources if evidence.get(label(source), "\0") in source["text"]}
            edges = {step["id"]: step for path in paths for step in path}
            edge_labels = {f"{label(step['source'])}:{step['kind']}" for step in edges.values()}
            expected_relations = set(question["relations"])
            citations = 0
            for source in sources:
                anchor = request("POST", prefix + "/search/section", json={
                    "document_ids": [source["document_id"]], "source_id": source["source_id"], "neighbors": 0,
                })[0]
                keys = ("source_id", "document_id", "page", "section", "text")
                citations += all(anchor[key] == source[key] for key in keys)
            cases.append({
                "id": question["id"], "precision": len(found) / max(1, len(sources)),
                "evidence_completeness": len(found) / len(evidence), "complete": len(found) == len(evidence),
                "temporal_precision": sum(eligible(source, question["date"]) for source in sources) / max(1, len(sources)),
                "relationship_recall": len(edge_labels & expected_relations) / len(expected_relations) if expected_relations else None,
                "relationship_precision": len(edge_labels & known_relationships) / len(edge_labels) if edge_labels else None,
                "verified_edge_provenance": all(step["verified"] and step["excerpt"] in step["source"]["text"] for step in edges.values()),
                "max_hops": max(map(len, paths), default=0), "latency_ms": round(latency, 1),
                "citations": citations, "sources": len(sources), "returned": [label(source) for source in sources],
            })
        metrics = ("precision", "evidence_completeness", "temporal_precision", "relationship_recall", "relationship_precision")
        results[name] = {
            **{metric: round(statistics.mean(values), 4) if (values := [case[metric] for case in cases
                                                                       if case[metric] is not None]) else None
               for metric in metrics},
            "median_ms": statistics.median(case["latency_ms"] for case in cases),
            "citations": sum(case["citations"] for case in cases), "sources": sum(case["sources"] for case in cases),
            "complete": sum(case["complete"] for case in cases), "cases": cases,
        }
        if project := os.getenv("DOCUMIND_EVAL_COMPOSE_PROJECT"):
            results[name]["memory_snapshot"] = container_memory(project)
    return {"corpus_documents": len(ids), "questions": len(fixture["questions"]), "retrieval": results}


if __name__ == "__main__":
    data = json.loads(Path(__file__).with_name("temporal-graph-held-out.json").read_text(encoding="utf-8"))
    with httpx.Client(base_url=os.environ["DOCUMIND_EVAL_URL"], timeout=90) as client:
        print(json.dumps(evaluate(client, data), indent=2))
