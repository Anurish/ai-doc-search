# Phase 8 independent evaluation and release acceptance

Phase 8 starts from `1dfe3f0` on `documind-agentic-v3`. The release gate remains open under the existing controlled provider exception. The prior reports retain live failures and unresolved acceptance requirements. [Phase 2](phase-2.md) · [Phase 3](phase-3.md) · [Phase 4](phase-4.md) · [Phase 5](phase-5.md) · [Phase 6](phase-6.md) · [Phase 7](phase-7.md)

## Evaluation design

The development set has 50 queries across 15 synthetic documents. The held-out set has 30 queries across 10 independently authored documents, including eight follow-up turns. Policies, agreements, technical documentation, financial reports and scientific records appear in both splits. Source text and identifiers are disjoint. A separate 10-document historical corpus contains 13 turns, with exact question text, expected findings, document scope and conversation grouping. The application receives the question and selected documents through the normal request contract. The expected findings stay in the evaluator.

Local retrieval measures the first relevant document and whether the top five include every labeled document. The development and held-out retrieval runs search the whole split. Historical requests use the selected document set for each turn. Raw search receives one query at a time, so its scores for follow-ups measure retrieval without conversational context.

The live runner uses the durable consent API, preserves conversation groups, records actual provider outcomes and validates citation scope and excerpt identity. The browser tests enter the historical turns through the visible composer and use the selection and approval controls. A semantic review evaluates the findings, qualifications and citation support separately from deterministic identity. For release coverage, blocked and unattempted cases remain in the original denominator. An observed complete graph result still requires review against the expected findings.

## Source correction and freeze

The configured object-store access ID was accepted by the cloud payload filter because its credential list included the paired secret but omitted the access ID. A new test reproduced the omission. The correction adds the access ID to the existing filter, which runs before challenge preparation and at the provider boundary. The browser and the LangGraph retain their existing implementation.

The final application and held-out rubric were frozen at the digests in [the machine-readable record](phase-8-evaluation.json). The development corpus and historical questions informed the pre-freeze checks. Held-out judgments were fixed before the final run.

## Retrieval and ranking investigation

| Corpus | Cases | All labeled documents in top five | MRR | Median / p95 |
| --- | ---: | ---: | ---: | ---: |
| Phase 8 development | 50 | 50 / 50 | 0.9307 | 560.30 / 1,131.70 ms |
| Phase 8 held-out | 30 | 30 / 30 | 0.9667 | 190.18 / 405.62 ms |
| Phase 8 historical | 13 | 13 / 13 | 1.0000 | 140.62 / 257.92 ms |
| Frozen Phase 2 development | 30 | Recall@5 1.0 | 0.9611 | 250.50 / 350.70 ms |
| Frozen Phase 2 held-out | 20 | Recall@5 1.0 | 0.9125 | 187.80 / 241.40 ms |

