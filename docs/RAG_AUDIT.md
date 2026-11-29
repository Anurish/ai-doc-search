# RAG audit

| Check | Status | Evidence |
| --- | --- | --- |
| Original behavior traced | PASS | Ingestion and query embeddings previously called Gemini when a key existed. Chat performed one retrieval pass and then used an extractive fallback or a Gemini answer call. Existing LangGraph routing did not drive live tool selection. |
| Local indexing and optional CPU embeddings | PASS | app/embeddings/providers.py and app/ingestion/service.py use FastEmbed only when enabled. Basic Search has no model dependency. |
| Hybrid fusion and tenant separation | PASS | app/retrieval/service.py uses RRF and live SQL checks. Qdrant collections separate embedding identities. Agent searches also constrain uploader ownership and workspace membership at the request boundary. |
| Re-indexing compatible with existing documents | PASS | The index route regenerates from extracted sections, keeps document IDs and uploads, and cleans previous points after successful replacement. Cleanup is best-effort. |
| Section and table handling | PASS | Existing parsers and chunker preserve available structure. OCR-required files are marked failed with a specific message. |
| Dynamic tools | PASS | app/rag/agent.py handles keyword, semantic, hybrid, per-document and comparison searches, metadata aliases and a constrained calculator. |
| Grounding | PASS | Citation IDs, quotes and numeric support are checked against evidence. Semantic entailment and analogy correctness remain unverified. |
| Large-workspace retrieval performance | NOT VERIFIED | Keyword ranking still scans scoped PostgreSQL chunks in process. Assess a PostgreSQL full-text index and pagination with a representative corpus. |
| Robust document format coverage | NOT VERIFIED | OCR is intentionally absent. Chunk boundaries are characters and whitespace; token-aware multilingual tuning remains future work. |
| Live Gemini quality | NOT VERIFIED | Mocked decisions verify control flow. Live quota, function/tool reliability and citation quality need separate synthetic evaluation. |
