# DocuMind v0.1.0 Developer Preview

DocuMind is a local-first research assistant for your documents. Upload files, ask questions in plain language, and inspect the sources behind each answer. The default installation runs on your machine with local keyword search. Optional CPU embeddings add hybrid retrieval. Optional Groq or Gemini research can plan a search, use authorized tools, and check a draft against its evidence.

**Release status:** Developer Preview for local evaluation with synthetic documents. Complex questions can yield partial answers or abstentions. Hosted production and confidential customer deployments need further hardening.

## What you can do

- Upload PDF, DOCX, XLSX, CSV, and PPTX files. The worker extracts and indexes supported text locally.
- Organize documents and conversations in workspaces and scope a question to selected files.
- Use keyword retrieval by default, or combine keyword and vector retrieval with locally run BGE embeddings and Qdrant.
- Ask in Automatic mode. When cloud research is needed and available, approve it for that turn or continue locally. Pending consent is restored when you reopen the conversation.
- Inspect document citations, actual provider calls, search steps, validation outcomes, and fallback reasons. Research tools are read-only and restricted to authorized documents.

## Start locally

Install Git and Docker Desktop with Compose v2. On Linux, Docker Engine with the Compose v2 plugin also works. The first build downloads images and dependencies.

~~~sh
git clone https://github.com/Anurish/ai-doc-search.git
cd ai-doc-search
~~~

Copy the example configuration:

~~~powershell
# Windows PowerShell
Copy-Item .env.example .env
~~~

~~~sh
# macOS or Linux
cp .env.example .env
~~~

Open `.env` and replace the local service credentials with unique values. Use a randomly generated JWT signing secret of at least 32 bytes. Keep the cloud keys blank and `LLM_PROVIDER=disabled` for the default local installation.

~~~sh
docker compose --env-file .env config --quiet
docker compose up -d --build --wait
docker compose ps -a
~~~

