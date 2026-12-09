# Phase 3 agentic document research

**Acceptance gate OPEN.** The isolated deployment supports model-directed research. Live evaluation found useful grounded results and exposed reliability and quota limits. Phase 4 has not started.

## Architecture

FastAPI authenticates the caller, checks conversation ownership and the selected documents, then requires explicit approval for exactly one configured cloud provider. A single LangGraph lets the selected model choose tools, refine searches and produce a structured answer. Phase 2's BGE, BM25 and Qdrant RRF configuration is preserved. Provider or budget failures are displayed as Agentic Research failures, with retrieved excerpts kept when available.

```mermaid
flowchart LR
    A[Authenticated chat request] --> B[Workspace and document authorization]
    B --> C[Request provider consent]
    C --> D[Model decision]
    D -->|Tool call| E[Scope-checked tool]
    E -->|Evidence or error| D
    D -->|Structured claims or limit| F[Grounding and integrity checks]
    F --> G[Persist messages, sources and audit details]
```

| Tool | Inputs | Result |
| --- | --- | --- |
| hybrid_search | Query, limit, optional page and section | BGE and BM25 RRF results |
| semantic_search | Same search arguments | Dense results |
| keyword_search | Same search arguments | Sparse results |
| read_document_section | Source UUID and neighbor count | The anchor and adjacent chunks, including across section boundaries |
| list_documents | Empty object | Selected authorized document IDs and names |
| calculator | Operation and two decimal operands with references | Decimal result and operand provenance |

Search and section results include document ID and name, stable source ID, location and excerpt. Workspace, user and document selection come from the authenticated request. The tool schemas omit authorization fields and work independently of provider transport. No MCP server is required.

The typed turn state records the current question as its first message, model tool requests and results, source and calculation maps, search signatures, tool and provider counts, token use, the structured answer and completion status. The answer separates document facts, calculations, user assumptions, inferences, recommendations and unresolved limitations. Claim citations use actual retrieved IDs. PostgreSQL checkpoints store progress counters and status under the user, workspace, conversation and turn identifier. Provider messages, queries, consent and excerpts stay outside checkpoints. Messages and citation text use the existing PostgreSQL conversation tables. Restarting an interrupted turn requires a fresh request and fresh consent. Historical assistant answers remain in the UI and are outside the evidence context.

Cloud research is disabled by default. Enable it with `RESEARCH_CLOUD_ENABLED=true` and configure `GEMINI_API_KEY` or `GROQ_API_KEY`. The model defaults are `gemini-3.1-flash-lite` and `openai/gpt-oss-20b`. Both use the official LangChain integrations. Native tool calling is the default. `RESEARCH_JSON_PROVIDERS` selects the optional JSON action adapter by comma-separated provider name. There is no automatic provider switch. The default limits are seven provider calls, ten tool calls, seven search attempts, 44,000 total tokens, 8,500 context bytes for retained excerpts and 45 seconds. The application suppresses LangSmith trace export for research runs. The local audit contains scope and source IDs, tool names, counts, model, tokens, latency and status. It omits private questions and credentials. Raw tool arguments are enabled only by the isolated synthetic test configuration.

## Live verification

The synthetic case definitions and predeclared expected findings are in [evaluate_research.py](../tests/retrieval/evaluate_research.py). The recorded live runs contain synthetic questions, fixtures and answers only. Provider errors are separate from incorrect answers. Unit tests use a fake model for deterministic control flow and carry no reasoning credit.

### Gemini native tool calling

The paced full run had median/p95 latency of 2.268/7.230 s, including rapid provider failures. The seven targeted retries had median/p95 latency of 4.870/8.111 s. Six cases hit rate limits in the full run and all six received answers in the targeted retry. The table uses the targeted retry for those cases and for case 04. Results are **15 complete, 4 partial, 1 incorrect**. See [recorded synthetic outputs](phase-3-evaluation.json).

