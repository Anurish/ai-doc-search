import os
import time
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest

from app.api.schemas import ChatRequest
from app.indexing.relationships import explicit_relationships, parse_entity
from app.research.approval import submission
from app.research.tools import build_tools


def test_extracts_explicit_claims_and_ignores_an_ambiguous_mention():
    text = (
        "A permit procedure requires Entry Request Form.\n"
        "Skyline Permit Procedure requires Entry Request Form. The board meets annually.\n"
        "See `Harbor Guide.txt`.\n"
        "We discussed the permit and the form."
    )
    first, second = explicit_relationships(text, "Operations.txt")
    assert first.kind == "REQUIRES"
    assert first.right[0] == parse_entity("form: Entry Request")[0]
    assert first.excerpt in text
    assert second.kind == "REFERENCES"
    assert second.right[0] == "document:harbor guide.txt"


def test_inferred_extraction_requires_feature_setting_and_approval_bound_opt_in(monkeypatch):
    settings = SimpleNamespace(research_graph_inference_enabled=False)
    monkeypatch.setattr("app.research.tools.get_settings", lambda: settings)
    scope = (uuid4(), uuid4(), object(), object(), [uuid4()])
    assert "propose_inferred_relationship" not in {tool.name for tool in build_tools(*scope, allow_inference=True)}
    settings.research_graph_inference_enabled = True
    assert "propose_inferred_relationship" not in {tool.name for tool in build_tools(*scope)}
    assert "propose_inferred_relationship" in {tool.name for tool in build_tools(*scope, allow_inference=True)}
    request = ChatRequest(question="What procedure applies at the western pier?", cloud_providers=["groq"])
    assert submission(request)[-1] != submission(request.model_copy(update={"extract_graph_relationships": True}))[-1]


def test_retrieves_three_hops_and_enforces_selection_and_dates():
    base = os.getenv("DOCUMIND_TEST_API")
    if not base:
        pytest.skip("Requires the isolated application stack")
    login = {"email": f"graph-{uuid4().hex}@example.com", "password": uuid4().hex}
    with httpx.Client(base_url=base, timeout=30) as api:
        def post(path, **kwargs):
            return api.post(path, **kwargs).raise_for_status().json()

        post("/auth/register", json={**login, "display_name": "Graph test"})
        api.headers["Authorization"] = "Bearer " + post("/auth/login", json=login)["access_token"]
        org = post("/organizations", json={"name": "Synthetic Graph", "slug": f"graph-{uuid4().hex}"})["id"]
        root = f"/organizations/{org}/workspaces"
        workspace = post(root, json={"name": "Harbor", "slug": "harbor"})["id"]
        path = f"{root}/{workspace}"
        corpus = {
            "permit.txt": "Skyline Permit Procedure requires Entry Request Form.",
            "form.txt": "Entry Request Form depends on Gate Review Role.",
            "review.txt": "Gate Review Role applies to Night Operations Policy.",
            "exception.txt": "Emergency Entry Procedure is an exception to Skyline Permit Procedure.",
            "conflict.txt": "Night Operations Policy contradicts Skyline Permit Procedure.",
            "irrelevant.txt": "Supply Review Role requires Equipment Inspection Form.",
        }
        docs = {name: post(f"{path}/documents", files={"file": (name, text.encode())})["id"]
                for name, text in corpus.items()}
        duplicates = [post(f"{path}/documents", files={"file": ("Routing.txt", text)})["id"]
                      for text in (b"Routing policy applies to north gate.", b"Routing policy applies to south gate.")]
        deadline = time.monotonic() + 90
        while True:
            states = api.get(f"{path}/documents").raise_for_status().json()
            assert all(item["status"] != "failed" for item in states)
            if states and all(item["status"] == "completed" for item in states):
                break
            assert time.monotonic() < deadline
            time.sleep(.25)
        for name, document in docs.items():
            start = "2031-01-01" if name == "review.txt" else "2030-01-01"
            api.put(f"{path}/documents/{document}/policy-metadata", json={
                "valid_from": start, "open_ended": True,
            }).raise_for_status()
        chain = [docs[name] for name in ("permit.txt", "form.txt", "review.txt", "irrelevant.txt")]
        body = {"document_ids": chain, "entity": "procedure: Skyline Permit", "depth": 3}
        response = post(f"{path}/search/graph", json=body)
        assert max(len(route) for route in response["paths"]) == 3
        assert [step["kind"] for step in response["paths"][-1]] == ["REQUIRES", "DEPENDS_ON", "APPLIES_TO"]
        assert {item["document_id"] for item in response["sources"]} == set(chain[:3])
        assert all(step["verified"] and step["excerpt"] in step["source"]["text"]
                   for route in response["paths"] for step in route)
        natural = post(f"{path}/search/graph", json={
            "document_ids": chain, "query": "What does the Skyline Permit Procedure require?", "depth": 3,
        })
        assert {item["document_id"] for item in natural["sources"]} == set(chain[:3])
        assert max(map(len, natural["paths"])) == 3
        dated = post(f"{path}/search/graph", json={**body, "as_of": "2030-12-31"})
        assert max(len(route) for route in dated["paths"]) == 2
        assert {item["document_id"] for item in dated["sources"]} == set(chain[:2])
        excluded = post(f"{path}/search/graph", json={**body, "document_ids": [chain[0], chain[2]]})
        assert {item["document_id"] for item in excluded["sources"]} == {chain[0]}
        expanded = post(f"{path}/search/graph", json={**body, "document_ids": list(docs.values())})
        assert {"CONTRADICTS", "EXCEPTION_TO"} <= {route[-1]["kind"] for route in expanded["paths"]}
        assert len(expanded["paths"]) == len({route[-1]["id"] for route in expanded["paths"]})
        assert api.post(f"{path}/search/graph", json={**body, "document_ids": [str(uuid4())]}).status_code == 404
        ambiguous = post(f"{path}/search/graph", json={"document_ids": duplicates, "entity": "Routing.txt"})
        assert ambiguous["ambiguous_entity"] and ambiguous["paths"] == []
        assert api.delete(f"{path}/documents/{chain[1]}").status_code == 204
        pruned = post(f"{path}/search/graph", json={**body, "document_ids": [chain[0], chain[2]]})
        assert {item["document_id"] for item in pruned["sources"]} == {chain[0]}