Open [DocuMind](http://localhost:3000/app). Create an account, an organization, and a workspace. In **Documents**, upload [Cedarworks Company Policy](samples/Cedarworks-Company-Policy.pdf), a fictional sample, and wait for **Completed**. Open **AI Assistant** and ask *When does carried-over leave expire?* The [synthetic contracts CSV](examples/synthetic-contracts.csv) is another upload example. The API exposes [OpenAPI documentation](http://localhost:8000/docs) and a [readiness endpoint](http://localhost:8000/health/ready). The one-shot `migrate` service exits after applying database migrations.

| Task | Command |
| --- | --- |
| Stop and preserve data | `docker compose stop` |
| Restart | `docker compose up -d --wait` |
| Rebuild after a code or build option change | `docker compose up -d --build --wait` |
| Inspect the API, frontend, and worker | `docker compose logs --tail 100 api frontend worker` |

Keep the same Compose project and volume names when updating. `docker compose down --volumes` removes the installation's saved data.

## Optional search and provider configuration

Set these values in the server-side `.env` and rebuild. The CPU embedding model downloads on first use and is cached in a Docker volume. Re-index existing documents from the Documents page after enabling or changing the embedding model.

~~~dotenv
AI_EXTRAS=[semantic]
EMBEDDING_MODEL=BAAI/bge-small-en-v1.5
~~~

For cloud research, use the following options. Set only the keys for providers you intend to use.

| Configuration | Settings |
| --- | --- |
| Groq primary | `AI_EXTRAS=[semantic]`, `LLM_PROVIDER=groq`, `GROQ_API_KEY`, `GROQ_MODEL=openai/gpt-oss-120b` |
| Gemini primary | `AI_EXTRAS=[semantic,agent]`, `LLM_PROVIDER=gemini`, `GEMINI_API_KEY`, `GEMINI_MODEL=gemini-3.1-flash-lite` |
| Groq with Gemini quota fallback | `AI_EXTRAS=[semantic,agent]`, `LLM_PROVIDER=groq`, `LLM_FALLBACK_PROVIDER=gemini`, both keys, and consent for both providers on that turn |

Keep `EMBEDDING_MODEL` set for these configurations. Re-run `docker compose up -d --build --wait` after changing extras or environment values. Provider availability, quota, and billing depend on the account. The backend does not inspect billing status. No local generative model or GPU is required. See the [deployment guide](docs/DEPLOYMENT_GUIDE.md) and [API reference](docs/API.md).

## Screenshots

| Document library after local indexing | Automatic research consent before any provider call |
| --- | --- |
| ![Synthetic CSV and PDF files marked completed](docs/screenshots/document-library.png) | ![In-conversation consent prompt with continue-locally option](docs/screenshots/cloud-consent.png) |

[Older cited-answer screenshot using a synthetic contract](docs/screenshots/basic-search.png).

## Architecture

~~~mermaid
flowchart LR
    Browser["Next.js browser UI"] --> API["FastAPI"]
    API --> DB[("PostgreSQL accounts, text, and chat")]
    API --> Blob[("RustFS originals")]
    API --> Redis[("Redis sessions and queue")]
    Redis --> Worker["Ingestion worker"]
    Blob --> Worker
    Worker --> Parse["Local extraction and chunking"]
    Parse --> DB
    Parse --> Emb["Optional local BGE embeddings"]
    Emb --> Q[("Qdrant vectors")]
    API --> Search["Scoped retrieval and reranking"]
    Search --> DB
    Search --> Q
    API --> Gateway["Consent and cloud request gateway"]
    Gateway --> Providers["Optional Groq or Gemini"]
~~~

| Layer | Technology |
| --- | --- |
| Frontend | Next.js, React, TypeScript |
| API and workflows | Python 3.12, FastAPI, SQLAlchemy, Alembic, LangGraph for workflow checkpoints |
| Local data | PostgreSQL, Redis, RustFS, Qdrant |
| Retrieval | Keyword search, optional FastEmbed CPU embeddings, reciprocal rank fusion, second-stage relevance scoring |
| Cloud reasoning | Groq and Gemini via a bounded backend action loop |
| Packaging | Docker Compose, pinned Python container dependencies, npm lockfile |

### Automatic Agentic RAG

~~~mermaid
flowchart TD
    Ask["Question and selected document scope"] --> Access["Authenticate and authorize sources"]
    Access --> Local["Retrieve locally and assess evidence"]
    Local --> Route{"Is cloud reasoning needed and available?"}
    Route -->|No| Direct["Local answer, partial findings, or abstention"]
    Route -->|Yes| Consent{"Pause for provider consent"}
    Consent -->|Continue locally| Direct
    Consent -->|Approve and resume| Plan["Provider plans objectives and selects a read-only tool"]
    Plan -->|Search or calculate| Tool["Execute authorized tool and refresh evidence"]
    Tool --> Plan
    Plan -->|Draft| Verify["Deterministic checks and separate semantic review on planned turns"]
    Verify -->|Supported| Save["Save answer, citations, and execution details"]
    Verify -->|Repair budget remains| Plan
    Verify -->|Incomplete or budget spent| Partial["Keep verified findings or fall back locally"]
    Direct --> Save
    Partial --> Save
~~~

A simple request may finish locally. Complex cloud turns can break the request into evidence objectives, retrieve missing context, and revise a rejected claim within the same budget. The backend checks citation IDs, explicit quotes, numerical provenance, and authorization. A separate model call reviews typed claims on planned research turns. That review is fallible, and completion is reported only when the available checks pass. See the [architecture notes](docs/ARCHITECTURE.md) and [RAG audit](docs/RAG_AUDIT.md).

## Privacy and access controls

- Original files, extracted text, accounts, conversations, and vector data are stored in local Docker volumes. A fresh clone starts with empty volumes.
- Indexing and local retrieval do not send document contents to Groq or Gemini. With per-turn consent, the approved provider can receive the question, selected excerpts, and relevant tool or review context within a cumulative data limit. Original upload files are never sent to the model.
- Workspace authorization and uploader-only access scope document listings, retrieval, and downloads. The backend rechecks scope on resume and controls tool execution independently of model output.
- Use `CLOUD_BLOCKED_WORKSPACES=*` to disallow cloud research across all workspaces, or list specific workspace IDs. Redaction is pattern-based and cannot reliably remove every sensitive detail. Leave cloud disabled for sensitive work.
- The supplied Compose ports are bound to loopback. Review the [security notes](SECURITY.md) and [security audit](docs/SECURITY_AUDIT.md) before exposing the service to a network.

## Verification and known limitations

- An isolated Docker build using the example environment started with the default local configuration and passed the API readiness check.
- In the December 2 synthetic Chrome run, two CSVs and one PDF reached **Completed** and Qdrant recorded four successful searches. Consent survived a reload and resumed the same question. The approved turn made four Groq calls and recorded 3,749 tokens. The verifier excluded an inexact quotation and displayed three cited findings as a partial answer. The local decline turn used zero cloud calls.
- The full Docker backend suite passed **168 tests**, with one opt-in semantic integration test skipped. Ruff passed. The suite includes simulated Groq and Gemini quota failures. See the [evaluation report](docs/EVALUATION_REPORT.md) for the scope of prior runs and the [release checklist](docs/GITHUB_READINESS.md) for publication checks.
- Search quality depends on document extraction and the local index. Image-only scanned PDFs may require OCR outside the app. Tables, multi-column layouts, and implicit references can lose context.
- Provider limits, malformed actions, and incomplete retrieval can result in partial findings or abstention. Semantic review can both reject valid conclusions and miss unsupported ones. A cited answer still needs human verification for important decisions.

## Proprietary status

DocuMind is a proprietary independent project. All rights in its original source code are reserved. Third-party components remain subject to their respective licenses and notices. GitHub's terms apply to public repository functionality.

## Planned enhancements

- External web research with clear source provenance and separate consent.
- Research report generation with citations and reproducible evidence.
- Improved research reliability across unseen document types, including better evidence coverage, corrective retrieval, and claim verification.

## Developer references

- [Contribution and test commands](CONTRIBUTING.md)
- [Frontend development](frontend/README.md)
- [Deployment guide](docs/DEPLOYMENT_GUIDE.md)
- [Architecture](docs/ARCHITECTURE.md)
