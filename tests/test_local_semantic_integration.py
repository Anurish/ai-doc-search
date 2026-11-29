import os
from uuid import UUID, uuid4

import httpx
import pytest

from app.core.database import close_database
from app.ingestion.service import process_document
from app.main import app


@pytest.mark.skipif(
    os.environ.get("RUN_REAL_EMBEDDINGS") != "1",
    reason="Optional CPU model and isolated infrastructure required",
)
async def test_local_model_upload_search_and_delete():
    email = f"semantic-{uuid4().hex}@example.com"
    credentials = {"email": email, "password": "a-synthetic-test-password"}
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            user = await client.post("/auth/register", json={**credentials, "display_name": "Synthetic"})
            assert user.status_code == 201
            token = await client.post("/auth/login", json=credentials)
            client.headers["Authorization"] = f"Bearer {token.json()['access_token']}"
            org = await client.post(
                "/organizations", json={"name": "Synthetic", "slug": f"semantic-{uuid4().hex}"},
            )
            org_url = f"/organizations/{org.json()['id']}/workspaces"
            workspace = await client.post(org_url, json={"name": "Contracts", "slug": "contracts"})
            base = f"{org_url}/{workspace.json()['id']}"
            upload = await client.post(
                f"{base}/documents",
                files={"file": ("warranty.csv", b"coverage\nHardware is covered for six months after purchase.\n", "text/csv")},
            )
            assert upload.status_code == 201
            document_id = upload.json()["id"]
            await process_document(UUID(document_id))
            result = await client.post(
                f"{base}/search", json={"query": "When does the hardware guarantee end?",
                                        "document_ids": [document_id]},
            )
            assert result.status_code == 200
            assert any(
                item["document_id"] == document_id and item["_semantic_match"]
                and "six months" in item["content"]
                for item in result.json()
            )
            assert (await client.delete(f"{base}/documents/{document_id}")).status_code == 204
            again = await client.post(f"{base}/search", json={"query": "hardware warranty"})
            assert again.status_code == 200 and again.json() == []
    finally:
        await close_database()
