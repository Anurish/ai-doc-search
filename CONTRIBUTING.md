# Contributing

Use the [installation guide](README.md) to start the local demo. Use synthetic documents and a separate Compose project for integration tests. Keep credentials, model caches, uploaded documents and generated files outside Git.

Run Ruff and pytest for backend changes. Use `npm --prefix frontend run lint`, `npx tsc --project frontend/tsconfig.json --noEmit`, and the frontend Docker build for UI changes. Cloud tests should mock the gateway by default. Use the evaluation fixtures for manual tests involving Gemini.
