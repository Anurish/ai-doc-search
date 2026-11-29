# Evaluation

The [synthetic corpus](../examples/research-fixtures.json) contains fictional contracts and budget figures. Tests use mocked Gemini decisions for deterministic verification. Use the benchmark command in the deployment guide to measure the optional CPU model.

| Measure | Status | Evidence |
| --- | --- | --- |
| Tool choice, search refinement and citations | PASS | tests/test_agent_research.py checks a keyword miss followed by a semantic hit and verified citation. |
| Unauthorized documents, duplicate calls and consent | PASS | Mocked tests reject an unknown document alias, bound duplicate decisions, and block the gateway before transport without consent. |
| Arithmetic | PASS | Calculator tests cover supported operands, fabricated operands and unknown operations. |
| Citation fail-closed behavior | PASS | tests/test_answer_grounding.py rejects unknown sources, invented quotes and unsupported figures. |
| Retrieval Recall@2 and MRR@2 | PASS | Measured with the real CPU model and networking disabled after caching. See the results below. |
| Paired answer quality and reported live token usage | MEASURED | See the 12-question run below. Real token costs and general accuracy remain unverified. |
| Production latency and memory | NOT VERIFIED | Local synthetic timings exclude production concurrency, Docker VM overhead and live provider latency. |
| Real upload, Qdrant search and deletion | PASS | tests/test_local_semantic_integration.py passed in 9.64 seconds using isolated PostgreSQL, Redis, RustFS and Qdrant. |

## CPU benchmark

Four synthetic documents and four questions ran in Docker on the development machine. The first model initialization and indexing took 38.84 seconds including the download, with a 286.2 MiB peak Python RSS. A fresh process with the cached model and networking disabled took 6.26 seconds to load and index, and peaked at 267.6 MiB RSS.

| Retrieval mode | Recall@2 | MRR@2 | Mean search time |
| --- | --- | --- | --- |
| Keyword | 1.000 | 1.000 | 0.31 ms |
| Semantic | 1.000 | 1.000 | 22.99 ms |
| Hybrid | 1.000 | 1.000 | 23.37 ms |

This is an in-memory retrieval microbenchmark using the production embedding provider, with cosine ranking and RRF. It excludes Qdrant round trips and answer generation. The small corpus provides no evidence that any mode is more accurate. The paired answer run below measures observed end-to-end latency and answer quality separately.

## Paired answer-quality run

The [12-question dataset](../examples/answer-evaluation.json) uses the fictional Cedarworks policy, a travel memo with a conflicting cap, and project notes. The [runner](../scripts/evaluate_answers.py) uploaded these fixtures to a disposable Compose stack, indexed them, and called the real chat route. Basic and Semantic Search ran on all 12 questions. Agentic mode ran on the seven flagged questions with live Gemini and per-request consent. See the [recorded answers, excerpts, modes, and timings](answer-evaluation-results.jsonl).

Scores were reviewed against the full synthetic sources. A **complete grounded answer** supplies all requested facts with supporting evidence, or explicitly abstains when the selected documents lack the information. **Faithfulness** checks whether the cited text supports the claims the response makes. Abstentions and responses without factual claims are excluded from that denominator. An irrelevant quotation can be faithful to its source and still fail to answer the question.

| Mode requested | Complete grounded answers | Faithful responses with factual claims | Median response |
| --- | ---: | ---: | ---: |
| Basic Search, all cases | 7/12 | 5/5 | 57 ms |
| Semantic Search, all cases | 5/12 | 11/11 | 86 ms |
| Basic Search, paired subset | 3/7 | ? | ? |
| Semantic Search, paired subset | 2/7 | ? | ? |
| Agentic AI Research, paired subset | 2/7 | 4/6 | 27.3 s |

The Agentic setting produced **two Gemini answers, four local fallbacks, and one intentional local calculation**. Its five local answers matched Semantic Search verbatim. The seven turns attempted 21 cloud calls. Completed SDK responses reported 7,612 total tokens. Failed or timed-out attempts may have unreported usage. Two cloud turns timed out during simple retrieval questions, an eligibility question exhausted its time budget, and the two-rule travel question fell back after Gemini provided no cited answer.

