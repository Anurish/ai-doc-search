# DocuMind AI

Run your own document workspace. Upload a PDF, Word document, Excel workbook, CSV, or PowerPoint presentation and ask questions with citations from your files.

## Install and run locally

Install Git and Docker Desktop, then start Docker Desktop. On Linux, Docker Engine with the Compose v2 plugin also works. The first build needs internet access to download images and dependencies.

**1. Clone the repo and create a local configuration.**

```sh
git clone https://github.com/Anurish/ai-doc-search.git
cd ai-doc-search
```

On Windows PowerShell:

```powershell
Copy-Item .env.example .env
```

On macOS or Linux:

```sh
cp .env.example .env
```

Open `.env` in a text editor and replace the credential placeholders. Use a random value of at least 32 bytes for `JWT_SECRET`. Leave `GEMINI_API_KEY` blank to keep document processing local.

**2. Start the app.**

```sh
docker compose up -d --build --wait
```

Docker Compose starts the frontend, API, ingestion worker, and storage services. It also runs the database migrations automatically. The `migrate` container exits with code 0 when it finishes.

**3. Open the app and upload a document.**

Open [http://localhost:3000](http://localhost:3000), create an account, and create an organization and workspace. Upload a document from **Documents**. When processing finishes, open **AI Assistant** and ask a question.

## Where your documents live

Uploads, extracted text, accounts, and chat history are kept in Docker volumes on the computer running the app. These volumes belong to that installation. Other people cloning the repository get their own empty workspace.

With `GEMINI_API_KEY` blank, chat uses local keyword search and extracts answers from matching passages. Configuring Gemini enables embeddings and answer generation and sends document text and queries to Google. Existing documents need to be reprocessed to gain embeddings.

## Everyday commands

| Task | Command |
| --- | --- |
| Stop the app and keep its data | `docker compose stop` |
| Start it again | `docker compose up -d --wait` |
| Update after pulling changes | `docker compose up -d --build --wait` |
| Check container status | `docker compose ps -a` |
| Read app logs | `docker compose logs --tail 100 api frontend worker migrate` |

Keep the same project folder and `.env` when restarting. Adding `--volumes` to `docker compose down` permanently deletes the databases and uploaded files.

## Troubleshooting

- **Docker is unavailable.** Start Docker Desktop and run `docker compose version` to confirm Compose is installed.
- **A port is already in use.** Stop the other local service using that port and run the startup command again.
- **The app is open but documents are still processing.** Check `docker compose logs --tail 100 worker`.
- **The UI cannot reach the backend.** Check the [API readiness endpoint](http://localhost:8000/health/ready) and review the API logs.

## Developer reference

- API reference at [http://localhost:8000/docs](http://localhost:8000/docs).
- [Frontend development](frontend/README.md) for running Next.js outside Docker.
- [Security audit](SECURITY_AUDIT.md) for production readiness and remaining risks. The supplied Compose configuration is for local use.
