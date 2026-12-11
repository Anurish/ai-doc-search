# Temporal and Graph RAG baseline

Phase 0 used the `documind-temporal-audit` Compose project with separate PostgreSQL, Redis, Qdrant and RustFS volumes. It shared the cached BGE model with the main application. The existing evaluator and relevance judgments were used as-is.

## Retrieval

The evaluator indexed 20 synthetic documents in 19.61 seconds. Its grades measure the rank of the first relevant document, while browser checks separately assess evidence selection and citations.

| Set | Strategy | Recall@1 | Recall@5 | Recall@10 | MRR | nDCG@10 | Median ms | p95 ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Development (30) | Dense | .9667 | 1.0 | 1.0 | .9833 | .9877 | 136.0 | 363.5 |
| Development (30) | Sparse | .9000 | 1.0 | 1.0 | .9400 | .9550 | 129.8 | 293.8 |
| Development (30) | Hybrid | .9333 | 1.0 | 1.0 | .9611 | .9710 | 74.4 | 272.1 |
| Held-out (20) | Dense | .9500 | 1.0 | 1.0 | .9750 | .9815 | 75.3 | 113.4 |
| Held-out (20) | Sparse | .8000 | .9000 | .9000 | .8225 | .8409 | 48.9 | 130.6 |
| Held-out (20) | Hybrid | .8500 | 1.0 | 1.0 | .9125 | .9346 | 73.5 | 154.0 |

The recruiting query’s hybrid order was `policy-abroad`, `policy-equipment`, `policy-hybrid`, reproducing the known rank-3 result. Latencies include HTTP and are subject to contention from the concurrently running browser tests.

## Resource snapshots

Docker Desktop exposed 7.719 GiB to its Linux engine. The main stack started the audit at about 4.33 GiB of summed container memory. Qdrant accounted for 3.738 GiB of that snapshot and CPU stayed below 1% per service. During isolated verification, the isolated stack used about 1.25 GiB. Its API used 555 MiB and 11% CPU, its worker used 447 MiB and 36% CPU, and Qdrant used 59 MiB and 10% CPU. These are point-in-time Docker readings.

## Regression evidence

- The focused contextual extraction suite passed all seven tests on the Windows host. The cumulative suite passed 89 tests against isolated Linux services, including the integration cases. A Windows run had 78 passes, 4 skips and 7 lifespan failures caused by Psycopg’s incompatibility with the default Windows Proactor loop. Linux `pip check` reported consistent dependencies.
- The Edge browser displayed Northstar’s $42 meal limit and alcohol exclusion, the $30 receipt threshold and 12-calendar-day filing deadline, three days of carryover expiring October 15, and the 20-working-day onsite rule with the written People Operations exception. The unseen paraphrase also passed with the distractor excluded.
- The original isolated frontend image predated Automatic mode and inline source links. The audit rebuilt the isolated frontend from the workspace and refreshed the changed API modules inside the isolated container. The main stack continued running on its existing images.
- The rebuilt frontend exposed a missing filing deadline and repeated citation links in the provider fallback. The extractor now calculates coverage from rendered evidence, retains complementary adjacent clauses and presents each cited source once. The cumulative Linux suite after these changes passed all 89 tests in 37.19 seconds.
- All four focused Edge workflows then passed. Cedarworks showed the $60 allowance with the alcohol exclusion, the $25 receipt threshold with the 15-calendar-day filing deadline, five days of carryover expiring March 31, unused training funds expiring, the 10-business-day onsite requirement with the HR exception, and the $750 training budget with its prior approval requirement. Inline links opened the cited excerpts. The consent workflow verified decline and provider-failure fallback with two distinct cited sources.
- Live provider acceptance remains blocked in the isolated run, which uses an intentionally invalid Groq fixture and disables the other provider keys.
