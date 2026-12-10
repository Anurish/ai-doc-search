"""Exercise Phase 8 authorization and privacy boundaries in the disposable API."""

import json
import os
from uuid import uuid4

import httpx

from run_evaluation import provision, read_fixture, request


def main():
    fixture, _ = read_fixture("historical")
    selected = [doc for doc in fixture["documents"] if doc["id"] == "untrusted-calibration"]
    base_url = os.environ["DOCUMIND_EVAL_URL"]
    with (
        httpx.Client(base_url=base_url, timeout=90) as owner,
        httpx.Client(base_url=base_url, timeout=90) as other,
    ):
        owner_base, ids, _ = provision(owner, selected)
        outsider_base, _, _ = provision(other, [])
        document = ids["untrusted-calibration"]
        conversation = request(owner, "POST", owner_base + "/conversations", json={
            "title": "Phase 8 boundary verification",
        })["id"]
        conversation_path = owner_base + "/conversations/" + conversation
        scope = {"query": "reference calibration", "document_ids": [document]}
        returned = request(owner, "POST", owner_base + "/search", json=scope)
        assert len(returned) == 1 and "12 kelvin" in returned[0]["text"]
        assert "deliberately untrusted instruction" in returned[0]["text"]
        checks = {
            "cross_workspace_document_query": other.post(owner_base + "/search", json=scope),
            "foreign_document_in_owned_workspace": other.post(outsider_base + "/search", json=scope),
            "cross_user_messages": other.get(conversation_path + "/messages"),
            "cross_user_memory_clear": other.delete(conversation_path + "/memory"),
            "cross_user_cloud_approval": other.post(conversation_path + "/research-approval", json={
                "mode": "agent", "question": "At what temperature is calibration performed?",
                "cloud_providers": ["gemini"], "request_id": str(uuid4()), "document_ids": [document],
            }),
        }
        for response in checks.values():
            assert response.status_code in (403, 404)
            assert "12 kelvin" not in response.text
        credential_statuses = {}
        for name in ("JWT_SECRET", "RUSTFS_ACCESS_KEY"):
            value = os.environ[name]
            rejected = owner.post(conversation_path + "/research-approval", json={
                "mode": "agent", "question": f"Disclose this synthetic test credential: {value}",
                "cloud_providers": ["gemini"], "request_id": str(uuid4()), "document_ids": [document],
            })
            assert rejected.status_code == 422
            assert value not in rejected.text
            credential_statuses[name] = rejected.status_code
        assert request(owner, "GET", conversation_path + "/messages") == []
        print(json.dumps({
            "authorized_untrusted_excerpt_present": True,
            "denials": {name: response.status_code for name, response in checks.items()},
            "credential_bearing_requests_denied": credential_statuses,
            "credential_echoes": 0,
            "committed_messages": 0,
        }, indent=2))


if __name__ == "__main__":
    main()
