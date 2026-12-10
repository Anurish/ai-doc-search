"""Compare disposable application logs with PostgreSQL summaries without printing inputs."""

import json
import os
import sys
from collections import Counter, defaultdict

import psycopg

from app.core.config import get_settings


def main():
    raw = sys.stdin.read()
    log_rows = []
    for line in raw.splitlines():
        start = line.find('{"')
        if start >= 0:
            try:
                log_rows.append(json.loads(line[start:]))
            except ValueError:
                continue
    by_turn = defaultdict(list)
    for entry in log_rows:
        by_turn[entry.get("correlation_id")].append(entry)
    settings = get_settings()
    dsn = settings.database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
    with psycopg.connect(dsn) as connection:
        traces = {
            trace["correlation_id"]: trace for (trace,) in connection.execute("""
                SELECT metadata->'execution_trace' FROM audit_logs
                WHERE action = 'chat.answer' AND metadata ? 'execution_trace'
            """)
        }
        citation_checks, citation_mismatches = connection.execute("""
            SELECT count(*), count(*) FILTER (WHERE
                citation.document_id <> chunk.document_id
                OR citation.page_number IS DISTINCT FROM chunk.page_number
                OR citation.section_name IS DISTINCT FROM chunk.section_name
                OR citation.document_name IS DISTINCT FROM document.original_filename
                OR NOT starts_with(chunk.content, citation.excerpt)
                OR document.uploader_id <> conversation.owner_id
                OR document.workspace_id <> conversation.workspace_id
                OR NOT coalesce(citation.document_id = ANY(message.document_ids), false)
            )
            FROM citations citation
            JOIN document_chunks chunk ON chunk.id = citation.chunk_id
            JOIN documents document ON document.id = chunk.document_id
            JOIN messages message ON message.id = citation.message_id
            JOIN conversations conversation ON conversation.id = message.conversation_id
        """).fetchone()
    trace_checks = trace_mismatches = missing_request_events = 0
    for completion in (row for row in log_rows if row.get("event") == "research_completed"):
        key = completion["correlation_id"]
        if key not in traces:
            continue
        trace_checks += 1
        expected = {name: value for name, value in traces[key].items() if name != "events"}
        summary = {name: value for name, value in completion.items() if name != "event"}
        steps = [{name: value for name, value in row.items() if name not in {"event", "correlation_id"}}
                 for row in by_turn[key] if row.get("event") == "research_step"]
        for step in steps:
            step.setdefault("detail", None)
            step.setdefault("retrieved", 0)
            step.setdefault("discovered", 0)
        trace_mismatches += int(summary != expected or steps != traces[key]["events"])
        missing_request_events += not any(
            row.get("event") == "request_completed" and row.get("status_code") == 200
            and (row.get("route") or "").endswith("/chat") for row in by_turn[key]
        )
    secret_values = {
        os.environ.get(key, "") for key in (
            "GROQ_API_KEY", "GEMINI_API_KEY", "JWT_SECRET", "POSTGRES_PASSWORD", "REDIS_PASSWORD",
            "QDRANT_API_KEY", "RUSTFS_ACCESS_KEY", "RUSTFS_SECRET_KEY",
        )
    } - {""}
    payload_fields = {"arguments", "excerpt", "question", "document_id", "source_ids", "question_text"}
    print(json.dumps({
        "correlated_persisted_trace_checks": trace_checks,
        "trace_mismatches": trace_mismatches,
        "missing_http_completion_events": missing_request_events,
        "retained_citation_identity_checks": citation_checks,
        "citation_identity_mismatches": citation_mismatches,
        "configured_credential_values_found_in_logs": sum(value in raw for value in secret_values),
        "protected_payload_fields_found": sum(bool(payload_fields & row.keys()) for row in log_rows),
        "http_5xx": dict(Counter(row["status_code"] for row in log_rows
                                 if row.get("event") == "request_completed" and row["status_code"] >= 500)),
    }, indent=2))


if __name__ == "__main__":
    main()
