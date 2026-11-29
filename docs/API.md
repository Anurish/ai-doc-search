# Research API

The local instance exposes interactive OpenAPI documentation at http://localhost:8000/docs.

- `GET /research/status` reports whether local embeddings and cloud research are configured. It does not contact Gemini.
- `POST /organizations/{organization_id}/workspaces/{workspace_id}/conversations/{conversation_id}/chat` accepts a question, optional document IDs and limit, and a mode of `basic`, `semantic`, or `agent`. The default is `basic`. Cloud transmission also requires `allow_cloud: true` for that request.
- `POST /organizations/{organization_id}/workspaces/{workspace_id}/documents/{document_id}/index` re-indexes a completed document from its stored extracted text. Only the uploader can re-index.
- `POST /organizations/{organization_id}/workspaces/{workspace_id}/search` returns evidence from the authenticated uploader's scope. Basic fallback remains available when embeddings are disabled.

Authenticated endpoints support the browser session cookie and existing bearer credentials. Browser mutations require a configured trusted Origin. Chat returns persisted citations and, on the immediate response, the mode, operational steps, and a fallback notice when applicable.
