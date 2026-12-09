# DocuMind engineering instructions

## Architecture

- Keep Next.js and TypeScript as the browser layer and FastAPI as the application and authorization boundary. PostgreSQL is authoritative for identity, memberships, document metadata and conversation history. Redis serves sessions and ingestion jobs. RustFS holds original uploads. Qdrant holds derived indexes.
- Build one LLM-directed LangGraph for research in Phase 3. Use LangChain tool contracts and the official ChatGroq and ChatGoogleGenerativeAI integrations. The model decides when to retrieve, refine a query, answer or abstain. Bound execution by time and graph steps.
- Use local BGE dense embeddings and BM25 sparse retrieval with reciprocal rank fusion. Build a versioned Qdrant collection and backfill it alongside the current index. Use named vectors and Qdrant Query API prefetch for both channels. Since the existing Qdrant version predates tenant-scoped IDF, verify BM25 scoring isolation before enabling a shared sparse index.
- Resolve user, organization, workspace and document authorization in FastAPI and PostgreSQL. Pass scope to tools as trusted runtime context. Apply workspace and authorized document filters to both retrieval channels and verify returned IDs against current permissions before sending evidence to a provider. Require cloud policy approval and explicit consent for the current request and provider. Keep LangSmith opt-in and keep document text, credentials and identifiers out of exported traces by default.
- Keep prior messages available to the UI. Derive search objectives and authorized evidence from the current turn. Give the model only bounded, authorized context and cite actual retrieved document, page and chunk identities.

- Persist conversation state and graph checkpoints across application restarts. Scope reads and writes to the authenticated user, workspace, and conversation. Recheck current permissions and consent when resuming and keep durable state free of stale objectives or unauthorized evidence.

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

## Mandatory phase verification

1. Test all new functionality. Run regression tests for the functionality delivered by every earlier phase, including working behavior this phase must preserve.
2. Exercise the running application with browser and integration tests where applicable. Use an isolated test environment for tests that create or mutate records.
3. Check for broken imports, dependency conflicts, runtime errors, security regressions, and unexpected data changes. Verify that each running container contains the intended source or the build artifacts produced from it.
4. Investigate and resolve confirmed critical failures before advancing. Stop at the current phase while any critical acceptance requirement remains unmet.
   Controlled exception for Phase 4 from `7870376`: the owner authorized independent implementation and offline verification while external providers block Phase 3 live acceptance. Keep every unresolved Phase 3 check open, including grounded-answer reliability and Groq authentication. Record the development hybrid MRR difference (0.9611 observed, 0.9667 frozen) for separate investigation. This exception leaves independent security and regression gates in force.
5. Report actual test evidence, remaining limitations, and blocked checks. Mocked provider tests can verify contracts and error handling. Claims about LLM reasoning require live provider evidence.
6. Create a recoverable local Git checkpoint after successful verification.

Preserve working functionality throughout development. Keep tests and expected results tied to intended behavior. Never weaken a test or change its expected result merely to make it pass. Never add question-specific fixes or document-specific rules. Hybrid retrieval, durable memory, genuine LLM-directed reasoning, authorization, and privacy are mandatory architecture requirements.


## Official references

- [LangChain Agent Skills](https://github.com/langchain-ai/langchain-skills)
- [LangChain dependency skill](https://github.com/langchain-ai/langchain-skills/blob/main/config/skills/langchain-dependencies/SKILL.md)
- [LangGraph agentic RAG](https://docs.langchain.com/oss/python/langgraph/agentic-rag)
- [Qdrant Agent Skills](https://github.com/qdrant/skills)
- [Qdrant hybrid search skill](https://github.com/qdrant/skills/blob/main/skills/qdrant-search-quality/search-strategies/hybrid-search/SKILL.md)
- [Qdrant multitenancy skill](https://github.com/qdrant/skills/blob/main/skills/qdrant-multitenancy/SKILL.md)

## Phase 4 memory decisions

- Bind recovery to the same authorized conversation, request ID, provider and selected documents. Reconfirm consent and authorization before any retry. Restart interrupted research with a clean working state, and return an already committed answer for an identical approved retry.
- Use bounded historical questions and outcome labels for context. Never use earlier answers, excerpts, calculations or hypothetical inputs as current evidence. Keep the optional PostgreSQL semantic Store off by default.

## Phase 3 implementation decisions

- Bind cloud consent to the current chat submission, an explicitly selected provider and the resolved document IDs. Use the Phase 2 scoped retrieval functions from one LangGraph tool loop.
- Store only execution progress and counts in PostgreSQL graph checkpoints. Keep provider messages, excerpts, tool queries and approval out of those checkpoints. Require a fresh approved request after an interrupted turn.
- Use provider-reported quota failures and credentials errors when judging live acceptance. Verify source identities and calculator provenance at the backend boundary. Record tool execution and source discovery in local audit logs without exporting research data to LangSmith.
