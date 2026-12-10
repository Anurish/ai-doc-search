# DocuMind V3 architecture

```mermaid
flowchart LR
    Browser[Next.js UI] -->|Session, question, selected IDs, mode and provider| API[FastAPI auth and authorization]
    API --> DB[(PostgreSQL identity, documents, messages, consent, checkpoints)]
    API --> Redis[(Redis sessions and ingestion queue)]
    Redis --> Worker[Ingestion worker]
    Worker -->|Original files| Object[(RustFS)]
    Worker -->|Chunks and local vectors| Vector[(Qdrant versioned collection)]
    API -->|Scope-checked search| Vector
    API --> Graph[Single LangGraph research agent]
    Graph --> Tools[Model-selected search, section read and calculator tools]
    Tools --> API
    Graph -->|Verified claims, limits and citations| DB
    API -->|Correlated response and execution summary| Browser
```

The browser submits an explicit question, conversation identity, selected document IDs, execution mode, provider and current-turn consent. FastAPI resolves the authenticated user and workspace, checks document access and binds consent before a provider request. One LangGraph uses the selected official Groq or Gemini integration to decide whether to search, refine, read neighboring sections, calculate or answer. Tool scope comes from trusted request context rather than model arguments. See [agent and memory](AGENT_MEMORY.md).

Documents are retained in RustFS; PostgreSQL owns identities, document and chunk metadata, conversations, approval state and graph checkpoints; Redis supports sessions and idempotent ingestion jobs; Qdrant stores versioned BGE dense and BM25 sparse indexes. Search prefetches both channels with tenant-scoped IDF and native reciprocal rank fusion. This configuration is frozen; see [hybrid search](HYBRID_SEARCH.md).

The API validates evidence identities, claim references and citation metadata before persisting or returning an answer. Optional semantic memory is opt-in and off by default. Local structured execution traces carry one correlation ID and avoid document text, prompts, credentials and private memory. LangSmith is optional and research trace export is suppressed by default. See [security and privacy](SECURITY_AUDIT.md).

Services remain under the existing Compose project. Local rollback keeps the same volumes and restores image tags; deployment must not invoke volume deletion. Phase results and the current release-candidate status are in [Phase 8](phase-8.md) and [Phase 9](phase-9.md).
