# Phase 2 document ingestion and retrieval

FastAPI scopes every retrieval request to an authenticated user, workspace, and explicit document IDs. An empty scope returns no evidence. Search verifies access in PostgreSQL before and after Qdrant ranking. It returns excerpts and ranking metadata without classifying factual support or generating answers. Extracted document text and results render as text in the browser.

New uploads use the background worker and publish completed status after the new index is writable. PostgreSQL retains original document and chunk identities. A scoped checksum prevents duplicate uploads. Phase 1 formats and the download interface remain available. DOCX headings and table rows and PDF page numbers are preserved when extraction supports them. Scanned PDFs require OCR, and TXT and CSV must be UTF-8.

Qdrant uses a versioned owner and workspace collection to isolate BM25 IDF statistics with server v1.15. Named BGE and BM25 vectors are queried independently. Hybrid search sends tenant-scoped dense and sparse prefetches to the Qdrant Query API and uses native reciprocal rank fusion. Dense-only and sparse-only remain available for comparison. BGE and FastEmbed BM25 run locally on CPU. Model artifacts are cached in the existing Docker model volume.

The backfill command reads completed PostgreSQL chunks and adds their stable IDs to new collections. It verifies every document's indexed chunk IDs. It leaves existing collections and stored uploads available.

## Reproduce on an isolated stack

From the repository root in PowerShell:

    $phase = @('-p','documind-phase2','-f','compose.yaml','-f','compose.phase2-test.yaml')
    docker compose @phase up -d --build --wait
    docker compose @phase run --rm --no-deps -v "$($PWD):/test:ro" -w /test -e DOCUMIND_TEST_API=http://api:8000 api sh -c 'pip install -q pytest==9.0.3 pytest-asyncio==1.3.0 ruff==0.14.1 && ruff check --no-cache app tests && python -m pytest -p no:cacheprovider -q'
    docker compose @phase run --rm --no-deps -v "$($PWD)/tests/retrieval:/eval:ro" -e DOCUMIND_EVAL_URL=http://api:8000 --entrypoint python api /eval/evaluate.py

From the frontend directory:

    npm ci
    $env:DOCUMIND_WEB_URL = 'http://127.0.0.1:13000'
    $env:DOCUMIND_BROWSER_CHANNEL = 'msedge'
    npx playwright test --workers=1

Use a matching installed browser or Playwright Chromium. The test stack keeps operational data volumes separate and shares only the local artifact cache with the primary stack. Run the benchmark without other indexing or browser load for comparable latency measurements.

To backfill an existing stack, run the verified Phase 2 API image with the existing stack's service environment and network:

    docker compose run --rm --no-deps api python -m app.indexing.backfill

## Verification evidence

The frozen corpus used 20 synthetic documents from six categories, 30 development queries, 20 held-out queries, and a separate unsupported maternity leave question. Relevant passages were labelled in the fixture before evaluation. The evaluator sends requests to the actual Qdrant-backed API. It reports recall, reciprocal rank, ranking gain, latency, and queries whose fused rank fell below their dense rank. See [raw evaluation results](phase-2-evaluation.json).

| Split | Strategy | Recall@1 | Recall@5 | Recall@10 | MRR | nDCG@10 | Median / p95 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Development | BGE | 96.7% | 100% | 100% | 0.9833 | 0.9877 | 117.4 / 355.4 ms |
| Development | BM25 | 90.0% | 100% | 100% | 0.9400 | 0.9550 | 67.5 / 112.2 ms |
| Development | RRF | 93.3% | 100% | 100% | 0.9667 | 0.9754 | 102.5 / 150.4 ms |
| Held out | BGE | 95.0% | 100% | 100% | 0.9750 | 0.9815 | 145.1 / 237.5 ms |
| Held out | BM25 | 80.0% | 90% | 90% | 0.8225 | 0.8409 | 69.9 / 127.7 ms |
| Held out | RRF | 85.0% | 100% | 100% | 0.9125 | 0.9346 | 107.2 / 184.3 ms |

Fusion recovered both BM25 misses from BGE. It placed the correct passage below BGE on two telecommuting paraphrases and the training budget paraphrase. Unrelated equipment, training, and contract passages ranked high in BM25 or in both lists, so their reciprocal ranks moved them ahead. The frozen configuration was kept. For the unsupported question, annual leave was a search candidate with no direct relevance label or support classification.

The warmed synthetic corpus indexed in 5.51 seconds. After evaluation the API used 331.1 MiB, the worker 349.6 MiB, and Qdrant 57.88 MiB. These are container snapshots. They do not measure peak utilization or establish performance on larger corpora.

The audit passed 15 Pytest checks and two Playwright workflows. Pytest covered Phase 1 authentication and protected endpoints, live retrieval with real Qdrant, same-workspace cross-owner rejection, duplicate uploads, deletion, and recovery of a committed upload after a deliberately interrupted queue delivery. Playwright covered registration, login, logout, session persistence, navigation, all four new-phase fixture formats, indexing, selection changes, preview metadata, reload, deletion and rejection of a malformed upload. TypeScript, ESLint, Ruff, production builds, and both backend runtime dependency checks passed. The browser check observed no unexpected console errors or server failures in the exercised workflow.

Backfill verified 179 existing completed documents and 229 stable chunk IDs across 58 new collections. The legacy collection retained 222 points. PostgreSQL row counts remained 59 users, 179 documents and versions, 229 chunks, 176 conversations and 840 messages. No database migration was needed. The build used the existing FastEmbed, HTTPX and parser pins, and no external model provider SDKs or calls.

Limitations include OCR for scanned PDFs, UTF-8 input for TXT and CSV, and the small synthetic evaluation set. The existing development JWT key length and Starlette TestClient deprecation generated warnings. The audit established local retrieval behavior. Agent reasoning and conversational memory are outside Phase 2.

## Local rollback

The original application images are retained under documind-rollback:phase1-api and documind-rollback:phase1-frontend. Retag those images as documind-api:local and documind-frontend:local, then recreate only api, worker, and frontend with Docker Compose. Existing data volumes and the legacy Qdrant collection remain available.

## File inventory

### Created

- app/api/routes/retrieval.py
- app/indexing/backfill.py
- app/indexing/hybrid.py
- compose.phase2-test.yaml
- docs/phase-2-evaluation.json
- docs/phase-2.md
- frontend/e2e/fixtures/sample.csv
- frontend/e2e/fixtures/sample.docx
- frontend/e2e/fixtures/sample.pdf
- frontend/e2e/fixtures/sample.txt
- frontend/e2e/phase-two.spec.ts
- frontend/src/app/app/local-search.tsx
- tests/retrieval/evaluate.py
- tests/retrieval/make_files.py
- tests/retrieval/retrieval-fixtures.json
- tests/test_phase_two.py

### Modified

- AGENTS.md
- app/api/routes/documents.py
- app/core/config.py
- app/embeddings/providers.py
- app/embeddings/service.py
- app/ingestion/parsers.py
- app/ingestion/service.py
- app/ingestion/validation.py
- app/ingestion/worker.py
- app/main.py
- docs/API.md
- frontend/src/app/app/page.tsx

### Removed

No files were removed.
