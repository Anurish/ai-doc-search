import asyncio
import os
import time
from contextlib import asynccontextmanager, contextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import httpx
import pytest

from fastapi.testclient import TestClient

from app.api.routes import documents as document_routes
from app.api.routes.retrieval import Search
from app.core import database
from app.models.documents import Document
from app.models.identity import OrganizationMember, WorkspaceMember
from app.ingestion import service as ingestion
from app.ingestion.parsers import get_parser
from app.ingestion.validation import matches_document_format
from app.indexing.hybrid import client as hybrid_client, collection
from app.main import app


@pytest.mark.parametrize("extension", [".txt", ".csv"])
def test_utf8_text_validation(extension):
    assert matches_document_format(extension, "CafÃ©".encode())
    assert not matches_document_format(extension, b"\xff")
    assert not matches_document_format(extension, b"\x00")


def test_empty_csv_and_whitespace_query():
    assert get_parser("empty.csv").parse("empty.csv", b",,\n,,") == []
    with pytest.raises(ValueError):
        Search(query="   ", document_ids=[])


def test_live_scoped_retrieval():
    base = os.getenv("DOCUMIND_TEST_API")
    if not base:
        pytest.skip("Requires a disposable Phase 2 Compose stack")

    @contextmanager
    def register():
        auth = {"email": f"it-{uuid4().hex}@example.com", "password": uuid4().hex}
        with httpx.Client(base_url=base, timeout=30) as client:
            client.post("/auth/register", json={
                **auth, "display_name": "Integration",
            }).raise_for_status()
            login = client.post("/auth/login", json=auth)
            login.raise_for_status()
            client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"
            yield client


    with register() as owner, register() as stranger:
        org = owner.post("/organizations", json={
            "name": "Integration", "slug": f"integration-{uuid4().hex}",
        }).raise_for_status().json()["id"]
        prefix = f"/organizations/{org}/workspaces"
        workspace = owner.post(prefix, json={
            "name": "Internal", "slug": "internal",
        }).raise_for_status().json()["id"]
        prefix += f"/{workspace}"
        upload = {"file": ("evidence.txt", b"The mirror assembly uses token AZURE-994.")}
        document = owner.post(prefix + "/documents", files=upload).raise_for_status().json()["id"]
        assert owner.post(prefix + "/documents", files=upload).status_code == 409
        deadline = time.monotonic() + 120
        while True:
            items = owner.get(prefix + "/documents").raise_for_status().json()
            assert items[0]["status"] != "failed", items
            if items[0]["status"] == "completed":
                break
            assert time.monotonic() < deadline
            time.sleep(.25)
        body = {"query": "AZURE-994", "document_ids": [document]}
        assert stranger.post(prefix + "/search", json=body).status_code in {403, 404}
        stranger_id = UUID(stranger.get("/auth/me").raise_for_status().json()["id"])

        async def join_workspace():
            await database.init_database()
            try:
                async with database.session_factory() as session:
                    session.add_all([
                        OrganizationMember(
                            organization_id=UUID(org), user_id=stranger_id, role="member",
                        ),
                        WorkspaceMember(
                            workspace_id=UUID(workspace), user_id=stranger_id, role="member",
                        ),
                    ])
                    await session.commit()
            finally:
                await database.close_database()

        asyncio.run(join_workspace())
        assert stranger.get(prefix + "/documents").raise_for_status().json() == []
        assert stranger.post(prefix + "/search", json=body).status_code == 404
        assert stranger.post(prefix + "/search/documents", json=body).status_code == 404
        assert owner.post(prefix + "/search", json={**body, "page": 99}).json() == []
        assert owner.post(prefix + "/search", json={**body, "document_ids": []}).json() == []
        for strategy in ("semantic", "keyword", "hybrid"):
            hits = owner.post(prefix + "/search", json={
                **body, "strategy": strategy,
            }).raise_for_status().json()
            assert hits[0]["document_id"] == document
            assert hits[0]["strategy"] == strategy
            assert hits[0]["rank"] == 1
        context = owner.post(prefix + "/search/section", json={
            "source_id": hits[0]["source_id"], "document_ids": [document],
        }).raise_for_status().json()
        assert "AZURE-994" in context[0]["text"]
        metadata_path = prefix + f"/documents/{document}/policy-metadata"
        policy = {"version": "2", "valid_from": "2030-01-01", "open_ended": True, "verified": True}
        assert stranger.put(metadata_path, json=policy).status_code == 404
        assert owner.put(metadata_path, json=policy).raise_for_status().json()["policy_sync_pending"] is True
        assert owner.post(prefix + "/search", json={**body, "as_of": "2029-12-31"}).json() == []
        for strategy in ("semantic", "keyword", "hybrid"):
            dated = owner.post(prefix + "/search", json={
                **body, "as_of": "2030-01-01", "strategy": strategy,
            }).raise_for_status().json()
            assert dated[0]["source_id"] == hits[0]["source_id"]
            assert dated[0]["policy_metadata"]["version"] == "2"
        deadline = time.monotonic() + 30
        while owner.get(prefix + "/documents").raise_for_status().json()[0]["policy_sync_pending"]:
            assert time.monotonic() < deadline
            time.sleep(.25)

        owner_id = UUID(owner.get("/auth/me").raise_for_status().json()["id"])

        async def indexed_metadata():
            name = collection(UUID(workspace), owner_id)
            async with hybrid_client() as qdrant:
                point = await qdrant.get(f"/collections/{name}/points/{hits[0]['source_id']}")
                return point.raise_for_status().json()["result"]["payload"]["policy_metadata"]

        assert asyncio.run(indexed_metadata())["version"] == "2"
        assert owner.delete(prefix + f"/documents/{document}").status_code == 204
        assert owner.post(prefix + "/search", json=body).status_code == 404
        assert owner.post(prefix + "/search", json={**body, "document_ids": []}).json() == []



