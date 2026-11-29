# Agentic RAG security audit

The earlier [application audit](../SECURITY_AUDIT.md) covers Argon2id, HttpOnly Redis sessions, bearer JWTs, CORS, CSRF, SQL binding, upload screening and production release blockers.

| Check | Status | Evidence |
| --- | --- | --- |
| External AI off by default | PASS | LLM_PROVIDER defaults to disabled. Cloud mode also requires explicit per-request consent in the backend. Existing key configuration alone cannot activate cloud requests. |
| Ingestion stays local | PASS | Local parser, CPU embeddings, PostgreSQL and Qdrant. The only Gemini SDK call is in app/rag/gateway.py. |
| Bounded disclosure | PASS | Question and excerpts are minimized, common credentials are pattern-redacted, contact redaction is configurable, and gateway budgets include retry payloads. Prompts and responses are omitted from routine logs. |
| Complete secret/PII detection | NOT VERIFIED | Pattern-based redaction cannot identify all names, sensitive facts or credential formats. Selected excerpts may still reveal sensitive information. |
| Tool authorization | PASS | Tool execution is read-only except local arithmetic. Request identity, workspace, uploader, document and page restrictions come from the server. The model receives opaque aliases and cannot execute code or access arbitrary URLs. |
| Prompt-injection resistance | NOT VERIFIED | Tool allowlist, provenance checking and disclosure limits reduce impact. Natural-language attacks may still influence decisions or phrasing. |
| Abuse controls | FAIL | Existing IP throttling is process-local. Shared quotas, workspace size limits and production resource protections remain open. |
| Deployment TLS, least privilege and malware isolation | NOT VERIFIED | The local stack is loopback-bound. Review production ingress, Redis, PostgreSQL, object-storage and parser isolation separately. |
| Legacy API bearer revocation | FAIL | Bearer JWTs remain valid until expiration. Browser logout revokes the Redis session. |

Consent applies only to the submitted question. Unchecking it or using a local mode prevents future cloud requests. Google receives question text and selected excerpts when consent is granted. Review [Gemini data terms](https://ai.google.dev/gemini-api/terms) before use with sensitive documents. Provider pricing and billing policy are properties of the Cloud project; the app does not activate billing or switch providers.