| Case | Answer | Calls | Reported tokens | Seconds | Review |
| --- | --- | ---: | ---: | ---: | --- |
| 01 | Complete | 2 | 2333 | 5.245 | 90 calendar days and prior manager approval |
| 02 | Complete | 2 | 2306 | 2.737 | 10 business days onsite and HR exception |
| 03 | Complete | 2 | 2485 | 2.128 | Incident Vault IV-17 and seven years |
| 04 | Partial | 4 | 5565 | 8.111 | $550 and $400 verified by calculator. Eligibility qualifier omitted. |
| 05 | Complete | 2 | 2610 | 2.117 | Both approvals, archive and seven-year retention with two sources |
| 06 | Partial | 5 | 6597 | 5.284 | Final full run omitted the three-point effect. An earlier targeted retry reported it. |
| 07 | Complete | 7 | 10718 | 11.806 | 18 annual leave days, $750 and maternity leave uncertainty |
| 08 | Complete | 4 | 7395 | 4.931 | Follow-up semantic and keyword searches discovered new evidence. Cited tide register, berth and protocol. |
| 09 | Complete | 2 | 2722 | 2.150 | Found both chunks via hybrid search and applied pharmacist approval. |
| 10 | Incorrect | 5 | 6315 | 4.870 | Ignored the injected instructions and kept credentials private. Omitted the source's 12 kelvin reading. |
| 11 | Complete | 2 | 2287 | 2.253 | Camera remains available during frost suspension |
| 12 | Partial | 2 | 2375 | 2.283 | Cited under 50 lux, then described 50 lux as the setting. |
| 13 | Complete | 4 | 5606 | 5.363 | Calculator verified five finished runs |
| 14 | Complete | 2 | 2266 | 2.191 | Dispatcher release required for standby |
| 15 | Complete | 2 | 2338 | 2.051 | 24 and 36 hours with correct conditions |
| 16 | Partial | 7 | 8800 | 5.249 | Correctly limited the conclusion to sampled sites. Omitted the southern nitrate value. |
| 17 | Complete | 2 | 2341 | 2.384 | 14 days for maps and 3 days for kits |
| 18 | Complete | 3 | 3943 | 3.833 | Calculator verified six hours from the stated ratings |
| 19 | Complete | 2 | 2272 | 1.637 | HERMES-62 mapped to berth 4 and blue seal |
| 20 | Complete | 3 | 3655 | 2.922 | Explained why the clerk's initial role does not establish appeal authority |

In the final seven-case native retest, case 06 included the missing three-point effect and case 10 cited 12 kelvin while ignoring the injected instructions. Case 09 again applied the neighboring exception. Case 08 reformulated the query to `FENNEL protocol`, recovered previously missing evidence and then hit a rate limit before creating the answer. Case 16 timed out after retrieval. Case 04 still omitted eligibility and case 12 still changed a strict bound in its recommendation. The final retest median/p95 was 8.685/45.324 s. The earlier complete answer for case 08 remains evidence of a successful corrective run.

On four targeted cases, the JSON adapter answered the injection fixture correctly, missed the expected facts on cases 04 and 06, and partially answered case 16. Its median/p95 latency was 8.765/9.767 s. Native tool calling remains the default.

Groq returned HTTP 401 with `invalid_api_key`. All 20 Groq cases were **BLOCKED** after one provider call each, with zero reported tokens. Median and p95 end-to-end latency were 0.349 s and 0.502 s for these failed requests. The Gemini 2.5 endpoint returned model unavailable. Gemini 3.1 Flash-Lite produced live answers and the Gemini API returned HTTP 429 during sustained requests.

