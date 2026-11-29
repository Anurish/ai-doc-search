# DocuMind AI

DocuMind AI is a multi-tenant document intelligence platform. Development is
being built incrementally; The repository currently contains the Phase 1 infrastructure foundation and the
Phase 2 FastAPI/PostgreSQL foundation.

## Phase 1: local infrastructure

Docker Compose starts the local dependencies used by later phases:

| Service | Local endpoint | Purpose |
| --- | --- | --- |
| PostgreSQL 16 | `localhost:5433` | Application source of truth |
| Redis | `localhost:6379` | Queue and cache infrastructure |
| Qdrant | `http://localhost:6333` (gRPC `6334`) | Vector storage |
| RustFS | `http://localhost:9000` (console `9001`) | S3-compatible object storage |

Published ports are bound to loopback and persistent data is stored in named
Docker volumes. The supplied credentials are placeholders for local
development, not production secrets.

### Requirements

- Docker Engine with Docker Compose v2 (`docker compose`)

### Start

From the repository root, copy `.env.example` to `.env`, replace each
`change-this-...` value with a unique local value, and run:

```powershell
Copy-Item .env.example .env
docker compose config
docker compose up -d
docker compose ps
```

`docker compose config` should render all four services without missing-variable
errors. After startup, `docker compose ps` should show the services running;
PostgreSQL and Redis also report health checks. RustFS's console is available at
`http://localhost:9001` using the local credentials in `.env`.

Stop the services while retaining local data with:

```powershell
docker compose down
```

To delete the local databases, vectors, and objects as well, run
`docker compose down --volumes`. This permanently removes the named volumes.

## Phase 2: FastAPI and PostgreSQL

Create the environment and install the application dependencies:

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install -e .
.venv\Scripts\python.exe -m pip install pytest pytest-asyncio httpx ruff
```

Start the API:

```powershell
.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Verify `http://127.0.0.1:8000/health/live` and
`http://127.0.0.1:8000/health/ready`.

Run migrations and checks:

```powershell
.venv\Scripts\alembic.exe current
.venv\Scripts\python.exe -m pytest
.venv\Scripts\ruff.exe check app tests
```

## Phase 3: authentication and tenancy

Phase 3 adds registration, login, JWT access tokens, organizations, organization
roles, workspaces, and workspace membership records. It also includes an Alembic
migration for the identity and tenant schema.

Apply migrations and run the tests:

```powershell
.venv\Scripts\alembic.exe upgrade head
.venv\Scripts\python.exe -m pytest
.venv\Scripts\ruff.exe check app tests
```

## Phase 13: containerized deployment

The Compose stack includes an API container, a document-ingestion worker, and
an Alembic migration release service:

```powershell
docker compose config
docker compose build api worker migrate
docker compose up -d postgres redis qdrant rustfs migrate
docker compose up -d api worker
docker compose ps
```

Verify:

- `http://127.0.0.1:8000/health/live`
- `http://127.0.0.1:8000/health/ready`

Run a PostgreSQL backup with:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\backup.ps1
```

Restore guidance: stop API and worker consumers, restore the database dump with
`psql`, and restore the RustFS, Qdrant, and Redis volumes with the same backup
window. Managed production deployments should use provider-native snapshots,
TLS-terminating ingress, managed secrets, and persistent telemetry storage.

## Next.js frontend

The frontend provides authentication, organization/workspace selection,
document upload/download/delete, and evidence-aware chat screens.

Run it with Docker:

```powershell
docker compose up -d frontend
```

Or run it directly for development:

```powershell
Copy-Item frontend\.env.local.example frontend\.env.local
npm --prefix frontend install
npm --prefix frontend run dev
```

Open `http://127.0.0.1:3000`.

## Current scope

The Phase 2 foundation is a local FastAPI application with async SQLAlchemy,
Alembic migration support, liveness/readiness routes, and PostgreSQL health
checking. It does not add application schemas, authentication, or tenant APIs.
Do not expose this development configuration directly to the internet;
production deployment requires managed secrets, network policy, TLS, backups,
and deployment-specific hardening.
