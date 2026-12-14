# Automatic research optimization

## Phase 2

Edge measured Send through parsed chat JSON in a fresh isolated API process for each build. The worker and downloaded model files were available. The first question was cold for API inference and process-local vectors. Three identical follow-ups measured warm behavior in the same conversation. The browser test uploads Asterfen version 1, sets its validity dates, asks about March 31, 2025 and checks the 14-day answer, document identity and zero external calls.

| API | First (ms) | Warm samples (ms) | Warm median (ms) |
| --- | ---: | --- | ---: |
| 84be893 | 4622 | 1448, 1531, 1486 | 1486 |
| Phase 2 | 2374 | 400, 401, 344 | 400 |

First response fell 49% and median repeat latency fell 73% in this small sample. Chat passage embedding after planning took 1.13, 0.64, 0.69 and 0.75 ms. This measures a single synthetic PDF and does not establish a general percentile or reproduce the earlier 7–10 second workload.

The API caches up to 2,048 vectors for 15 minutes per process. A key covers workspace, user, model/runtime, cache directory, query versus passage and a hash of the exact input. Unscoped ingestion bypasses it. PostgreSQL checks selected documents again, reads current chunks in plan order and verifies citation identities before committing. No permissions, text or answers enter the vector cache. Server-Timing and stage_ms include nested durations that should not be summed.
 The isolated Linux API suite passed 110 tests in 42.32 s with 11 warnings including JWT key length. The Windows run lacked FastEmbed. The isolated Edge benchmark passed on both builds.

## Phase 3

Automatic keeps the existing local evidence decision. For a direct synthesis request the browser asks the authenticated routing endpoint for one recommendation using only the preference and task flags. A local plan with insufficient evidence can make the same choice on the server. Explicit selection pins the provider. Agentic Research keeps its manual selection and opt-in checkbox.

Automatic excludes disabled, unconfigured and cooling models. The operator can set RESEARCH_ROUTING_PROFILES to a JSON object keyed by the exact configured model name. For example, {"custom-model":{"capability":2,"cost":1,"latency_ms":1500}}. Capability 0 disables automatic selection, 1 permits simple research, and 2 or 3 permits synthesis and graph work. Cost is a relative preference from 1 to 3. Unknown models start at capability 2, cost 2 and 2000 ms. All initial weights are deployment assumptions. Check them against your contracts and workloads. Balanced minimizes cost tier plus estimated seconds minus capability, weighting capability three times for synthesis and graph work. Lower cost and Faster response prioritize their respective measures, using balance to break ties.

The API records successful call latency using a rolling average with 30% weight on the newest sample. Observations expire after 15 minutes. Automatic skips rate-limited models for Retry-After or 60 seconds by default. Availability failures and timeouts default to 30 seconds, missing models to 10 minutes and authentication, access or billing failures to 15 minutes. State is per API process and resets on restart. Configuration alone cannot establish working credentials. No probes run.

A provider failure leaves local fallback available. Sending again after a blocked response creates a new submission and asks for new named approval before any cloud call. Network retries retain the logical request ID and provider. The existing bounded retry inside an approved graph stays with that provider. A manual selection can retry a cooling provider. Declining never authorizes another provider.

### Verification and local rollout

The isolated Linux suite passed 112 tests in 50.55 s with 11 warnings about the existing JWT key length. Edge passed dated Automatic, provider routing and the ten-document Asterfen studio workflow in 55.6 s. The routing test used a disposable synthetic 429 fixture and a fresh API process. The initial approved OpenAI request made one simulated call. The next submission offered Groq with a different request ID. Decline and explicit OpenAI override produced no additional cloud calls. This covers consent and routing behavior only. Live credential validity, semantic reasoning and provider performance remain open.

Both production frontend builds completed with TypeScript checks. The local deployment used the existing API dependency image with the updated application source. Pip check passed. The API and worker matched the source digest for all 60 Python files, and the frontend matched build ID uOUOg_87HhRI91ScSw_j_. Database readiness succeeded, unauthenticated routing returned 401 and Edge loaded the registration page without page errors. Mutating browser tests ran only in isolation.

The pre-rollout image tags are documind-api:pre-opt-84be893 and documind-frontend:pre-opt-84be893. The ignored backups/opt84 directory holds db.dump and rustfs.tar. A separate PostgreSQL restore and the running database before and after rollout agreed on 94 users, 249 documents, 256 conversations and 1,122 messages. The RustFS tar checksum matched its container copy. The isolated test project is stopped with its volumes retained.
