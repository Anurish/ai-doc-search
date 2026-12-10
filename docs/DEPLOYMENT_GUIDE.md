# Local setup, deployment and rollback

## Windows setup

Install Git, Node.js 22, and Docker Desktop with Linux containers and Compose v2. Clone the repository, copy `.env.example` to `.env` only for a fresh install, replace local secret placeholders, then run from PowerShell:

```powershell
docker compose up -d --build --wait
docker compose ps -a
```

For an existing installation, keep its ignored `.env` and the current Compose project and volumes. Do not replace these with fresh credentials. Open [http://localhost:3000/app](http://localhost:3000/app); API readiness is `http://127.0.0.1:8000/health/ready`. Set `EMBEDDING_MODEL=BAAI/bge-small-en-v1.5` for local BGE indexing. First use downloads model artifacts into the retained model cache volume.

The template documents Groq and Gemini settings. Keep cloud mode disabled until credentials are valid. Keep actual provider values only in ignored `.env` or an approved local secret manager. Request consent is still required for each provider-backed turn. Test with a synthetic document; do not enable request-payload logging.

## Back up before replacing services

Only proceed while the existing stack is reachable and healthy. Use a private directory outside the checkout; it contains credentials and user data. Preserve database content, uploaded RustFS objects and rollback images. Do not run these steps against a production or otherwise unowned data set.

```powershell
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$backup = Join-Path $env:USERPROFILE "documind-backups\$stamp"
New-Item -ItemType Directory -Force -Path $backup | Out-Null
Copy-Item .env, compose.yaml -Destination $backup
docker compose exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > (Join-Path $backup 'postgres.dump')
if ($LASTEXITCODE -ne 0) { throw 'Database backup failed; do not replace the stack.' }
docker image tag documind-api:local "documind-rollback:api-$stamp"
docker image tag documind-frontend:local "documind-rollback:frontend-$stamp"
docker image inspect "documind-rollback:api-$stamp" "documind-rollback:frontend-$stamp" --format '{{.RepoTags}}'
```

Also create and verify an object-store backup of the RustFS data volume with the approved S3-compatible backup procedure for this installation. Preserve every named volume (including Postgres, RustFS, Qdrant, Redis and model cache); Qdrant can be rebuilt only from verified indexed source data. Confirm archive sizes and database dump integrity, and restrict backup ACLs. Do not commit backups.

After backups and rollback tags exist, build and start with `docker compose up -d --build --wait`. Verify all service health, `docker compose ps`, `/health/ready`, a login with an existing account, and known document and conversation counts before accepting the rollout. Check container labels and image IDs to confirm the active main Compose project and intended source revision. This repo's Phase 9 report records deployment blocked until Docker Desktop responds.

## Rollback

Keep the rollback image tags and volumes. Create a temporary Compose override outside the repository that sets `api` and `worker` to `documind-rollback:api-<timestamp>` and `frontend` to `documind-rollback:frontend-<timestamp>`, then recreate only those services:

```powershell
docker compose -f compose.yaml -f $rollbackOverride up -d --no-build api worker frontend
docker compose ps -a
```

Do not downgrade over a newer database schema without checking Alembic revisions and documented reversibility. If the schema has advanced, restore `postgres.dump` to a separate database and validate before switching. Recheck login, document metadata and conversation history. Never use `docker compose down -v`, `docker volume rm`, or prune volumes.

Only clean up a test container or network after confirming its Compose project labels, that it is not attached to the main application, and that it has no persistent data. Keep all production/application volumes.

## Playwright

Use a disposable Compose project/database for workflows that register or delete records. From `frontend` run `npm ci`, `npx playwright install chromium`, and `npx playwright test`. Set `DOCUMIND_WEB_URL` to the test frontend and `DOCUMIND_BROWSER_CHANNEL=msedge` when using an installed Edge browser. The Phase 8 `phase-eight.spec.ts` contains provider-independent historical Local Search cases; genuine live reasoning requires a valid provider and remains a separate acceptance gate.

## Production boundary

This loopback Compose stack is a local candidate, not a hardened internet deployment. Before production exposure, configure HTTPS, least-privilege service identities and network policies, shared abuse controls, parser isolation, tested database/object backups and restores, secret rotation and an approved provider data policy. See [security review](SECURITY_AUDIT.md).
