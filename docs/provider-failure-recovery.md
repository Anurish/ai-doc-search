# Recovery after interrupted research

## Production incident

Correlation 3f387c8e-9275-4891-989c-365d64562e6b used Groq openai/gpt-oss-120b. The first response reported 3,292 tokens. Three hybrid searches returned seven records and five unique chunks. A graph expansion returned ten records including five additional chunks. There were three corrective attempts, three recent questions, one episodic topic and no completed calculations.

The second research call failed in 110 ms with APIStatusError, HTTP 413 and rate_limit_exceeded. The logged provider request ID is req_01m9ts2wfqefcacn1brmeybkms. The six messages contained 27,676 bytes of content and included one tool response. Groq reported 94 of 100 requests and 4,917 of 8,000 tokens remaining, token reset in 23.122 seconds and Retry-After of 25 seconds. This was a provider request-size rejection with a token limit signal. No second-call token count was returned. Content bytes do not include all tool schema overhead and cannot establish the exact provider token demand.

The research graph retained the passages. Fallback applied the standalone answer filter to only the latest price edit. The lexical and semantic requirements discarded the selected sentences, replacing the evidence list with an empty list. The API emitted the misleading notice. The original request took 5,192 ms, including 2,717 ms of passage embedding. A read-only reconstruction from the logged chunk IDs reproduced zero findings using the original selection function. The original tool query strings were deliberately absent from the production logs.

## Correction

Current search queries and entity terms remain in the turn only. Related recent questions supply retrieval terms and prior citation IDs act as lookup hints. The application rechecks the current selection, permissions, temporal scope and PostgreSQL source identity before extraction and verifies outgoing citations at commit. The failure path ranks source sections separately from complete-answer confidence. Matched rules retain surrounding conditions. Unconfirmed matches remain labeled. Successful calculator records can be shown as arithmetic only, with transitive operand source references. Missing operand sources prevent display. An interrupted provider keeps its failure status.

Repeated passages in a single tool response now carry the additional graph relationships on their first occurrence. The router treats a 413 with rate_limit_exceeded as a provider-specific cooldown. It does not retry the same oversized request. An unrelated 413 remains a provider error.

## Edge replay

The isolated browser used ten synthetic PDFs and a simulated provider. It began with the evacuation scenario and followed with the original USD 250 nightly price edit. The recorded tool plan used three hybrid searches and a graph expansion. The second call simulated the size rejection. The API assembled 22,592 bytes of message content in this replay. The histories and generated searches differ from production, so the two sizes are not a controlled performance comparison. There were no live requests or quota charges. The alternative Gemini challenge had a new request ID and declining it sent no chat request to Gemini.

Browser elapsed time was 8506 ms and server execution time was 6347 ms. The replay included 2 simulated provider attempts.

Agentic research could not be completed. Rate limited. Relevant local evidence is shown without synthesis.

Relevant evidence (not a complete answer):

- **Version 1.3 · from 2026-07-01** — 1. Emergency lodging: Emergency Lodging Procedure is an exception to Finance Reimbursement Policy. When an official evacuation order displaces a technician, lodging may be reimbursed up to USD 228 per night before tax for the first two nights only. The Duty Operations Manager must provide written approval before booking. Attach the evacuation order and the written approval to the claim. The finance filing deadline, receipt rules and claim approval bands still apply. See "06-finance-reimbursement.pdf". [1] — Page 1

- **Version 5.0 · from 2026-07-01** — 2. Travel planner note: Standard domestic lodging is reimbursable up to USD 171 per night before tax. The procedure and Finance Reimbursement Policy carry the same issue date and authority level. Their standard lodging limits differ, and the register gives no precedence rule. If the visit is affected by an official evacuation, use the emergency lodging approval process before booking. See "08-policy-exceptions.pdf". See "05-approval-authority.pdf". [2] — Page 2

- **Version 4.1 · from 2026-07-01** — 2. Release and exception authorities: External Release Procedure requires Security Release Form. Security Release Form depends on Security Duty Officer Role. The Security Duty Officer signs only after the project owner records a release recommendation. The Duty Operations Manager can approve the emergency lodging exception defined in Policy Exceptions. The manager’s authorization does not replace the financial claim approval. Policy exception owners cannot approve their own exception requests. See "07-information-security.pdf". See "08-policy-exceptions.pdf". [3] — Page 2

- **Version 4.1 · from 2026-07-01** — 1. Expense approval bands: The Cost Centre Lead approves complete expense claims up to and including USD 600. The Finance Controller approves claims above USD 600. Claims above USD 2,000 also require Operations Director approval. Applicants cannot approve their own claims. Bands apply to the whole claim, including taxes. Finance Review Procedure depends on Cost Centre Lead Role. [4] — Page 1

- **Version 2.4 · from 2026-07-01** — 1. Standard travel limits: Standard domestic lodging is reimbursable up to USD 146 per night before tax. An approved exception may raise this cap. Meals are reimbursable up to USD 47 per day including tax and tips. Minibar purchases and alcoholic drinks are excluded. Finance Reimbursement Policy contradicts Field Deployment Procedure. This edition and the Field Deployment Procedure are co-issued. The release record gives neither a precedence rule for the conflicting standard lodging caps. See "09-field-deployment.pdf". [5] — Page 1

- **Version 2.4 · from 2026-07-01** — 2. Claim intake: Submit an itemized receipt for each transaction of USD 38 or more. Submit the complete claim within 18 calendar days after returning. The return date is day zero. The eighteenth day is included. Finance Reimbursement Policy requires Finance Review Procedure. See "05-approval-authority.pdf". See "08-policy-exceptions.pdf". [6] — Page 2

- **Version 5.0 · from 2026-07-01** — 1. Close-out workflow: Field Deployment Procedure requires External Release Procedure. Field Deployment Procedure requires Finance Reimbursement Policy. Before closing an external diagnostics visit, finish the restricted telemetry handoff and enter its transfer reference in the deployment closure log. Then assemble the travel claim. See "07-information-security.pdf". See "06-finance-reimbursement.pdf". [7] — Page 1

### Citation order

1. 08-policy-exceptions.pdf p. 1
2. 09-field-deployment.pdf p. 2
3. 05-approval-authority.pdf p. 2
4. 05-approval-authority.pdf p. 1
5. 06-finance-reimbursement.pdf p. 1
6. 06-finance-reimbursement.pdf p. 2
7. 09-field-deployment.pdf p. 1

## Regression checks

The final focused Docker run passed 90 tests in 171.56 seconds. The isolated test JWT key produced five length warnings. Failure injections covered the initial request, hybrid retrieval, a dated search, graph expansion, final synthesis and semantic review. The isolated Edge workflow verified rendering of the interrupted follow-up and fresh named consent. No live token usage or acceptance of the smaller request by Groq was tested.

The backup restored successfully into the isolated PostgreSQL instance. The RustFS archive digest matched the container copy. Backups remain under backups/recovery57 and the rollback image tags are pre-recovery57-57df45d.

## Main rollout

The API and worker run image e47ed16f43da. All 60 Python files matched the workspace. The frontend returned 200, readiness confirmed the database connection, unauthenticated provider status returned 401 and pip check passed. Counts remained 94 users, 249 documents, 256 conversations and 1,162 messages.

On the deployed image, the old compressor again returned zero findings. Its two focal terms were charge and instead, neither present in the ten logged passages. Using the current and previous questions without reconstructing the missing tool queries recovered six excerpts. They included USD 146, USD 171, USD 228 and the Cost Centre Lead. The original conversation was left unchanged.
