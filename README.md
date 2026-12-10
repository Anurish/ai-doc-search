# DocuMind V3 Release Candidate

DocuMind is a local document research application. The V3 candidate combines a Next.js browser app, FastAPI authorization boundary, a model-directed LangGraph research agent, BGE and BM25 hybrid retrieval with Qdrant reciprocal rank fusion, PostgreSQL-backed conversations and checkpoints, and optional semantic memory. The candidate is **not production-ready**: live acceptance remains blocked by external provider availability, and Phase 9 deployment is currently blocked because Docker Desktop is stopped. See [Phase 8 evaluation](docs/phase-8.md) and [Phase 9 deployment report](docs/phase-9.md).

## Run locally

For a fresh environment, copy `.env.example` to `.env` and set local secrets. When reusing this checkout, preserve its existing `.env` and Docker volumes. Keep credentials out of Git, logs and chat. Start with PowerShell:

```powershell
docker compose up -d --build --wait
docker compose ps -a
```

Open [http://localhost:3000/app](http://localhost:3000/app). The API readiness endpoint is [http://127.0.0.1:8000/health/ready](http://127.0.0.1:8000/health/ready). Set `EMBEDDING_MODEL=BAAI/bge-small-en-v1.5` to enable local BGE indexing. The existing Compose project runs PostgreSQL, Redis, RustFS, Qdrant, API, worker and frontend. Never remove volumes during an upgrade or rollback.

New conversations start in **Automatic** mode. Straightforward factual questions use local hybrid retrieval and show cited passages. General analysis, calculations, comparisons, and follow-ups route to the existing LangGraph and require an explicit, provider-specific approval before any cloud request. **Local Search**, **Agentic Research**, and provider choices remain available under Research Options. Automatic routing only chooses the execution path; it does not generate or change answers.

Cloud research is disabled by default. Set `RESEARCH_CLOUD_ENABLED=true` to expose configured providers. Groq, Gemini, and OpenAI use the same LangGraph, tools, authorization, checkpoints, grounding, and citation validation. Configure `GROQ_API_KEY`, `GEMINI_API_KEY`, or `OPENAI_API_KEY` only in ignored `.env`. `OPENAI_MODEL` defaults to `gpt-5.4-mini`; each provider model can be configured independently. Provider failures never silently switch models. An approved request names the provider before any cloud call. A nonempty key and a listed model do not establish available billing or successful inference.

The OpenAI key currently authenticates against the official model catalog and the catalog lists `gpt-5.4-mini-2026-03-17`. The controlled inference check returned HTTP 429 `credit_balance_exhausted`, so no OpenAI agentic browser result is considered a pass until credits are available. The previous Groq and Gemini live limitations remain open. Never paste keys into chat, logs, support requests, or Git.

## Architecture and operations

- [System architecture](docs/ARCHITECTURE.md)
- [Hybrid search and frozen retrieval results](docs/HYBRID_SEARCH.md)
- [Agent, tools and memory](docs/AGENT_MEMORY.md)
- [Security and privacy](docs/SECURITY_AUDIT.md)
- [Deployment, backup and rollback](docs/DEPLOYMENT_GUIDE.md)
- [API surface](docs/API.md)
- [Engineering and phase gates](AGENTS.md)

## Evaluation and limitations

Phase 8 reports the frozen benchmark, independent corpus design, software and browser evidence, unresolved live acceptance requirements, and resource measurements. Phase 9 includes ten copy-ready manual acceptance cases and the current deployment status. Offline tests do not establish genuine provider reasoning or production readiness.

## Recovery

Keep the pre-V3 workspace archive and database dump private. Extract the archive into a separate directory to recover its source and Git history. Restore a database dump to an isolated PostgreSQL database with `pg_restore --exit-on-error` before disaster recovery. Normal application rollback should keep the existing Docker volumes attached. Follow the [rollback guide](docs/DEPLOYMENT_GUIDE.md); never run `docker compose down -v` or delete data volumes.
