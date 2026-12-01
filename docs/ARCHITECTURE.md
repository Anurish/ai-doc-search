# Architecture

See the [README](../README.md#architecture) for service and Automatic research diagrams. The browser talks to FastAPI. PostgreSQL stores accounts, extracted text, workspaces, and conversation history. Redis backs browser sessions and the ingestion queue. RustFS stores original files. Qdrant stores optional vector indexes. Docker Compose connects these services, and the published ports bind to loopback.

## Indexing and retrieval

The upload route checks file type and size, stores the original, and enqueues processing. The worker parses supported PDF, DOCX, XLSX, CSV, and PPTX files and keeps available page or section metadata. Image-only uploads may require external OCR. With optional embeddings enabled, the worker computes vectors locally and writes them to a model-specific collection. Re-index completed documents after enabling or changing the embedding model. Retrieval reconciles vector hits with live, authorized SQL records.

Local search combines keyword and optional vector results with reciprocal rank fusion, then uses query relevance and dense similarity to refine ranking. Automatic uses local scope resolution and can split explicit compound questions or do a bounded corrective lookup. A simple question or a supported policy calculation may finish locally.

## Cloud research and human review

Automatic considers cloud research after local evidence checks. Provider setup, workspace policy, and per-turn consent gate execution. The UI can pause for clarification or approval, and restores a pending consent request when its conversation is reopened. The workflow endpoint stores checkpoints and revalidates authorization on resume. A row lock protects against duplicate completion.

Cloud research uses a bounded backend action loop shared by Groq and Gemini. LangGraph is used for workflow checkpoints. The provider can choose an authorized retrieval action, inspect the updated evidence, request supported arithmetic, draft an answer, or abstain. For planned turns, the model identifies objectives and the backend validates typed claims against the current excerpt set. It verifies exact quotes, numeric provenance, and authorization. A separate model call checks semantic support and completeness. After a rejection the loop can search or revise within its budget. It preserves reviewed findings where possible and labels incomplete results.

Only a consented provider receives the minimized question, selected excerpts, and relevant tool or review context. A cumulative per-turn budget bounds the payload. Pattern-based redaction is limited. The gateway sends neither original files nor credentials in prompt text. Groq quota fallback may use Gemini only if configured and approved for that turn.

~~~mermaid
sequenceDiagram
    participant U as Browser
    participant A as FastAPI
    participant R as Local retrieval
    participant C as Configured cloud provider
    U->>A: Ask with selected document scope
    A->>R: Authorize and retrieve
    alt Cloud research needed and available
        A-->>U: Store and show consent request
        U->>A: Resume original turn
        A->>A: Recheck scope and provider consent
        A->>C: Bounded question and excerpts
        loop Within the tool budget
            C-->>A: Tool action or draft
            A->>R: Execute allowed retrieval action when requested
            A->>C: Return updated authorized evidence as needed
        end
        A->>A: Check quotes, citations, authorization, and numbers
        opt Planned research
            A->>C: Review claim support and coverage
        end
    end
    A-->>U: Cited answer, partial findings, or abstention with execution details
~~~