The frozen recruiting question placed `policy-hybrid` third in the scored run. In nine observations of the same query against the same indexed corpus, that document placed second three times and third six times. It tied `policy-equipment` at 0.6666667 each time, while `policy-abroad` stayed first at 0.7. The Qdrant 1.15.4 scorer orders results by descending fused score and leaves equal scores without a secondary ordering rule. Moving one of 30 development answers from rank three to rank two adds `(1/2 − 1/3) / 30` to MRR, which explains the published 0.9611 and 0.9667 results. The extra observations were collected outside the measured queries. The application continued using the frozen Qdrant fusion configuration. [Qdrant 1.15.4 RRF scorer](https://raw.githubusercontent.com/qdrant/qdrant/v1.15.4/lib/segment/src/common/reciprocal_rank_fusion.rs) · [Upstream equal-score ordering report](https://github.com/qdrant/qdrant/issues/6814)

## Live research results

The historical Gemini batch submitted the exact mixed-benefits question. The provider was unavailable after two calls, and the batch stopped before dispatching the remaining 12 turns. The frozen held-out batch separately submitted its first case, then stopped after two calls returned the same unavailable outcome. The two attempt latencies were 9,611.02 ms and 3,579.55 ms respectively. Token usage was unavailable and neither turn returned a research answer or discovered passages. Those latencies describe provider failure paths.

The development results cover retrieval. Live development calls were deferred after the provider availability checks. The browser sent all 13 historical questions in Local Search as a separate application check. That run verified the exact questions, conversation continuity, fresh selections, local citation scope and the benefits-to-contract switch. Calculator choice, planning, corrective discovery, scientific synthesis and follow-up answer correctness still require live evidence.

The final Gemini browser probe displayed the unavailable-provider outcome after two calls and recorded 5,230 ms of server execution time. The restart workflow preserved the pending approval, submitted it after the isolated API recovered and restored the result from history. Groq rejected the configured credential in one call with 1,851 ms of server execution time. Both providers therefore remain **BLOCKED** for live answer evaluation. Provider failure handling is verified separately.

## Regression, security and performance evidence

- The current isolated backend suite passed 74 tests in 226.65 seconds, including 25 of 25 deterministic arithmetic cases. Backend and frontend lint, TypeScript, the Next.js production build, installed frontend dependencies and API and worker `pip check` passed. The running API and worker matched the frozen application source, and the final API, PostgreSQL and Redis health checks passed. Uploads and the benchmark exercised RustFS, the worker and Qdrant.
- Twelve distinct Playwright workflows passed across the serial cumulative, historical, final production, restart and auxiliary runs. The optional pgvector workflow exercised opt-in recall and clearing. The offline provider fixture exercised partial rendering, suppression of an unsupported claim and clicking a verified inline citation. The initial cumulative run timed out on the document deletion assertion while other work was active. The same Phase 2 workflow passed on rerun with its original assertions.
- The real API denied five cross-user or foreign-scope attempts covering retrieval, history, memory clearing and approval. Both credential-bearing requests received HTTP 422, with zero echoes and zero committed messages. The authorized calibration excerpt retained the untrusted instruction as source text. The separate graph contract verifies that instructions in evidence cannot expand tool authority. Live injection resistance remains open.
- The audits matched 35 persisted execution summaries to local events and HTTP completions across the primary, pgvector and fixture APIs. All 25 retained citations in the shared primary test database passed identity, excerpt, location and owner checks. The audited logs contained zero configured credential matches, protected payload fields or HTTP 5xx completions.
- Five warmed samples reached 415 MiB and 39.42% CPU for the API, 330.6 MiB and 73.00% for the worker, and 72.56 MiB and 3.00% for Qdrant. Earlier startup samples reached 264.61% API CPU. These are sampled maxima on the isolated host. The cold API initially exceeded the Compose health grace period and later became healthy. The local HMAC key-length and Next.js lockfile-root warnings remained visible.

## Release acceptance

| Target | Phase 8 observation | Status |
| --- | --- | --- |
| At least 95% held-out factual accuracy | 0 reviewed of 30 planned. Accuracy undefined. | BLOCKED |
| At least 90% complete live answers | 0 complete of 30 planned. One provider-blocked attempt and 29 turns undispatched after the availability check. | BLOCKED |
| At least 90% correct conversational follow-ups | 0 reviewed of 8 held-out follow-ups and 0 of 4 historical follow-ups. | BLOCKED |
| 100% deterministic calculator accuracy | 25 correct of 25 individually labeled exact arithmetic cases. | PASS |
| Zero unsupported citations | Citation identities checked independently. Zero live citations available for semantic review. | BLOCKED for release |
| Zero stale unrelated answers after topic switching | Local browser scope and excerpt checks passed. Live synthesis after scope switching needs a provider. | BLOCKED for live release |
| Critical authorization and privacy | Cross-tenant API checks, approval and credential redaction are covered by the software regression gate. | PASS |
| Critical browser workflows | Provider-independent workflow evidence is separate from live answer acceptance. | PASS for software |

The course-cost follow-up leaves the previous spending amount implicit. The calculator contract requires exact current-turn user excerpts for operands, while historical questions provide reference-resolution context. The expected $650 follow-up therefore remains a specific live acceptance concern alongside the changed-objective, multi-document, contract, eligibility, strict-boundary and scientific cases.

## Cumulative acceptance matrix

| Phase | Verified software scope | Open acceptance |
| --- | --- | --- |
| 1 | Registration, sign-in, sign-out, persistent sessions and workspace navigation | Local JWT length warning remains visible in verification. |
| 2 | Worker ingestion, file-format parsing, scoped search, preview, deletion and frozen benchmark | Equal-score ordering can still vary under the existing Qdrant scorer. |
| 3 | LangGraph tool contracts, calculator provenance, consent, authorization and checkpoint privacy | Gemini and Groq live reliability and earlier grounded-answer findings remain open. |
| 4 | Scoped conversational and episodic memory, restart and replay, and the optional pgvector browser workflow | Live follow-up resolution and changed-assumption reliability remain open. |
| 5 | Corrective tool, grounding and citation contracts, and partial-answer rendering with a provider fixture | Live corrective discovery, completeness and citation support remain open. |
| 6 | Durable approval, decline and expiry, cross-user isolation, provider failure handling and scoped retries | Live security and grounded-answer behavior remain subject to provider availability. |
| 7 | Correlated browser execution details, document switching, replay, memory controls and provider error rendering | Live end-to-end synthesis and the earlier browser grounding cases remain open. |
| 8 | Separate development and held-out sets, historical questions, frozen benchmark diagnosis and credential boundary correction | **Release gate BLOCKED.** |

## Reproduction

Start a disposable stack with the current revision and the existing test overlays. Use ports free on the host and a distinct Compose project for the database, queue, object store and vector index.

```powershell
$phase = @('-p','documind-phase8','-f','compose.yaml','-f','compose.phase2-test.yaml','-f','compose.phase4-test.yaml')
$env:EMBEDDING_MODEL = 'BAAI/bge-small-en-v1.5'
$env:RESEARCH_CLOUD_ENABLED = 'true'
docker compose @phase up -d --build api worker
$repo = (Get-Location).Path
docker compose @phase run --rm --no-deps -v "${repo}/tests:/verify:ro" -e DOCUMIND_EVAL_URL=http://api:8000 --entrypoint python api /verify/phase8/run_frozen.py
docker compose @phase run --rm --no-deps -v "${repo}/tests:/verify:ro" -e DOCUMIND_EVAL_URL=http://api:8000 --entrypoint python api /verify/phase8/run_evaluation.py retrieval held-out
docker compose @phase run --rm --no-deps -v "${repo}/tests:/verify:ro" -e DOCUMIND_EVAL_URL=http://api:8000 --entrypoint python api /verify/phase8/run_evaluation.py live held-out --provider gemini --blocked-limit 1
docker compose @phase run --rm --no-deps -v "${repo}/tests:/verify:ro" -e DOCUMIND_EVAL_URL=http://api:8000 --entrypoint python api /verify/phase8/verify_boundaries.py
```

Use `retrieval development`, `retrieval historical` and `live historical` for the other recorded splits. Record human judgments as a JSON object keyed by case ID. Each reviewed answer has boolean `factual_correct` and `findings_complete` fields, counts for `unsupported_claims` and `unsupported_citations`, and boolean `followup_correct` for a follow-up. Run `score_live.py LIVE_REPORT.json JUDGMENTS.json` in the backend Python environment. Use an empty object when provider failures leave zero answers to review.

Run the cumulative Pytest suite with the disposable service aliases and `DOCUMIND_TEST_API=http://api:8000`. The test process uses the same isolated credentials as the API. Use `DOCUMIND_WEB_URL=http://127.0.0.1:43000` for Playwright and `DOCUMIND_BROWSER_CHANNEL=msedge` on this host. Build the frontend with `NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:48000`. Use `DOCUMIND_PHASE8_LIVE_BROWSER=1` for the Gemini UI probe. Run restart verification separately from the benchmark, and use the pgvector and offline provider fixture flags documented in [Phase 7](phase-7.md).
