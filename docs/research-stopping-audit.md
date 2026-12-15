# Research stopping audit, 15 December 2026

The previous graph used one count for every lookup. Two unproductive
results blocked subsequent retrieval in the same batch and triggered
synthesis at the next decision. Consuming the search allowance also
prevented arithmetic even with source operands already available.

The graph now counts unsuccessful retrievals separately for each tool,
normalized query or anchor, and scope. Two misses exhaust that strategy.
Changing the result count, neighbor radius or traversal depth alone does
not reset it. Exact repeat searches still skip execution. Different
queries, dates, documents and tools remain available within the original
call, time, token and step budgets. The model can finish at any point.
The calculator remains available when the search allowance is spent.

Each planned objective retains its matched source IDs. The grounding
review determines which objectives have support. A match alone cannot
establish coverage. New graph relationships on a retained chunk augment
its previous paths. No new checkpoint or persistent state is required.

## Offline verification

The isolated Linux suite passed all 146 tests twice on the final image.
The direct invocation exited zero in 119.74 seconds. There were 11 JWT
key-length warnings from test configuration. Ruff passed on the changed
Python files. The Phase 5 review fixture now tests both a six-call budget
and an eight-call budget allowing two further reformulations. Both check
authorization on every call and the original review and partial-answer
requirements. New cases cover same-batch work, retained paths, alternative
retrieval, arithmetic after search exhaustion and provider failure.

The broad offline Edge run had 10 passes, 10 failures and 9 skips.

| Browser check | Outcome |
| --- | --- |
| Automatic routing, local-search escalation, Phase 3 consent and Phase 4 retry | Four failures from an ambiguous Provider selector. The previous API reproduced the Automatic routing failure. |
| Historical local citation check | A recruiting question returned zero citations on both images. |
| Phase 8 historical questions | One local turn returned partial where the test expected complete. |
| Phase 7 local scope, history and memory | Timed out waiting for a chat response. |
| Phase 7 lost-response replay | Expected workspace error did not appear. |
| Phase 6 concurrent conversations | Timed out waiting for a chat response. |
| Asterfen workspace isolation | Workspace setup failed in the broad run. The serial rerun passed. |
| Phase 7 approval across restart and partial answer rendering | Skipped in the broad run. Both subsequently failed at the ambiguous Provider selector. |
| Corrective arithmetic, graph and temporal paraphrases, provider routing | Skipped in the broad run until their fixtures were enabled. All three passed on dedicated runs. |
| Temporal recovery after invalid tool arguments | Skipped in the broad run. The dedicated fixture omitted the 21-day entitlement on both images after the same tool sequence. |
| Phase 7 opt-in semantic memory and two held-out live temporal graph cases | Skipped. The pgvector browser configuration and live provider access were unavailable for this run. |

The offline selection excluded live OpenAI and Groq probes, forced Gemini
temporal research, and live Phase 7 and Phase 8 provider checks. Earlier
live probes found Groq authentication rejection, Gemini unavailability
and OpenAI inference blocked by exhausted credits. Historical and
held-out live acceptance remain open.

The offline provider-failure workflow passed in both the broad run and
its dedicated rerun. The dedicated run showed seven visible citations
and required fresh named approval for the next provider.

## Local deployment

API and worker image `2cd28d3c39cd` matched all 60 Python sources in
each container. The frontend stayed on `1ef1080de073`. Readiness,
unauthenticated denial, frontend HTTP and pip check passed. Counts were
unchanged at 94 users, 249 documents, 256 conversations and 1,166 messages.
The latest assistant message retained eight distinct citations. Their
row checksum matched the restored backup. Each excerpt and its document,
chunk, filename, page and section matched current records.

The validated PostgreSQL dump and RustFS archive are in the ignored
`backups/stop324` directory. Rollback images are tagged
`documind-api:pre-stop324` and `documind-frontend:pre-stop324`.
The deployment remains a local Release Candidate. No live model was used.
