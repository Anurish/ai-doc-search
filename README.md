# DocuMind V3 Release Candidate

DocuMind is a local document research application for shared workspaces. Upload and preview documents, search a selected set of sources, and revisit conversations with citations that open the original passages. Live provider acceptance remains open.

## Run in GitHub Codespaces

[![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/Anurish/ai-doc-search/tree/main)

Choose `main`, the **DocuMind V3** configuration, and the **2-core, 8 GB RAM** machine. Use your personal Codespaces allowance. The stack starts when the Codespace starts. To start it manually, run `bash .devcontainer/documind.sh up`, then open port **3000** from the **Ports** tab. Local retrieval works with a synthetic account and documents before adding optional Google or Gmail credentials.

The [Codespaces guide](docs/codespaces.md) covers secrets, OAuth, temporary public access, stop and restart commands, and the free usage limits.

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

Open [the app](http://127.0.0.1:3000/app), register, create an organization and workspace, and upload a document. Wait until indexing completes, then select the document in the AI Assistant. Check [API readiness](http://127.0.0.1:8000/health/ready) if startup stalls. See the [deployment and rollback guide](docs/DEPLOYMENT_GUIDE.md) before replacing an existing installation.

DocuMind supports email registration, verification, password recovery, Google Sign-In, and account management. Configure an SMTP relay such as Gmail for verification and recovery, and a Google OAuth web client for Google Sign-In. Keep credentials in the ignored server-side `.env`. See the [authentication setup and limitations](docs/authentication.md).

## Architecture and features

- The redesigned Next.js and TypeScript interface brings the document library, version controls, scope picker, source previews, provider approval, and execution details into one workspace. FastAPI authorizes workspace and document access.
- PostgreSQL stores identity, memberships, document metadata, conversation history, and durable research checkpoints. Redis handles sessions and ingestion jobs. RustFS stores original uploads. Qdrant stores derived indexes.
- **Hybrid RAG** combines local BGE dense vectors and BM25 sparse retrieval using Qdrant reciprocal rank fusion (RRF).
- **Temporal RAG** uses document version and validity metadata to search evidence effective on a date or compare versions. **Graph RAG** follows relationships across documents through bounded multi-hop retrieval, with supporting passages for paths.
- **Automatic research** chooses local evidence or offers cloud research for more complex work. Provider routing considers configured model capability, cost, latency, and cooldowns. The user approves the named provider and disclosed data for each cloud request.
- **Agentic and corrective research** uses one model-directed LangGraph for search, reformulation, graph traversal, neighboring passages, and arithmetic with source provenance. Duplicate results exhaust the current strategy. Other strategies and calculations can proceed within the turn budget. Grounding review checks claims against cited passages and reports unresolved parts. Provider failure recovery keeps authorized evidence available for a partial answer.
- **Persistent conversational and episodic memory** keeps the timeline and uses bounded prior questions and outcomes to resolve follow-ups. Fresh approval and current authorization govern retries. Optional semantic memory requires configuration and browser opt-in. Checkpoints retain execution progress without storing provider messages or excerpts.

To enable cloud research, set `RESEARCH_CLOUD_ENABLED=true` and configure the selected provider's `GROQ_API_KEY`, `GEMINI_API_KEY`, or `OPENAI_API_KEY` in ignored `.env`. The current request must receive explicit approval for the provider and disclosed data. A provider failure can return authorized local evidence and may offer a new approval for another provider.

[Architecture](docs/ARCHITECTURE.md) · [API](docs/API.md) · [Agent and memory](docs/AGENT_MEMORY.md) · [Security](docs/SECURITY_AUDIT.md) · [Account authentication and setup](docs/authentication.md)

### System architecture

```mermaid
flowchart LR
    UI["Next.js workspace"] --> API["FastAPI authorization"]
    API --> DB[("PostgreSQL")]
    API --> Redis[("Redis sessions and jobs")]
    Redis --> Worker["Ingestion worker"]
    Worker --> Storage[("RustFS originals")]
    Worker --> DB
    Worker --> Qdrant[("Qdrant dense and sparse indexes")]
    API --> Qdrant
    API --> Graph["LangGraph research"]
    Graph --> API
```

### Research workflow

```mermaid
flowchart TD
    Question["Question and document scope"] --> Scope["Authorize request"]
    Scope --> Mode{"Research mode"}
    Mode --> Local["Local hybrid search"]
    Mode --> Consent{"Approve named provider?"}
    Consent -->|Decline| Local
    Consent -->|Approve| Agent["LangGraph chooses next action"]
    Agent --> Tools["Hybrid, temporal, graph, neighbor or calculator tool"]
    Tools --> Agent
    Agent -->|Synthesize or budget reached| Review["Grounding and citation checks"]
    Agent -->|Provider failure| Recovery["Retain authorized evidence"]
    Local --> Result["Cited answer or partial findings"]
    Review --> Result
    Recovery --> Result
```

### Interface preview

Screenshots use synthetic documents and show the document library, local evidence, and cloud approval. Some labels reflect the earlier interface.

| Document library | Cited search | Cloud consent |
| --- | --- | --- |
| ![Synthetic document library](docs/screenshots/document-library.png) | ![Local search with an expanded citation](docs/screenshots/basic-search.png) | ![Provider-specific approval prompt](docs/screenshots/cloud-consent.png) |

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
