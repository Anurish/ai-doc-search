# Critical application repair

**Status: Local Search repaired and live browser verified. Agentic Research is enabled and its Groq path was exercised, but complete live research remains blocked by provider errors and rate limits.** Do not treat the synthetic-key provider probe or local-mode results as proof of a complete live agentic answer.

## Confirmed causes and repairs

- The running API had `RESEARCH_CLOUD_ENABLED=false` because the ignored `.env` did not set it and Compose defaults it to false. The frontend consequently disabled Agentic Research. Set the local flag to true and recreated only API and worker. Cloud research remains gated by the existing per-request provider choice and approval UI.
- Local chat stored the literal `Local search results` as its answer even though it had retrieved and cited evidence. It now presents the retrieved passages in the answer body with source name, page and numbered citations. The chat view links those citation markers to the corresponding source excerpts. This presents evidence, not generated reasoning.
- The Groq key in the API container was compared with the ignored local `.env` using SHA-256; they matched. No credential value or digest was emitted. The configured Groq model is `openai/gpt-oss-120b`.
- A minimal real Groq inference and native tool-call probe both passed. The configured Gemini model `gemini-3.1-flash-lite` returned HTTP 503 (`GoogleAPIError`); Gemini is provider-blocked.
- In the browser, Groq agent requests passed through the consent challenge and reached the LangGraph. The first request selected and ran hybrid search, then failed with provider outcome `provider_error`. Subsequent requests were classified `rate_limited`. There was no successful full live agentic synthesis in this run. The provider error trace intentionally omits raw upstream error content, so its detailed cause is unresolved.

## Browser evaluation

Playwright ran against the deployed main frontend and API. It registered a separate temporary account, created a dedicated workspace, uploaded and indexed `Cedarworks-Company-Policy.pdf`, and uploaded the synthetic Tamarisk contract through the document picker. Every chat request's browser payload used the expected mode, provider and selected document IDs. Approval and chat requests shared the browser request ID; the persisted response trace used the same correlation ID. No cross-user data was selected.

The PDF states: full-time employees receive an annual $750 training budget, eligibility follows 90 calendar days, and manager approval is required before enrollment (page 2); new hires must work onsite for their first 10 business days unless HR approves an exception (page 1); full-time employees receive 18 paid annual leave days and may carry over at most five days through March 31 (page 1). The PDF establishes no maternity leave entitlement. The contract fixture states 45-day renewal notice and prior written licensor consent to assignment.

