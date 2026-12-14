# Corrective research verification

## Prior manual execution

These measurements come from the three persisted chat.answer execution traces on the main stack. All used Gemini 3.1 Flash Lite with ten selected documents. Each used list_documents, two hybrid searches and no graph tool. Each discovered six unique chunks. All three used the seven-call allowance including synthesis and review. Two traces include one unavailable response apiece, so token totals cover the reported responses only.

| Current edit | Correlation ID | Reported tokens | Server ms | Calculator attempts / successes | Result |
|---|---|---:|---:|---:|---|
| Two nights at 220 | 07e3e36a-f272-4db6-a2eb-f49566f6c297 | 25,488 | 23,211 | 0 / 0 | Partial |
| Change rate to 250 | 31f15d30-4be2-426f-8a33-1df4c4fe3377 | 25,481 | 23,188 | 1 / 0 | Complete |
| Three nights | 9cd48ad5-b0b4-4df3-934f-8601a4a005ff | 31,544 | 21,793 | 2 / 0 | Partial |

The first turn skipped an invalid section read and cited the authority matrix on page 2. It missed the financial thresholds on page 1. The second cited page 1 but the reviewer accepted four claims with no successful calculator result. The third cited only the finance side of the ordinary lodging conflict. Earlier answers had cited the deployment procedure and finance policy together. The final two turns each filtered two chunks on the second search. Protected logs do not identify those chunks or disclose the rejected operands. The previous calculator provenance gate returned the generic tool_rejected code for an unknown operand. The validator recognized digits only and required user excerpts in the current question. Repeated arithmetic errors advanced the stalled-search counter. Claims labeled as inferences could bypass the requirement for a calculator reference.

## Correction boundaries

The model can attach separate evidence queries to hybrid_search and request a scenario continuation by quoting the current edit. LangGraph executes the queries under the original budgets and can follow a referenced entity through the scoped graph. The reviewer maps objectives to supported claim indexes. The backend keeps unchecked objectives partial. An incomplete draft can request a corrective round while the remaining budget permits it. Search results and calculations remain outside durable checkpoints.

For explicit edits the earlier-question consent category and exact document selection gate access to recent user questions. Earlier citation identities are bounded lookup hints. Current document permissions, metadata, chunk rows and the memory-clear boundary govern the evidence returned. Earlier answer text and earlier calculations are never calculator inputs. Exact user phrases, source IDs and intermediate results establish operand provenance. A changed quantity with matching unit wording supersedes the earlier value. Semantic interpretation is still needed for ambiguous edits and conditions.

## Acceptance criteria

For two eligible nights at 220, the pre-tax total is 440. At 250, expense is 500, reimbursement is 456 and personal cost is 44. Both require the Cost Centre Lead assuming the complete tax-inclusive claim stays within 600. For three nights at 250, only two nights use the emergency cap. If night three qualifies under standard rules, add either 146 or 171 to 456, yielding 602 or 627 before tax. Both require the Finance Controller under the stated whole-claim assumption. The documents establish no precedence. Emergency approval, proof of the evacuation, attachment, receipt, filing and other applicable conditions still matter.

## Independent checks

The first isolated regression run found an extra call on immediate abstention. Requiring a tool attempt before a corrective retry restored the original replay contract. The focused Docker rerun passed 75 tests in 240.58 seconds with five test-environment JWT key-length warnings. The ten host checks include overlapping cases from Docker. They cover superseded quantities, a changed shipment weight and continued crate count, targeted signatory retrieval, explicit coverage and a change from four to five days under two independent daily limits. The latter produced 650 and 675 with separate source provenance.

A read-only verification using the restored conversation recovered eight distinct current chunks, including authority page 1 and both competing caps. An old date, a simulated memory-clear boundary and an empty scope yielded no results. Removing a document from the eligible map prevented its chunks from being returned.

