"""Run paired answer evaluation against disposable, synthetic-only app services."""
import asyncio
import csv
import json
import os
from io import StringIO
from pathlib import Path
from time import perf_counter
from uuid import UUID, uuid4

import httpx
from sqlalchemy import select

from app.core.config import get_settings
from app.core.database import close_database, get_db_session
from app.ingestion.service import process_document
from app.main import app
from app.models.platform import AuditLog


async def main() -> None:
    if os.environ.get("DOCUMIND_EVAL_ISOLATED") != "1":
        raise SystemExit("Use disposable app services and set DOCUMIND_EVAL_ISOLATED=1.")
    root = Path(__file__).resolve().parents[1]
    dataset = json.loads((root / "examples/answer-evaluation.json").read_text(encoding="utf-8"))
    use_agent = os.environ.get("DOCUMIND_EVAL_CLOUD") == "1"
    auto_cloud = os.environ.get("DOCUMIND_EVAL_AUTO_CLOUD") == "1"
    credentials = {"email": f"eval-{uuid4().hex}@example.com", "password": "a-synthetic-evaluation-password"}

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        async def post(url, **kwargs):
            response = await client.post(url, **kwargs)
            response.raise_for_status()
            return response.json()

        await post("/auth/register", json={**credentials, "display_name": "Synthetic Evaluation"})
        token = await post("/auth/login", json=credentials)
        client.headers["Authorization"] = f"Bearer {token['access_token']}"
        organization = await post(
            "/organizations", json={"name": "Evaluation", "slug": f"eval-{uuid4().hex}"},
        )
        org_url = f"/organizations/{organization['id']}/workspaces"
        workspace = await post(org_url, json={"name": "Synthetic", "slug": "synthetic"})
        base = f"{org_url}/{workspace['id']}"
        document_ids = {}
        for alias, fixture in dataset["documents"].items():
            if "path" in fixture:
                path = root / fixture["path"]
                file = (path.name, path.read_bytes(), "application/pdf")
            else:
                content = StringIO()
                csv.writer(content).writerows([["details"], [fixture["text"]]])
                file = (fixture["filename"], content.getvalue().encode(), "text/csv")
            document = await post(f"{base}/documents", files={"file": file})
            document_ids[alias] = document["id"]
            await process_document(UUID(document["id"]))

        selected_case = os.environ.get("DOCUMIND_EVAL_CASE")
        for case in dataset["cases"]:
            if selected_case and case["id"] != selected_case:
                continue
            if auto_cloud and not case["agent"]:
                continue
            modes = ["auto"] if auto_cloud else ["basic", "semantic", "auto"]
            if use_agent and case["agent"]:
                modes.append("agent")
            for mode in modes:
                conversation = await post(f"{base}/conversations", json={"title": "Evaluation"})
                started = perf_counter()
                answer = await post(f"{base}/conversations/{conversation['id']}/chat", json={
                    "question": case["question"], "document_ids": [
                        document_ids[alias] for alias in case["documents"]
                    ],
                    "mode": mode, "allow_cloud": mode == "agent" or auto_cloud,
                    "cloud_providers": list(get_settings().configured_providers()[:1])
                    if mode == "agent" or auto_cloud else [],
                })
                latency = round((perf_counter() - started) * 1000)
                async for session in get_db_session():
                    audit = await session.scalar(select(AuditLog).where(
                        AuditLog.resource_id == str(conversation["id"]),
                        AuditLog.action == "chat.answer",
                    ))
                    details = audit.details if audit else {}
                    break
                print(json.dumps({
                    "case": case["id"], "requested_mode": mode,
                    "actual_mode": answer["research_mode"], "ms": latency,
                    "provider": answer.get("cloud_provider"),
                    "provider_calls": details.get("provider_calls", {}),
                    "cloud_requests": details.get("cloud_requests", 0),
                    "cloud_tokens": details.get("cloud_tokens", 0),
                    "notice": answer["research_notice"], "text": answer["content"],
                    "steps": answer.get("research_steps", []),
                    "citations": [
                        {key: citation[key] for key in ("document_name", "page_number", "excerpt")}
                        for citation in answer["citations"]
                    ],
                }), flush=True)


if __name__ == "__main__":
    async def run() -> None:
        try:
            await main()
        finally:
            await close_database()

    asyncio.run(run())
