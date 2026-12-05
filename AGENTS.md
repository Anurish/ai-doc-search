# DocuMind engineering instructions

## Architecture

- Keep Next.js and TypeScript as the browser layer and FastAPI as the application and authorization boundary. PostgreSQL is authoritative for identity, memberships, document metadata and conversation history. Redis serves sessions and ingestion jobs. RustFS holds original uploads. Qdrant holds derived indexes.
- Build one LLM-directed LangGraph for research in Phase 2. Use LangChain tool contracts and the official ChatGroq and ChatGoogleGenerativeAI integrations. The model decides when to retrieve, refine a query, answer or abstain. Bound execution by time and graph steps.
- Use local BGE dense embeddings and BM25 sparse retrieval with reciprocal rank fusion. Build a versioned Qdrant collection and backfill it alongside the current index. Use named vectors and Qdrant Query API prefetch for both channels. Since the existing Qdrant version predates tenant-scoped IDF, verify BM25 scoring isolation before enabling a shared sparse index.
- Resolve user, organization, workspace and document authorization in FastAPI and PostgreSQL. Pass scope to tools as trusted runtime context. Apply workspace and authorized document filters to both retrieval channels and verify returned IDs against current permissions before sending evidence to a provider. Require cloud policy approval and explicit consent for the current request and provider. Keep LangSmith opt-in and keep document text, credentials and identifiers out of exported traces by default.
- Keep prior messages available to the UI. Derive search objectives and authorized evidence from the current turn. Give the model only bounded, authorized context and cite actual retrieved document, page and chunk identities.

## Conventions

- Use typed FastAPI request and response models, async database and network I/O, and typed graph state. Keep endpoint handlers thin. Reuse authentication and workspace access helpers. Keep application authorization out of prompts.
- Keep schema changes additive and reversible. Keep ingestion retries idempotent. Verify compatibility with old records and index versions. Keep Docker volume names and PostgreSQL migration history stable.
- Pin direct dependencies and regenerate lockfiles together. Check official package metadata and documentation, resolve in the deployment runtime and run pip check and the frontend build before accepting dependency changes.
- Use Pytest for backend contracts and Playwright for browser workflows. Verify service health, session authentication, document access and permissions against real services. Verify reasoning separately using live provider calls and authorized test documents.

## Prohibited shortcuts

- Never substitute regex rules, scenario dispatch or hardcoded document answers for model reasoning.
- Never introduce multiple competing research engines or optimize for zero model calls at the expense of reasoning.
- Never carry stale objectives, prior provider consent or unauthorized evidence into a turn.
- Never stack redundant validation and model review layers. Validate trust boundaries, tool arguments, structured outputs and citation identity where needed.
- Never claim live reasoning from mocked provider responses or application reliability from unit tests alone.
- Never copy the retired AI engine back into the active application.

## Official references

- [LangChain Agent Skills](https://github.com/langchain-ai/langchain-skills)
- [LangChain dependency skill](https://github.com/langchain-ai/langchain-skills/blob/main/config/skills/langchain-dependencies/SKILL.md)
- [LangGraph agentic RAG](https://docs.langchain.com/oss/python/langgraph/agentic-rag)
- [Qdrant Agent Skills](https://github.com/qdrant/skills)
- [Qdrant hybrid search skill](https://github.com/qdrant/skills/blob/main/skills/qdrant-search-quality/search-strategies/hybrid-search/SKILL.md)
- [Qdrant multitenancy skill](https://github.com/qdrant/skills/blob/main/skills/qdrant-multitenancy/SKILL.md)
