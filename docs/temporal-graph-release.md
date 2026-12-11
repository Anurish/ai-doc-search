# Temporal and Graph RAG local release candidate

The independent corpus used 10 synthetic documents and five questions. It covers an exact version boundary, a historical policy, overlapping policies, a separate rescue exception, a three-step approval chain, undated distractors and an unrelated equipment question. Earlier frozen evaluation files retain their original questions and judgments. The held-out corpus SHA-256 is `9a43e203d537329af22866124fab0469211d8a5b77b9345d9c2967c7c21bcb2b`.

| Retrieval variant | Complete evidence | Passage precision | Temporal precision | Expected relationship recall | Relationship precision | Median | Citation identities |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Existing hybrid | 5/5 | 25.0% | 57.5% | 0% | — | 93.6 ms | 40/40 |
| Hybrid and temporal | 5/5 | 35.7% | 100% | 0% | — | 70.2 ms | 29/29 |
| Hybrid and graph | 5/5 | 23.1% | 55.6% | 100% | 100% | 163.8 ms | 43/43 |
| Hybrid, temporal and graph | 5/5 | 35.7% | 100% | 100% | 100% | 190.3 ms | 29/29 |

Complete means every expected source contained its independently judged excerpt. Passage precision counts expected excerpts among returned chunks. Temporal precision counts chunks whose document was applicable on the requested date. Citation identity was rechecked against the source endpoint for document, page, section, chunk ID and text. The high recall reflects the small corpus and broad retrieval budget. The combined variant returned all expected paths, including the three-hop boundary case. The local results describe retrieved evidence. Live provider attempts are counted separately.

## Running the evaluation

Point `DOCUMIND_EVAL_URL` at an isolated Compose project and run `python tests/retrieval/evaluate_temporal_graph.py`. Run `temporal-policy.spec.ts` for provider-independent browser evidence. `temporal-graph-live.spec.ts` also requires `DOCUMIND_LIVE_EVAL=1`, configured Groq and Gemini credentials, and an isolated stack. The live spec uploads only its synthetic subset through the browser and explicitly approves each current submission.

## Live browser outcomes

Three live attempts were made. Groq was **BLOCKED** by rate limiting after three calls on the West Berth case. Its partial local evidence showed the `07:15` rule and the superintendent’s sign-off. Gemini’s first response **FAILED** independent acceptance despite displaying three citations. It omitted the superintendent and paraphrased the strict `after 07:15` as `starting at 07:15`.

The existing grounding review now checks whether the accepted claims cover the requested objectives, in addition to checking support for each claim. Its final status is partial when coverage is incomplete. Tool and provider budgets were unchanged. The next judgment used a fresh confirmation corpus with SHA-256 `3c62667fd104c53c96070c4dcc5ea72c053aeee38be6c10831cbfc713465f7a6`. Gemini **PASSED** that case in Edge after three calls. It cited the strict `after 18:20` rule, Night Dispatch’s manifest review and the sector supervisor’s authorization. The original West Berth failure remains in the record. Autonomous live graph tool selection and broader live answer reliability are still open. The model used the temporal tool in the successful confirmation.

## Local rollout preparation

The main Compose project held 84 users, 204 documents, 208 conversations and 1,010 messages. The PostgreSQL dump was validated by restoring a separate test database and matching all four counts. The RustFS filesystem archive passed a full archive read. The private artifacts are under `backups/temporal-graph-20261212`.

| Backup | SHA-256 |
| --- | --- |
| PostgreSQL dump | `1b1d2f2425844c211935c75077deaad62817d8bf1af74cd6772f648cdf4b4025` |
| RustFS archive | `c653fef1236c42980cb5c1d4d240e5acb7befe02c2d9da3f1e9e265e15ede2fff` |

Rollback tags follow `documind-rollback:temporal-graph-pre-<service>-20261212`. The frontend’s original image ID was absent from the local image store. Its rollback image was captured directly from the running frontend container. The candidate API reused the existing locked dependency layers and passed `pip check`.

## Rollout evidence

The candidate runs in the main `ai-document-research` Compose project. The API and worker use image `sha256:ecc700f4fd214ad1a167b6f4dab3737e497baf8f1cf662ea414fbdb16857622e`, and the frontend uses `sha256:276849b155ed96e815db6524e67fb57fe238d9faa9a5f8be77d6bf666b6a717f`. The additive migration reached `e2094bce6103`. The original data volumes and the four baseline counts were preserved. The completed-document graph backfill reduced the pending count from 199 to zero. Running API and worker source hashes matched the workspace.

After frontend startup, `/app` returned HTTP 200 and `/health/ready` reported the database connection. An unauthenticated Edge session reached sign-in with no page errors, and `/auth/me` returned 401. Signed-in browser workflows used synthetic accounts on the isolated stack. The final cumulative run passed 97 backend tests in 34.16 seconds, and five focused Edge regressions against the isolated build passed in 1.9 minutes. One earlier run caught a transient dependency timeout appearing as an immediate ingestion failure. The worker now keeps retryable uploads pending until its durable attempt budget is exhausted. A focused test reproduces the timeout and checks all three attempts.

After graph backfill, the main stack used about 1.53 GiB of summed container memory. Qdrant accounted for 1.017 GiB, the API for 208 MiB, the worker for 91 MiB, and the frontend for 68 MiB. Qdrant was the busiest service in the sample at about 1.1% CPU. These snapshots are separate from browser memory and represent the local release candidate, with broader live semantic acceptance still open.

| Warm isolated retrieval repeat | API MiB | Worker MiB | Qdrant MiB | Median ms |
| --- | ---: | ---: | ---: | ---: |
| Hybrid | 469.1 | 354.0 | 123.0 | 70.5 |
| Hybrid and temporal | 469.3 | 354.1 | 124.3 | 86.2 |
| Hybrid and graph | 469.2 | 354.6 | 124.8 | 118.5 |
| Hybrid, temporal and graph | 469.6 | 354.1 | 121.9 | 108.5 |

The repeat sampled each container after its variant on the same warmed stack, so the readings include shared model residency and caches. They are snapshots rather than per-request peaks.