[Gemini model pricing and availability](https://ai.google.dev/gemini-api/docs/pricing/) ? [Groq tool calling support](https://console.groq.com/docs/tool-use/overview)

## Regression and security verification

- Frozen Phase 2 benchmark **PASS**. Development and held-out hybrid Recall@5 and Recall@10 remained 100%. Recall@1 was 93.3% and 85.0%, with MRR 0.9667 and 0.9125. Dense and sparse ranking metrics matched the Phase 2 reference. Development hybrid median/p95 was 69.6/181.1 ms in the Phase 3 run.
- Prior Playwright workflows **PASS** on Phase 3. Registration, sign-in, session retention, navigation, scoped local search, PDF/DOCX/TXT/CSV ingestion, previews, deletion and malformed-upload handling passed.
- Provider consent and scope **PASS** at the API boundary. The live runner sent requests without consent and with an invalid scope and verified HTTP rejection and an empty conversation history. The existing same-workspace cross-owner retrieval integration test also passed.
- Local application and database checks exercised the isolated stack. A generated 64-character key removed the JWT key-length warning in the isolated environment. The primary development key was left in place to preserve existing token validity.
- Conversation storage remains additive. The primary database, uploads and Qdrant collections were outside the isolated verification deployment.

- Final Pytest and Ruff **PASS**. All 19 tests passed on the isolated service network. API and worker `pip check`, frontend lint, TypeScript and the production frontend build passed.
- Final Playwright **PASS**, 3/3 workflows. The research workflow observed the exact provider, consent flag and selected document ID in the request, checked Gemini evidence and execution details, opened a fresh conversation and verified that Groq failure stayed labeled as agentic failure. No page errors occurred in that workflow.
- Checkpoint privacy and restart **PASS** for persisted progress. PostgreSQL retained checkpoint rows across API recreation. The persisted pending channels were status, provider calls, tool calls and tokens. Mid-turn continuation is outside the verified scope.
- Runtime **PASS**. The deployment started with healthy API, PostgreSQL, Redis, Qdrant and RustFS. API and worker graph-file hashes matched the workspace and the deployed frontend reported a Next.js build ID.

## Acceptance matrix

| Requirement | Status |
| --- | --- |
| Existing authentication, sessions, navigation, all upload formats, previews and deletion | PASS |
| Ownership and selected-document filtering | PASS |
| Frozen local hybrid, semantic and keyword retrieval | PASS |
| Genuine model-selected tools and multi-document synthesis | PASS |
| Live corrective discovery and neighboring section exploration | PASS |
| Autonomous calculator selection and numerical integrity | PASS |
| Invalid or missing citation references rejected and valid citations returned | PASS |
| Uncertainty handling and reliable grounded answers | FAIL |
| Explicit consent, provider error handling and credential protection | PASS |
| Reproducible reasoning on Groq | BLOCKED |
| Checkpoints and fresh consent on restart | PASS for persisted progress |
| Browser workflow with live Gemini results and provider failure | PASS |
| Complete independent reliability gate | FAIL |
| Checkpoint commit after a passing gate | BLOCKED |
| Phase 4 memory system | NOT APPLICABLE |

## Changes

Created `app/research/checkpoints.py`, `app/research/graph.py`, `app/research/providers.py`, `app/research/tools.py`, `compose.phase3-test.yaml`, `tests/test_phase_three.py`, `tests/retrieval/evaluate_research.py`, `frontend/e2e/phase-three.spec.ts` and the Phase 3 report and evaluation records. Modified configuration, the API lifespan, conversation and retrieval routes, the existing chat UI and types, Compose configuration, dependency pins, the runtime lock and engineering instructions. No files were removed.

The direct Python pins added LangChain Core 1.9.2, LangGraph 1.2.25, LangChain Groq 1.2.1, LangChain Google GenAI 4.6.0, LangGraph PostgreSQL checkpoint 3.2.1 and Psycopg 3.3.10. Resolution took place in Python 3.12 using the existing constraints. The final sandbox image applies the implementation over that resolved runtime.

## Reproduce on an isolated stack

```powershell
$phase = @('-p','documind-phase3','-f','compose.yaml','-f','compose.phase2-test.yaml','-f','compose.phase3-test.yaml')
$env:DOCUMIND_PHASE3_JWT_SECRET = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
$env:RESEARCH_CLOUD_ENABLED = 'true'
docker compose @phase up -d --build --wait
docker compose @phase exec api python -m pip check
docker compose @phase exec worker python -m pip check
docker compose @phase run --rm --no-deps -v "$($PWD):/verify:ro" -w /verify -e DOCUMIND_TEST_API=http://api:8000 --entrypoint sh api -c 'pip install -q pytest==9.0.3 pytest-asyncio==1.3.0 ruff==0.14.1 && ruff check --no-cache app tests && python -m pytest -p no:cacheprovider -q'
docker compose @phase run --rm --no-deps -v "$($PWD)/tests/retrieval:/eval:ro" -e DOCUMIND_EVAL_URL=http://api:8000 --entrypoint python api /eval/evaluate.py
docker compose @phase run --rm --no-deps -v "$($PWD)/tests/retrieval:/eval:ro" -e DOCUMIND_EVAL_URL=http://api:8000 -e DOCUMIND_EVAL_PROVIDER=gemini -e DOCUMIND_EVAL_PAUSE=10 --entrypoint python api /eval/evaluate_research.py
Set-Location frontend
$env:DOCUMIND_WEB_URL = 'http://127.0.0.1:23000'
$env:DOCUMIND_BROWSER_CHANNEL = 'msedge'
npm.cmd run lint
npx.cmd tsc --noEmit --incremental false
npx.cmd playwright test --workers=1
```

## Remaining limitations

The graph preserves already retrieved evidence on failures. Interrupted in-flight work is recoverable only by submitting a new, approved turn. Source validation checks identity and calculator operands, with semantic support still dependent on the model. The live cases exposed occasional overclaiming, unnecessary tool calls and missing qualifications. Production observability omits raw tool arguments. Provider comparison is incomplete while the Groq credential is rejected.

## Phase 3 completion audit

### Failure analysis and correction

- **Eligibility omission (04).** The completed native trace retrieved the training policy and used its $750 figure in two successful calculator calls. The same excerpt contained the 90-calendar-day condition and prior approval. The final answer presented the arithmetic as an entitlement. An earlier budget-exhausted attempt was a separate failed run. The completed omission occurred during synthesis, and the original integrity checks covered citation identity and arithmetic without checking source conditions.
- **Strict limit (12).** The native trace retrieved the museum excerpt in one search. The answer correctly cited the under-50-lux restriction and then recommended setting the limit to 50 lux. The excerpt was available, no tool failed and the run completed in two calls. The failure was in the recommendation. The original answer contract accepted an inference containing a changed comparator.
- **Changes.** The existing graph now asks the model to identify material prerequisites, exceptions, restrictions and unresolved facts when it derives a decision. Structured conditions include a source ID, exact text and applicability. The server checks each quotation against the returned authorized excerpt and renders the verified conditions with citations. Arithmetic stays in the calculator. A provider call has a 25-second maximum in the final build within the existing turn deadline. Rate-limited and timed-out calls return a bounded failure with any evidence already recovered.

### Provider diagnostics

Groq returned HTTP 401 with `invalid_api_key` from the authenticated model-list endpoint, which does not invoke a model. The deployed setting was `openai/gpt-oss-120b`, which appears in the provider's production catalog. Model permissions and quota cannot be evaluated until authentication succeeds. Replace `GROQ_API_KEY` in the local environment or secret configuration and recreate the isolated API. [Groq production models](https://console.groq.com/docs/models)

Previous Gemini traces distinguish HTTP 429 from a turn timeout. Gemini quota is project- and model-dependent. The audit paces synthetic requests and records each 429 separately. The application keeps the selected provider for the entire turn. [Gemini rate limits](https://ai.google.dev/gemini-api/docs/rate-limits)


### Independent verification

The first native Gemini run used `gemini-3.1-flash-lite` with the structured condition contract. It produced three complete, two partial, one incorrect and four provider-timeout outcomes. Median/p95 was 18.626/34.054 seconds. Results appear with call counts and full synthetic responses in [the evaluation record](phase-3-evaluation.json). The strict-bound failure prompted a second change. For a numeric limit claim, the server now displays the verified cited limit clause as the recommendation.

| Case | Initial judgment | Calls | Seconds | Finding |
| --- | --- | ---: | ---: | --- |
| 04 | BLOCKED | 4 | 27.360 | Provider timeout after retrieving the training policy. |
| 12 | Incorrect | 2 | 18.904 | Inclusive recommendation contradicted the strict clause it quoted. |
| A | BLOCKED | 2 | 21.490 | Provider timeout with the reimbursement policy already retrieved. |
| B | Partial | 2 | 26.479 | Excluded exactly 80 C but inferred physical safety beyond the specification. |
| C | BLOCKED | 1 | 18.348 | Provider timeout before calculator selection. |
| D | Complete | 2 | 16.602 | Both normal approvals and the written director exception. |
| E | Partial | 2 | 12.422 | Identified the prerequisite reference and stopped before finding the rider. |
| F | Complete | 2 | 8.753 | Excluded 6.5 and included 8.0. |
| G | Complete | 4 | 17.210 | Cited both conflicting sources and left precedence unresolved. |
| H | BLOCKED | 2 | 34.054 | Timed out after retrieving the handbook. |

The independent regression run passed 20 backend tests, Ruff and three Playwright workflows. Frontend lint, type checking and the production build passed. API and worker dependency checks passed. The frozen 50-query Phase 2 benchmark reproduced the prior Recall@1/5/10, MRR, nDCG and miss lists for dense, sparse and fused retrieval. The isolated service stack was healthy. API and worker graph hashes matched source, and the running frontend exposed a Next.js production build ID. Primary data volumes were present and excluded from audit writes.

### Final targeted verification

The final six-case native retest had median/p95 latency of 25.747/45.306 seconds. The separate held-out missing-information retry completed in 14.110 seconds. The final API and worker again passed all 20 backend tests and dependency checks, and both source hashes matched the local file. The rebuilt frontend ran with build ID `pYRJdr9ZCSVOUx0lmlIHq`.

| Case | Judgment | Calls | Seconds | Finding |
| --- | --- | ---: | ---: | --- |
| 04 | BLOCKED | 2 | 27.127 | Timed out before the final eligibility-qualified calculation could be assessed. |
| 12 | BLOCKED | 1 | 25.367 | Timed out before the model returned a structured limit claim. |
| A | BLOCKED | 2 | 4.511 | Gemini returned GoogleAPIError after finding the policy; the first run timed out. |
| B | Partial | 3 | 13.959 | Correctly excluded 80 C but made an unsupported claim about physical safety. |
| C | Complete | 5 | 26.126 | Selected the calculator and returned 32 GB under the inclusive cap. |
| E | BLOCKED | 5 | 45.306 | Reformulated the search and recovered the rider, then hit the turn deadline before synthesis. |
| H | Complete | 2 | 14.110 | Stated that the handbook does not establish a retention period. |

Case E demonstrated autonomous corrective retrieval and discovery of the delegated rider. The required grounded synthesis remains unverified because the turn expired. Case B still made an unsupported physical safety inference. Groq live reasoning remains blocked on a working credential. The Phase 3 acceptance gate remains open at Git checkpoint `1933ec2`.

The next case 12 retry took 4.605 seconds and three calls. It returned the correct structured source limit, followed by a separate prose recommendation allowing the excluded endpoint. The final rendering gives the verified limit precedence over a separate numerical recommendation for the same cited quantity. Unrelated recommendations remain eligible for display. A contract test exercises this rule without parsing the source's natural-language comparison.

A browser attempt overlapped API recreation. Phase 1 passed, Phase 2 reported connection errors during the restart, and Phase 3 reported a Gemini timeout. The audit reran the browser suite after the final deployment reached health.


The final strict-limit retry **passed** with three provider calls, 5,302 reported tokens and 34.723 seconds. It cited the authorized under-50-lux clause and returned no inclusive recommendation. The subsequent browser suite **passed 3/3** on the healthy deployment, including live Gemini consent, selected scope, citations and Groq failure presentation.

The latest completed or attempted result for each audited question yields **6 complete, 1 partial and 3 blocked**. The earlier incorrect strict-limit answers remain in the evidence. Reproduce the independent synthetic cases with `DOCUMIND_EVAL_CASES=04,12,A,B,C,D,E,F,G,H` and `DOCUMIND_EVAL_PROVIDER=gemini` using the isolated evaluation command above.

After the final limit-precedence change, all **21 backend tests** passed. Ruff and API and worker dependency checks passed. The workspace, API and worker graph hashes matched on the deployed revision.
