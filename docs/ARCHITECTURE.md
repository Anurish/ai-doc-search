# Architecture

The frontend is Next.js with React and TypeScript. FastAPI validates requests and runs authentication and workspace authorization. PostgreSQL stores account, workspace, extracted text, version and conversation records. RustFS stores original uploads. Redis backs browser sessions and the ingestion queue. Qdrant stores optional vectors. Docker Compose runs the services on the user's machine or the operator's server.

```mermaid
flowchart LR
    UI[Browser] --> API[FastAPI]
    API --> DB[(PostgreSQL)]
    API --> Store[(RustFS)]
    API --> Queue[(Redis queue)]
    Queue --> Worker[Ingestion worker]
    Worker --> Store
    Worker --> Parse[Local extraction and chunking]
    Parse --> DB
    Parse --> Embed[Optional CPU embeddings]
    Embed --> Vector[(Qdrant)]
    API --> Retrieve[Scoped keyword and vector retrieval]
    Retrieve --> DB
    Retrieve --> Vector
    Retrieve --> Extract[Local extractive answer]
    API --> Consent{Cloud mode and per-question consent}
    Consent --> Agent[Bounded research loop]
    Agent --> Retrieve
    Agent --> Gateway[Privacy gateway]
    Gateway --> Gemini[Gemini Developer API]
    Agent --> Verify[Verify citation IDs and quotes]
    Verify --> UI
    Extract --> UI
```

## Indexing

Upload checks accept PDF, DOCX, XLSX, CSV and PPTX. The route generates a document ID and SHA-256 fingerprint, stores the blob locally, records the job, and queues processing. Parsers retain available page and section metadata. Chunk size and overlap are configurable character limits. The worker uses one lazily initialized CPU embedding model per process when enabled. The default model in the optional setup is quantized BAAI/bge-small-en-v1.5, with 384-dimensional vectors and an approximately 67 MB artifact. [FastEmbed model catalog](https://qdrant.github.io/fastembed/examples/Supported_Models/) Matching existing chunks reuse their embeddings. Model names and the FastEmbed runtime version identify a vector namespace. The version identifier is a package/model identity, not a pin of the upstream model artifact hash.

A model change creates a new collection namespace, even if the vector dimensions match. Use the document's re-index action to reuse its extracted text, upsert its new vectors, and request cleanup of the previous collection entries after the database commit. Legacy vectors never satisfy local-model searches. Stale vector hits must match a live authorized SQL row.

## Search and agent execution

Basic Search ranks keyword matches and extracts passages. Semantic Search adds local query embeddings and fuses vector and keyword ranks with Reciprocal Rank Fusion. A relevance gate removes low-signal candidates. The existing assisted resume section handling remains available.

Agentic AI Research uses a small custom loop because the work is a short, in-request sequence. Existing LangGraph workflows remain available for their separate workflow endpoints. Gemini chooses typed actions. The backend executes only registered tools with authenticated scope, detects repeated calls, and validates citations at completion. The calculator accepts two numeric operands already present in evidence and four arithmetic operations. Cloud actions can refine a query or search different authorized documents before answering.

The UI offers an explicit checkbox for each cloud question. The gateway sends a bounded question and excerpts identified by temporary numbers, omitting filenames, database identifiers and authentication headers from model input. The SDK uses the API key as request authentication. The application never sends original uploads to Gemini. On a personal PC all local steps run on that PC. On a hosted installation all local steps run on the host.
