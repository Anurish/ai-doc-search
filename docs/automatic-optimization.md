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