| Case | Basic | Semantic | Agentic selection |
| --- | --- | --- | --- |
| Annual leave days | Complete | Complete | Outside paired subset |
| Carryover expiry | Complete | Complete | Complete, local fallback |
| Lost laptop deadline | Missed | Missed | Missed, local fallback |
| Meal cap and receipt threshold | Missed both | Receipt threshold only | Receipt threshold only, local fallback |
| Combined equipment and training limits | Complete | Complete | Complete, local calculation |
| Training eligibility | Missed | Unrelated excerpts | Unrelated excerpts, local fallback |
| Paid parental leave | Correct abstention | Unrelated excerpts | Correct about the fixture, unsupported by the citation |
| Remote work abroad approval | Missed | Unrelated excerpts | Outside paired subset |
| Expense claim window | Complete | Complete | Outside paired subset |
| Conflicting travel caps | Missed | Memo cap only | Memo cap correct; false claim that the policy has no cap |
| Python project | Complete | Complete | Outside paired subset |
| Missing project budget | Correct abstention | Unrelated excerpt | Outside paired subset |

### Findings

- **Visible similarity reflects execution.** The two local modes share the same extractive answer renderer. In this run, five Agentic turns used the local pipeline. The verified AI interpretation label identifies a Gemini answer, and the research activity describes the steps the app recorded.
- **A valid quotation can support the wrong claim.** Gemini cited the policy title to claim the document excludes any mention of parental leave. It also cited the start of page 1 for a meal-cap absence claim, even though the same page contains the $60 policy cap.
- **Completeness is still uneven.** The deterministic totals path preserved both amounts and renewal periods. Other two-part questions can lose one requirement, and the local search missed the 90-day training eligibility and one-hour device reporting rules under paraphrase.
- **Priorities for the next iteration.** Require evidence for every part of a compound question, reject document-wide absence claims based on excerpts, and separate resource-relevance ranking from page-level similarity when choosing snippets.

This is one small synthetic run with intermittent provider availability. It measures this deployment's responses on these fixtures. It does not establish general superiority, production latency, or live Gemini reliability. The mode settings and cloud opt-in were unchanged by the evaluation.


## Post-fix live run

On November 30, 2026, the same 12 fictional questions produced 31 responses in a disposable Compose stack. Only the fictional fixtures were eligible for cloud requests. The table uses the scoring definitions above. See the [response-level results](answer-evaluation-post-fix.jsonl).

| Mode requested | Complete grounded answers | Faithful responses with factual claims | Median response |
| --- | ---: | ---: | ---: |
| Basic Search, all cases | 7/12 | 5/5 | 54.5 ms |
| Semantic Search, all cases | 6/12 | 10/10 | 89 ms |
| Basic Search, paired subset | 3/7 | 2/2 | 48 ms |
| Semantic Search, paired subset | 3/7 | 5/5 | 92 ms |
| Agentic AI Research, paired subset | 3/7 | 5/5 | 23.529 s |

The seven Agentic selections produced one completed Gemini answer, five local fallbacks, and one local calculation. Six turns attempted cloud research, with 21 recorded requests and 5,755 reported tokens. Provider errors included HTTP 503, HTTP 504, and a read timeout. The only completed Gemini answer correctly cited the March 31 carryover deadline, which Basic Search also answered correctly. All five fallback answers matched Semantic Search on the same questions.

The paid parental leave question correctly abstained with zero citations across modes, including after a live Gemini timeout. The verifier rejected Gemini's unsupported claim of absence in the travel comparison. The fallback returned the memo's $75 cap but missed the policy's $60 cap. All modes returned the cited $1,050 equipment and training total via local arithmetic. No compound question in this run was answered completely by Gemini.

Citations for the factual responses supported the claims made. Several fallback citations were irrelevant to the question, including approval rules returned for training eligibility and page boilerplate returned for travel. For the two missing-information cases, Basic Search abstained on both and Semantic Search abstained on one. Agentic mode abstained on the only missing-information case in its subset.

The next quality target is retrieving evidence for each requested rule or source and identifying which parts remain unsupported. Live completion and latency need a larger repeat run before drawing reliability conclusions.
