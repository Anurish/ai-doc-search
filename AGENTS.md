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
   Controlled exception from `7870376`, continued for Phase 6 from `abd12cf`: the owner authorized independent implementation and offline verification while external providers block live acceptance. Keep every unresolved Phase 3–6 check open, including grounded-answer reliability and Groq authentication. This exception leaves independent security and regression gates in force.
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

## Phase 5 grounding decisions

- Keep corrective retrieval in the existing model-directed graph. Allow targeted refinements within the authorized selection and neighbor reads from current-turn chunks. Reserve provider calls and wall-clock time for synthesis and one same-provider grounding review. Stop searching after consecutive attempts add no new evidence.
- Reject claims with invalid references before semantic review. The review can accept individual claims and limitations and cannot introduce prose or citations. Emit verified citation numbers from the backend and confirm their chunk, document, page, section and excerpt against current scoped PostgreSQL rows before storing or returning a committed retry.
- Preserve exact current user excerpts for calculator operands and follow calculation references to original sources. Keep all review drafts, verdicts, retrieved excerpts and operand records outside durable graph checkpoints. Keep historical questions as reference-resolution context only.
- Keep the frozen retrieval evaluator and rankings independent from agent changes. The development hybrid MRR difference reproduced at 0.9611 versus 0.9667. The recently recruited staff question moved from rank 2 to 3. Keep the cause of the tie or ordering difference open pending evidence.

## Phase 6 security and reliability decisions

- Keep pending cloud approval in PostgreSQL at the authenticated application boundary. Bind a single-use, expiring challenge to the owned conversation, request, question, selected provider, document set and disclosed data categories. Consume it before external calls. Require fresh approval for interrupted and committed retries and preserve the committed response identity.
- Recheck authorization before provider attempts and scope every retrieval operation through FastAPI and PostgreSQL. Keep prior questions out of cloud context when their category is excluded. Discard unavailable evidence from visible assistant history and clear conversation-owned checkpoints and semantic memory on authorized deletion.
- Use a bounded same-provider retry for short rate-limit or service-unavailable responses when time and call budgets permit. Keep time for synthesis and verification after a corrective lookup fails. Report the provider outcome without logging raw errors or protected payloads. Keep outstanding Phase 3–5 live evaluations and the hybrid ranking difference open under the controlled exception.

## Phase 3 implementation decisions

- Bind cloud consent to the current chat submission, an explicitly selected provider and the resolved document IDs. Use the Phase 2 scoped retrieval functions from one LangGraph tool loop.
- Store only execution progress and counts in PostgreSQL graph checkpoints. Keep provider messages, excerpts, tool queries and approval out of those checkpoints. Require a fresh approved request after an interrupted turn.
- Use provider-reported quota failures and credentials errors when judging live acceptance. Verify source identities and calculator provenance at the backend boundary. Record tool execution and source discovery in local audit logs without exporting research data to LangSmith.

## Phase 7 frontend and observability decisions

- Freeze the current question, provider, document selection and memory preference before opening the cloud challenge. Let the user approve or decline the pending challenge and handle its expiration before dispatch. Show real browser request stages and keep in-flight execution subject to its existing server time and call limits.
- Reconcile retries by authenticated conversation and request identity. Lock the conversation and check the original local request fingerprint before reusing a committed result. Revalidate the cited evidence and preserve the committed message identity. Restart interrupted cloud attempts with fresh approval and a clean graph.
- Use a browser-generated UUID for the logical submission and carry it through HTTP, execution events and the persisted execution summary. Emit structured, content-free application logs, and show provider-reported token counts separately from internal token estimates. Keep hosted tracing outside the research flow.
- Opt in to configured semantic memory per new browser submission. Clearing memory leaves the conversation timeline visible and excludes pre-clear questions from future context. Withhold deleted evidence from the current view and restored history.
- Continue the controlled provider exception in Phase 7. Keep Phase 3–6 live findings and the frozen hybrid ordering variation open. Exercise browser workflows through visible controls, and report provider failures separately from offline contracts.

## Phase 8 evaluation decisions

- Keep development cases, held-out cases and the exact historical regression questions outside the application. Record the application and held-out judgments before the final held-out run. When a held-out finding drives a source change, use fresh independent cases for the next release judgment.
- Count attempted, blocked, failed, partial, complete and unattempted cases explicitly. Only answers from a real provider are eligible for live semantic review. Keep arithmetic, citation identity, browser and provider-fixture verification distinct from live factual and grounding acceptance.
- Protect both configured object-store credential components at the existing cloud payload boundary. Verify denial and response redaction against the isolated API.
- The recurring Phase 2 development MRR difference is explained by Qdrant 1.15.4 returning the recruiting query's equal-score passages in either order. Keep the evaluator and frozen hybrid ranking configuration intact, and report the observed order for the measured run.
- Continue the controlled provider exception for independent verification and keep unresolved Phase 3–7 live checks open. Phase 8 release acceptance requires held-out factual, conversational, grounding and live completion evidence in addition to the security and browser gates.

## Phase 9 local release preparation

- Classify the candidate as DocuMind V3 Release Candidate until independently measured live acceptance targets pass. Offline software verification is not production readiness.
- Before replacing existing services, verify the current Compose project and health, take and validate a recoverable PostgreSQL backup, back up original RustFS objects, and tag current API and frontend images. Keep every existing volume and account/document/conversation record. Do not merge, push, publish or deploy externally.
- Keep services within the existing Compose application project. Remove only a test container/network whose project labels and data ownership are confirmed; never remove application volumes.
- Verify running API and worker sources/build identity, frontend/API readiness, existing data counts, authentication, ingestion, hybrid retrieval, agent tools, memory, citation integrity, consent, security, execution traces and restart recovery after local rollout. Investigate runtime failures before accepting.
- Keep provider keys in ignored local environment configuration. Never print, log or commit them. A configured key is not a validated key; use a consented synthetic provider smoke check and preserve blocked live acceptance when a provider is unavailable.
- Document the ten manual browser acceptance questions with required synthetic sources and expected evidence. Do not add scenario-specific answer logic or adjust evaluation criteria.
- Keep Phase 9's Docker deployment evidence distinct from browser and live-provider acceptance. The local application can be manually testable while the Release Candidate remains short of production readiness. Record any shortened or interrupted regression run and never describe it as the complete cumulative suite.