def test_worker_recovers_committed_upload(monkeypatch):
    base = os.getenv("DOCUMIND_TEST_API")
    if not base:
        pytest.skip("Requires an isolated Phase 2 worker")
    marker = uuid4().hex
    auth = {"email": f"resume-{marker}@example.com", "password": uuid4().hex}
    with httpx.Client(base_url=base, timeout=30) as client:
        client.post("/auth/register", json={**auth, "display_name": "Worker recovery"}).raise_for_status()
        token = client.post("/auth/login", json=auth).raise_for_status().json()["access_token"]
        client.headers["Authorization"] = f"Bearer {token}"
        organization = client.post("/organizations", json={
            "name": "Recovery", "slug": f"recovery-{marker}",
        }).raise_for_status().json()["id"]
        prefix = f"/organizations/{organization}/workspaces"
        workspace = client.post(prefix, json={
            "name": "Recovery", "slug": "recovery",
        }).raise_for_status().json()["id"]
        documents = prefix + f"/{workspace}/documents"

        def failed_enqueue(_document_id):
            raise ConnectionError("Simulated loss of Redis delivery")

        monkeypatch.setattr(document_routes, "enqueue_document", failed_enqueue)
        with TestClient(app) as local:
            response = local.post(
                documents, headers=dict(client.headers),
                files={"file": ("recovery.txt", b"The committed upload survives queue delivery loss.")},
            )
        assert response.status_code == 503
        deadline = time.monotonic() + 60
        while True:
            pending, = client.get(documents).raise_for_status().json()
            assert pending["status"] != "failed"
            if pending["status"] == "completed":
                break
            assert time.monotonic() < deadline
            time.sleep(.5)
        assert client.delete(documents + "/" + pending["id"]).status_code == 204


@pytest.mark.asyncio
async def test_transient_ingestion_errors_remain_pending_until_retry_budget_is_exhausted(monkeypatch):
    document = SimpleNamespace(id=uuid4(), status="uploaded")
    job = SimpleNamespace(id=uuid4(), attempt=1, status="queued", error=None)
    session = AsyncMock()

    async def get(model, *args, **kwargs):
        return document if model is Document else job

    session.get.side_effect = get
    session.scalar.side_effect = [job, SimpleNamespace(object_key="synthetic")] * 3

    @asynccontextmanager
    async def factory():
        yield session

    def unavailable(_key):
        raise httpx.ReadTimeout("synthetic transport interruption")

    monkeypatch.setattr(ingestion, "init_database", AsyncMock())
    monkeypatch.setattr(database, "session_factory", factory)
    monkeypatch.setattr(ingestion, "download_object", unavailable)
    for expected in (2, 3):
        with pytest.raises(ingestion.RetryDocumentProcessing) as failure:
            await ingestion.process_document(document.id)
        assert failure.value.attempt == expected
        assert (document.status, job.status, job.error) == ("uploaded", "retrying", None)
    with pytest.raises(httpx.ReadTimeout):
        await ingestion.process_document(document.id)
    assert (document.status, job.status, job.attempt) == ("failed", "failed", 3)