The Edge fixture uses scripted tool calls and a simulated reviewer. It cannot establish autonomous reasoning. Without usage reports the conservative byte-based accounting exhausted the budget after the eight successful calculator executions across three turns, before synthesis. The production budget is unchanged. The separate reported-usage path supplies synthetic usage metadata to exercise dispatch and review. An intermediate fixture iteration assumed a nonempty response on refreshing prior citations and failed on an empty list. The fixture now handles that response and exercises citation revalidation using retrieved source text.

## Browser evidence

The final Edge fixture replay passed. The real browser submitted three separately approved turns to an isolated application with ten synthetic PDFs. The local replay selected the searches and operands, copied retrieved excerpts, and returned an incomplete reviewer verdict. The application executed and validated the calculator operations. No cloud calls were made and actual provider token usage was unavailable. Each turn had four simulated responses, three hybrid searches and a graph search that added five new chunks to the five already retained. Follow-ups performed a citation refresh. All outcomes were partial because the fixture supplied no semantic objective mapping.

| Turn | Browser ms | Server ms | Recent questions | Successful calculations | Citations |
|---|---:|---:|---:|---|---|
| 1 | 12529 | 11400 | 0 | 440 | 05-approval-authority.pdf p. 1, 08-policy-exceptions.pdf p. 1 |
| 2 | 3933 | 2955 | 1 | 500, 456, 44 | 08-policy-exceptions.pdf p. 1, 05-approval-authority.pdf p. 1 |
| 3 | 5795 | 4759 | 2 | 750, 456, 602, 627 | 08-policy-exceptions.pdf p. 1, 06-finance-reimbursement.pdf p. 1, 09-field-deployment.pdf p. 2, 05-approval-authority.pdf p. 1 |

The two third-night additions cited different standard lodging sources. The fixture returned the actual expense approval bands as excerpts. It did not infer the applicable role. The two searches beyond the primary hybrid lookup and the graph traversal are corrective retrieval attempts. The first browser duration includes cold retrieval. None of these durations measures Gemini performance.

The third turn recorded the following paths.

- Finance Reimbursement Policy · REQUIRES · Finance Review Procedure → Finance Review Procedure · DEPENDS_ON · Cost Centre Lead Role
- Finance Reimbursement Policy · CONTRADICTS · Field Deployment Procedure → Field Deployment Procedure · REQUIRES · External Release Procedure → External Release Procedure · REQUIRES · Security Release Form
- Finance Reimbursement Policy · CONTRADICTS · Field Deployment Procedure
- Finance Reimbursement Policy · REQUIRES · Finance Review Procedure
- Finance Reimbursement Policy · CONTRADICTS · Field Deployment Procedure → Field Deployment Procedure · REQUIRES · External Release Procedure → Information Security Policy · REQUIRES · External Release Procedure
- Emergency Lodging Procedure · EXCEPTION_TO · Finance Reimbursement Policy
- Field Deployment Procedure · REQUIRES · Finance Reimbursement Policy
- Finance Reimbursement Policy · CONTRADICTS · Field Deployment Procedure → Field Deployment Procedure · REQUIRES · External Release Procedure

Offline binding of the eleven default tools using the Gemini integration preserved both new planning fields. The new semantic behavior, including selection of the appropriate tools, completeness of the role assignment and handling of ambiguous follow-up edits, still requires a live Gemini evaluation.

## Deployment

The local API and worker use image 66db6edb7738. Their 60 Python files matched the workspace digest. The unchanged frontend returned HTTP 200. The API took longer to start than the initial Compose health wait, then reached healthy status and returned ready with PostgreSQL connected. The unauthenticated protected status endpoint returned 401. Dependency checking passed. The main-stack read-only memory checks reproduced the restored-database findings.

Counts were unchanged at 94 users, 249 documents, 256 conversations and 1158 messages. The verified PostgreSQL dump and RustFS archive are in backups/corrective. Rollback image tags are pre-corrective-81c837b. The isolated project was stopped with its volumes intact.
