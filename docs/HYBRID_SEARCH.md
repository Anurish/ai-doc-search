# Hybrid retrieval

## Indexed representation

The ingestion worker parses and chunks supported uploads, preserves source locations where available, embeds chunks locally with BGE, and derives BM25 sparse vectors. PostgreSQL remains authoritative for current user, workspace and document permissions; Qdrant points are derived indexes. Versioned collections preserve compatibility while backfill and deletion use stable chunk identities.

## Search flow

FastAPI accepts an explicit authorized document selection. It independently prefetches dense BGE and sparse BM25 candidates from the authorized versioned collection, then asks Qdrant 1.15.4 to apply reciprocal rank fusion. The server rechecks candidate identities against current PostgreSQL scope before evidence reaches the agent or browser. Empty selection does not broaden the search. Local Search returns retrieval evidence; Agentic Research lets the selected LLM decide how and when to call the same scoped retrieval tools, refine, read adjacent chunks or calculate.

```mermaid
flowchart LR
    Q[Question and authorized document IDs] --> D[BGE dense prefetch]
    Q --> S[BM25 sparse prefetch]
    D --> R[Qdrant reciprocal rank fusion]
    S --> R
    R --> V[PostgreSQL identity and permission recheck]
    V --> E[Authorized chunks with source locations]
    E --> A[Local Search result or agent evidence]
```

## Frozen configuration and evaluation

Do not change embedding model, BM25 settings, prefetch sizes or fusion strategy without a confirmed critical reason and a separate predeclared benchmark. The Phase 2 frozen benchmark remains 30 development and 20 held-out queries. Recall@5 was 1.0 on both sets; MRR was 0.9611 and 0.9125. The development MRR variation from 0.9667 was traced to Qdrant returning the equal-score recruiting and equipment passages in either order (policy-hybrid ranks 2 or 3; score 0.6666667). This is a tie-order variation, not a retrieval configuration change. Phase 8 additionally measured separate evaluation corpora; see [Phase 8](phase-8.md).

Reproduce with the commands in [Phase 2](phase-2.md) and [Phase 8](phase-8.md). Keep live semantic answer evaluation separate from retrieval ranking. Do not tune against held-out questions or claim search results prove answer correctness.
