# DocuMind

DocuMind Phase 1 preserves account access, workspaces, document ingestion and downloads, and conversation history. New chat answers are temporarily unavailable while the research engine is rebuilt.

## Run locally

Copy .env.example to .env for a fresh environment. Keep the existing .env when reusing this checkout and its Docker volumes. Start with:

    docker compose up -d --build --wait
    docker compose ps -a

Open http://127.0.0.1:3000. The API readiness endpoint is http://127.0.0.1:8000/health/ready. Configure EMBEDDING_MODEL=BAAI/bge-small-en-v1.5 to enable local BGE indexing for the document library.

Use [AGENTS.md](AGENTS.md) for the replacement architecture and [API.md](docs/API.md) for the Phase 1 API surface.

## Recovery

Keep the pre-v3 workspace archive and database dump private because they contain local configuration and application data. Extract workspace.tar.gz into a separate directory to recover the original checkout, including its Git history and uncommitted files. Run Docker Compose from the recovered checkout to rebuild the original application against the existing named volumes. Keep a single checkout serving the Compose project at a time.

Restore postgres.dump into an isolated PostgreSQL 16 database with pg_restore --exit-on-error before attempting a disaster recovery restore. Normal application rollback can reuse the original database and object store because Phase 1 ships no schema changes. Keep the Compose volumes attached and avoid volume removal.
