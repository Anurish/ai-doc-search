# Deployment guide

## Windows local install

Install Git and Docker Desktop with Docker Compose v2 and Linux containers. From PowerShell:

```powershell
git clone https://github.com/Anurish/ai-doc-search.git
Set-Location ai-doc-search
Copy-Item .env.example .env
notepad .env
docker compose up -d --build --wait
```

Replace the placeholders in the editor before starting. Open http://localhost:3000 and create an account and workspace. Basic Search needs no key, model download, GPU or separate Python/Node install.

For Semantic Search, set these values in .env and repeat the startup command:

```dotenv
AI_EXTRAS=[semantic]
EMBEDDING_MODEL=BAAI/bge-small-en-v1.5
```

The embedding artifact is downloaded on first use and cached in a named volume. Use the re-index button on existing completed documents. For Agentic AI Research, set `AI_EXTRAS=[semantic,agent]`, `LLM_PROVIDER=gemini`, and a server-only `GEMINI_API_KEY`. The default is `gemini-3.1-flash-lite`, a structured-output-capable model with a listed free tier. [Model documentation](https://ai.google.dev/gemini-api/docs/models/gemini-3.1-flash-lite) ? [Pricing and tiers](https://ai.google.dev/gemini-api/docs/pricing#gemini-3.1-flash-lite) Use a project with an unpaid quota and no billing when accidental charges are a concern. The app cannot inspect the account's billing status. Use sanitized or synthetic samples for a public demo.

Run the optional benchmark from the project root after enabling Semantic Search:

```powershell
docker compose run --rm --no-deps --volume "${PWD}:/bench:ro" --workdir /bench api python -m scripts.benchmark_rag examples/research-fixtures.json
```

The benchmark script can also run locally with the semantic dependency installed and `python -m scripts.benchmark_rag examples/research-fixtures.json`.

## Portfolio and hosted demos

GitHub hosts the code, diagrams and synthetic examples. Use a local walkthrough or a separate deployment for a working demo. A small VM with Docker Compose can host the same services. Configure a reverse proxy with HTTPS and persistent disks. GitHub Pages can host project documentation; the app itself needs FastAPI and the backing services. Free hosts may sleep, impose process or RAM limits, or use ephemeral disk. Treat those deployments as disposable demos.

Docker volumes for PostgreSQL and RustFS preserve account data and original documents. Redis and Qdrant benefit from persistence, and the model cache avoids downloads. Keep these services behind the backend. The optional CPU model can be loaded by both API and ingestion processes. Size memory using measured container RSS plus database, cache and Docker VM overhead. Production customer data requires backup restore tests, TLS, least-privilege identities, parser isolation, shared rate limits and documented provider approval.