| # | Mode | Actual displayed answer | Provider/model; executed tools; citations | Browser latency | Result |
|---|---|---|---|---:|---|
| 1 | Local Search | Retrieved Cedarworks page 2 and page 1 passages, including full-time employee context, $750 budget, 90 days and approval before enrollment. | Local; `hybrid_search`; Cedarworks pages 2, 1 | 774 ms | PASS for relevant evidence presentation |
| 1 | Agentic Research | `Agentic research could not be completed. Provider error.` | Groq / `openai/gpt-oss-120b`; `hybrid_search`; Cedarworks pages 2, 1 | 6,641 ms | BLOCKED by provider error after retrieval |
| 2 | Local Search | Retrieved Cedarworks passages including onsite for the first 10 business days unless HR approves an exception. | Local; `hybrid_search`; Cedarworks pages 2, 1 | 721 ms | PASS for relevant evidence presentation |
| 2 | Agentic Research | `Agentic research could not be completed. Rate limited.` | Groq / `openai/gpt-oss-120b`; `hybrid_search`; Cedarworks page 1 | 2,452 ms | BLOCKED by provider rate limit |
| 3 | Local Search | Retrieved annual leave and training passages: 18 paid leave days and $750 training budget; no maternity entitlement was asserted. | Local; `hybrid_search`; Cedarworks pages 1, 2 | 561 ms | PASS for relevant evidence presentation |
| 3 | Agentic Research | `Agentic research could not be completed. Rate limited.` | Groq / `openai/gpt-oss-120b`; `hybrid_search`; Cedarworks pages 2, 1 | 4,990 ms | BLOCKED by provider rate limit |
| 4 | Agentic follow-up | `Agentic research could not be completed. Rate limited.` | Groq / `openai/gpt-oss-120b`; no tool before provider block; no citations | 1,657 ms | BLOCKED |
| 5 | Fresh agentic conversation | `Agentic research could not be completed. Rate limited.` | Groq / `openai/gpt-oss-120b`; no tool before provider block; no citations | 1,845 ms | BLOCKED |
| 6 | Agentic changed assumption | `Agentic research could not be completed. Rate limited.` | Groq / `openai/gpt-oss-120b`; no tool before provider block; no citations | 2,600 ms | BLOCKED |
| 7 | Agentic changed approval fact | `Agentic research could not be completed. Rate limited.` | Groq / `openai/gpt-oss-120b`; `hybrid_search`; Cedarworks page 1 | 3,217 ms | BLOCKED |
| 8 | Agentic multi-topic question | `Agentic research could not be completed. Rate limited.` | Groq / `openai/gpt-oss-120b`; `hybrid_search`; Cedarworks pages 2, 1 | 4,335 ms | BLOCKED |
| 9 | Agentic qualitative evaluation | `Agentic research could not be completed. Rate limited.` | Groq / `openai/gpt-oss-120b`; no tool before provider block; no citations | 1,740 ms | BLOCKED |
| 10 | Agentic contract topic switch | `Agentic research could not be completed. Rate limited.` The payload selected only the synthetic contract document ID; no stale Cedarworks answer or citation appeared. | Groq / `openai/gpt-oss-120b`; hybrid retrieval attempted; no answer citations | 3,647 ms | BLOCKED by provider rate limit; scope isolation observed |

All 13 chat submissions returned HTTP 200 with structured complete/failed/blocked execution outcomes; the 10 agent submissions each first received the normal cloud approval challenge. Local traces showed retrieval and completion counts without question or excerpt text. Browser console and failed-request capture were empty after excluding the expected initial unauthenticated `/auth/me` 401 during registration.

## Verification and release state

- Playwright: the full browser flow executed the three Local Search questions, all ten Agentic Research questions, the contract upload and scope switch. A separate local-only browser rerun verified two inline citation links per answer and that clicking a marker navigates to its source fragment. Local Search assertions passed. Agentic answers are blocked as listed above; they are not counted as research passes.
- Focused backend regression: `tests/test_phase_three.py` and `tests/test_phase_five.py` — 17 passed in 15.53 seconds. Ruff passed. Frontend ESLint and TypeScript checks passed. The Docker production frontend build passed.
- Deployed API source SHA-256 matches the workspace file. The frontend was built in Docker from current frontend source and visibly returned the fixed evidence body. Main API is healthy, `/app` returned HTTP 200, and `/health/ready` returned database-connected HTTP 200.
- Only API, worker and frontend containers were replaced. PostgreSQL, Redis, Qdrant, RustFS, backups, volumes and rollback tags were left in place. Browser tests created dedicated test accounts/workspaces and synthetic uploads in the main data services; they are separate user scopes, but remain persisted. No pre-existing account or document record was modified or deleted.
- Agentic production acceptance remains open until Groq completes a real LangGraph run without provider error/rate limit and the ten substantive answers pass factual/citation review. Gemini remains blocked by HTTP 503. No application defect is inferred from rate-limited outcomes, and no release-readiness claim is made.

The exact request/response capture is in ignored local `frontend/test-results/critical-repair-results.json`. Reproduce the browser run with `cd frontend; $env:DOCUMIND_BROWSER_CHANNEL='msedge'; npx playwright test e2e/critical-repair.spec.ts --reporter=line`. Re-run focused regression with `.venv-phase9\\Scripts\\python.exe -m pytest -p no:cacheprovider -q tests/test_phase_three.py tests/test_phase_five.py`.
