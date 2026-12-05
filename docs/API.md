# DocuMind API

See /docs on the running FastAPI service for schemas and the full route inventory.

- /health/live and /health/ready report API liveness and database readiness.
- /auth serves registration, login, browser sessions, logout and the current user profile.
- Organization and workspace routes manage authorized memberships and documents. Document routes keep upload, download, deletion, extraction inspection, chunk inspection and local vector indexing available.
- Conversation routes support creation, listing and message history. New requests to the chat endpoint return HTTP 503 during the rebuild and leave history untouched.
- Workflow routes expose existing runs for authorized owners. /research/status reports local embedding availability and disables cloud research.

## Local document retrieval

Send a POST to the workspace search endpoint with a query and explicit document_ids. Use strategy hybrid (default), semantic, or keyword. Optional page and section fields narrow both rankings. Results contain stable source and document IDs, source names, page and section metadata, excerpts, and rank and score for the selected strategy. The ranking scores from different strategies have different meanings.

The workspace search/section endpoint reads the source and nearby chunks within the same section. The search/documents endpoint lists completed documents in the explicit scope. A scope with no IDs returns no documents and no passages. Endpoints require current workspace access and ownership of the requested documents.
