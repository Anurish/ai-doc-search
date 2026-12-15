# DocuMind V3 Release Candidate

DocuMind is a local document research application for shared workspaces. Upload and preview documents, search a selected set of sources, and revisit conversations with citations that open the original passages. Live provider acceptance remains open.

## Run locally

Use Docker Desktop or Docker Engine with Docker Compose v2. From the repository root, copy the environment template for a fresh installation. Keep your existing `.env` and named volumes when upgrading.

```powershell
Copy-Item .env.example .env
```

Replace the credential placeholders in `.env`, including the database, Redis, Qdrant, and RustFS credentials. Use a random JWT signing secret of at least 32 bytes. Set `EMBEDDING_MODEL=BAAI/bge-small-en-v1.5` for local indexing and allow the first model download. Leave cloud research disabled for local use.

```powershell
docker compose up -d --build --wait
docker compose ps
```

Open [the app](http://localhost:3000/app), register, create an organization and workspace, and upload a document. Wait until indexing completes, then select the document in the AI Assistant. Check [API readiness](http://127.0.0.1:8000/health/ready) if startup stalls. See the [deployment and rollback guide](docs/DEPLOYMENT_GUIDE.md) before replacing an existing installation.

## Architecture and features

- Next.js and TypeScript provide the document library, conversation UI, source previews, provider approval, and execution details. FastAPI authorizes workspace and document access.
- PostgreSQL stores identity, memberships, document metadata, conversation history, and durable research checkpoints. Redis handles sessions and ingestion jobs. RustFS stores original uploads. Qdrant stores derived indexes.
- Automatic mode can answer straightforward questions using local evidence or offer cloud research for more complex work. Local Search combines local BGE dense vectors and BM25 sparse retrieval with reciprocal rank fusion.
- Agentic Research uses one model-directed LangGraph for hybrid search, temporal policy versions, graph traversal, neighboring passages, and arithmetic with source provenance. Repeated duplicate results exhaust the current strategy. Other strategies and calculations can proceed within the turn budget. Grounding review checks claims against actual source identities and reports unresolved parts.
- Conversation history survives restarts. Fresh approval and current authorization govern retries. Optional semantic memory requires configuration and browser opt-in. Checkpoints retain execution progress without storing provider messages or excerpts.

To enable cloud research, set `RESEARCH_CLOUD_ENABLED=true` and configure the selected provider's `GROQ_API_KEY`, `GEMINI_API_KEY`, or `OPENAI_API_KEY` in ignored `.env`. The current request must receive explicit approval for the provider and disclosed data. A provider failure can return authorized local evidence and may offer a new approval for another provider.

[Architecture](docs/ARCHITECTURE.md) · [API](docs/API.md) · [Agent and memory](docs/AGENT_MEMORY.md) · [Security](docs/SECURITY_AUDIT.md)

## Benchmarks and verification

| Measurement | Recorded result |
| --- | --- |
| Frozen hybrid retrieval, 30 development and 20 held-out queries | Recall@5 of 1.0 on both. MRR of 0.9611 development and 0.9125 held-out. The earlier development MRR of 0.9667 differs because Qdrant can swap two equally scored passages. |
| Dated local search, one synthetic PDF | First-response latency dropped from 4,622 ms to 2,374 ms. Median across three warm repeats dropped from 1,486 ms to 400 ms. This small benchmark describes that workload. |
| Final isolated backend regression | 146 passed. Eleven warnings concerned the test JWT key length. |
| Local rollout | API and worker source matched the workspace. Readiness, authentication boundary, frontend HTTP, and dependency checks passed. Eight saved citations retained matching document, chunk, page, section, and excerpt identities. |

[Hybrid benchmark](docs/HYBRID_SEARCH.md) · [Latency measurements](docs/automatic-optimization.md) · [Stopping-rule audit and browser results](docs/research-stopping-audit.md)

## Known limitations

The broad offline browser run reported **10 passed, 10 failed, and 9 skipped**. Serial or fixture-specific runs subsequently passed workspace isolation, corrective retrieval and arithmetic, provider failure recovery, graph and temporal paraphrases, and provider routing. Open failures include ambiguous Provider controls, local history and replay workflows, concurrent conversations, incomplete historical local evidence, and a temporal recovery fixture that omits a 21-day entitlement on both the previous and current builds.

Prior live checks found Groq authentication rejection, Gemini unavailability, and OpenAI inference blocked by exhausted credits. Historical and held-out live grounding, completion, and conversational quality remain open. The final diagnostic work used offline fixtures without consuming cloud quota.

[Detailed failures and skips](docs/research-stopping-audit.md) · [Phase 8 evaluation](docs/phase-8.md) · [Manual acceptance and deployment](docs/phase-9.md)
