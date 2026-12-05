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

Replace the placeholders before starting a fresh stack. Use the existing .env and named volumes when upgrading an existing checkout. Open http://127.0.0.1:3000 and sign in or create an account. Phase 1 keeps existing conversations readable while answer generation is unavailable.

To enable local BGE indexing, set EMBEDDING_MODEL=BAAI/bge-small-en-v1.5 in .env. The model downloads on first use and is cached in the named model volume. Re-index documents after changing the embedding model.

## Browser smoke test

Start the Compose stack, then run the following from the frontend directory. Use a disposable test database because registration creates a user.

    npm ci
    npx playwright install chromium
    npx playwright test

Set DOCUMIND_BROWSER_CHANNEL=msedge to use Microsoft Edge if it is already installed. Set DOCUMIND_WEB_URL if the frontend uses a different address.


## Portfolio and hosted demos

GitHub hosts the code, diagrams and synthetic examples. Use a local walkthrough or a separate deployment for a working demo. A small VM with Docker Compose can host the same services. Configure a reverse proxy with HTTPS and persistent disks. GitHub Pages can host project documentation; the app itself needs FastAPI and the backing services. Free hosts may sleep, impose process or RAM limits, or use ephemeral disk. Treat those deployments as disposable demos.

Docker volumes for PostgreSQL and RustFS preserve account data and original documents. Redis and Qdrant benefit from persistence, and the model cache avoids downloads. Keep these services behind the backend. The optional CPU model can be loaded by both API and ingestion processes. Size memory using measured container RSS plus database, cache and Docker VM overhead. Production customer data requires backup restore tests, TLS, least-privilege identities, parser isolation, shared rate limits and documented provider approval.
