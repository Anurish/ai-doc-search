# DocuMind API

See /docs on the running FastAPI service for schemas and the full route inventory.

- /health/live and /health/ready report API liveness and database readiness.
- /auth serves registration, login, browser sessions, logout and the current user profile.
- Organization and workspace routes manage authorized memberships and documents. Document routes keep upload, download, deletion, extraction inspection, chunk inspection and local vector indexing available.
- Conversation routes support creation, listing and message history. New requests to the chat endpoint return HTTP 503 during the rebuild and leave history untouched.
- Workflow routes expose existing runs for authorized owners. /research/status reports local embedding availability and disables cloud research.
