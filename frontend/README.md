# DocuMind frontend

For the complete application, follow the [root installation guide](../README.md). It starts the frontend and backend together.

## Run the frontend for development

Set up the root `.env` as described in the installation guide. From the repository root, start the API and ingestion worker with their dependencies:

```sh
docker compose up -d --build --wait api worker
```

If the Docker frontend is already running, stop it with `docker compose stop frontend` to free port 3000. Then run the Next.js development server from the repository root with Node.js 22 and npm installed:

```sh
npm --prefix frontend ci
npm --prefix frontend run dev
```

Open [http://localhost:3000](http://localhost:3000). The frontend uses the local API on port 8000 by default. For a different API URL, copy `.env.local.example` to `.env.local` inside `frontend` and edit `NEXT_PUBLIC_API_BASE_URL`.

Run ESLint with `npm --prefix frontend run lint`.
