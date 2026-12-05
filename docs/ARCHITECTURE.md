# DocuMind architecture

The Next.js browser app calls FastAPI for identity, workspaces, documents and conversations. FastAPI uses PostgreSQL as the authoritative store for records and Redis for browser sessions. An ingestion worker consumes Redis jobs, reads original files in RustFS, parses and chunks documents, and writes optional local BGE vectors to Qdrant. The existing Qdrant write and deletion paths keep document indexing compatible with already-uploaded documents.

Phase 1 keeps chat and workflow history readable and responds with HTTP 503 for new answer requests. [AGENTS.md](../AGENTS.md) specifies the Phase 2 retrieval and agent architecture.
