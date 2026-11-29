# AI Docu Search security audit

**Verdict — Not Ready for confidential customer documents.** The main release blockers are single-process abuse controls, absence of malware scanning and parser isolation, and unverified production infrastructure and provider controls. Browser session revocation was implemented after approval.

## Architecture and scope

The application uses Next.js 16.4.6, React 19.3.0 and TypeScript on Node 22. A Python 3.12 FastAPI API uses Pydantic request models, SQLAlchemy async sessions, asyncpg and PostgreSQL 16. Alembic owns schema changes. Redis backs the ingestion queue, RustFS stores blobs, and Qdrant stores embedding vectors. The worker parses uploaded documents and builds embeddings. LangGraph supports workflows. Gemini is optional. Docker Compose wires local services and publishes host ports on loopback.

Registration stores normalized email and Argon2id password hashes. Originally, browser login used an HS256 JWT stored in localStorage. The approved browser flow starts an opaque Redis-backed session via POST /auth/session. The browser receives a host-only HttpOnly SameSite=Lax cookie, and production additionally sets Secure and uses the __Host- prefix. Redis stores a SHA-256-derived key, the user ID and a fixed TTL. Reauthentication replaces the supplied session, and POST /auth/logout deletes the stored session before expiring the cookie. The browser removes the legacy localStorage entry and loads its user state from /auth/me. Existing API clients can still issue short-lived bearer JWTs through POST /auth/login and send the Authorization header.

Protected business routers require authentication by default. Requests load the active user from the database and check organization membership and workspace membership where applicable. Documents are shared within an authorized workspace. Conversations and workflows additionally check their owner. Browser session creation, logout and authenticated mutations require an exact trusted Origin. The password reset, email verification and refresh-token flows are absent.

## Findings and fixes

| Severity | Finding and affected source | Root cause and status |
| --- | --- | --- |
| High | Vulnerable Python dependencies, pyproject.toml | The initial scan reported 133 entries across PyJWT, pypdf, python-multipart and the pytest development dependency, including duplicated advisory IDs. See the verified package versions and residual advisories below. |
| High | Browser credential exposure and ineffective server-side logout, frontend/src/lib/auth.tsx:36 and app/core/sessions.py:53 | The former browser flow used JavaScript-readable localStorage, and logout removed only the local copy. The approved fix is an HttpOnly Redis-backed browser session with fixed expiration, reauthentication rotation, and server-side logout. Legacy bearer API credentials still expire naturally. |
| High | Distributed credential stuffing and resource exhaustion, app/core/middleware.py:19, app/api/routes/auth.py:50 | The original limiter tracked only a process-local per-IP window with unbounded stale client entries. The window is now bounded and pruned, and login is progressively delayed after five attempts. It retains the 20-request cap and avoids locking accounts by email. A shared limit and edge protections remain required. |
| High | Parser resource exhaustion and hostile content, app/api/routes/documents.py:85 and app/ingestion/validation.py:14 | Uploads formerly checked extensions and a read limit only. New checks screen PDF structure, CSV encoding and Office package entries, and reject excessive declared expansion. Malware scanning, full structural verification and sandboxed parser resource controls remain open. |
| High | Production transport and database isolation, compose.yaml and app/core/database.py:16 | The supplied stack is local HTTP and uses the same database credentials for the app and migrations. Production TLS, ingress trust, per-service identities, restrictions and network isolation are unverified. |
| Medium | Weak JWT defaults and missing expiry requirement, app/core/config.py:22, :51 and app/core/security.py:41 | Removed the built-in signing fallback, required signed tokens to contain expiration and subject claims, bounded token lifetime, and required explicit HTTPS CORS origins and a signing key of at least 32 bytes in production mode. Key entropy and rotation remain operational requirements. |
| Medium | Sensitive auth inputs in validation responses and cacheable credential responses, app/main.py:40 and app/core/middleware.py:53 | Default validation errors could include rejected input, particularly nested malformed or invalid credential fields. Auth validation returns a generic 422 and auth responses use no-store. SQLAlchemy exception output now hides bound parameters. Proxy, APM and provider log behavior remain unverified. |
| Medium | Registration race and account enumeration, app/api/routes/auth.py:24, :50 | The existence precheck raced database insertion and missing logins skipped Argon2. Registration now uses the unique constraint atomically and commits the user and audit record together. Login performs a hash check for missing accounts and offloads Argon2 from the event loop. Registration still reveals account existence through its 409 status. |
| Medium | User-controlled filename and MIME metadata, app/api/routes/documents.py:94, :229 | The API accepted the multipart MIME type and interpolated filenames into Content-Disposition. Upload metadata now derives from the extension, invalid filename characters and lengths are rejected, and downloads use encoded attachment names, octet-stream and private no-store. |
| Medium | Workspace member permissions, app/api/routes/documents.py:52, :242 and app/api/routes/platform.py:76 | Workspace membership permits deleting shared documents and reading workspace audit records. Cross-workspace access is scoped, but per-role entitlement for these operations remains to be decided and tested. |
| Medium | Confidential content and prompt injection, app/rag/providers.py:281 and app/ingestion/service.py:173 | Documents are untrusted model evidence and can influence generated text. Retrieval is tenant-scoped, but adversarial assistant output and third-party retention controls are unverified. Replaced raw processing exceptions in worker logs and job state with generic messages and exception class names. External telemetry and legacy job rows require separate review. |
| Low | Login form feedback and password manager support, frontend/src/app/login/page.tsx:48 | Added password-manager annotations, an announced error message, and a synchronous guard against duplicate submissions. The password input remains masked and has no visibility control. |

No Critical issue was confirmed in the reviewed source. This audit does not establish OWASP compliance.

## Security verification matrix

| Check | Status | Evidence |
| --- | --- | --- |
| Protected routes enforce backend authentication and active user status | PASS | app/api/dependencies.py:13 and dependencies on registered business handlers in app/api/routes. |
| Deny anonymous access to protected profiles and workspace resources | PASS | Central cookie/bearer dependency at the protected router boundary and tenant-specific access helpers. Profile rejection has dedicated regression coverage. |
| Password hashing and storage | PASS | Argon2id via argon2-cffi defaults, app/core/security.py:12. The User stores password_hash. Unusable stored hashes fail authentication. |
| Plaintext passwords in logs or at rest | NOT VERIFIED | Reviewed auth logging records action and IDs only, and auth errors redact input. End-to-end logging and telemetry require verification. |
| Encrypted transport, reverse proxy, database and inter-service TLS | NOT VERIFIED | Local Compose uses loopback HTTP and private Docker networking. No production proxy or TLS deployment was supplied. |
| JWT signing, required expiration and subject | PASS | HS256 allowlist and claim checks in app/core/security.py:41. Missing and expired claims have regression coverage. |
| Session fixation | PASS | Browser login generates a new random token and revokes the previous cookie session. Legacy bearer login signs a freshly generated response after password verification. |
| Browser session lifetime, server logout, cookie security | PASS | app/core/sessions.py sets HttpOnly and SameSite=Lax, with Secure and the __Host- prefix in production. Redis expires and revokes browser sessions server-side. Browser deployment behavior is listed separately. |
| Bearer API credential revocation | FAIL | Legacy stateless bearer credentials remain valid until expiration. The browser UI now uses the revocable cookie flow. |
| Refresh rotation and reset/verification token lifecycle | NOT APPLICABLE | Features absent. |
| Rate limit and progressive delay | PASS | Per-source request window and progressive delay. Existing suite checks the 429 response. |
| Multi-worker brute force and credential stuffing | FAIL | State resides in a single process and has no fleet-wide enforcement. |
| Account lockout denial of service | PASS | No per-account lockout. Shared-network users can still share a source budget. |
| Login account enumeration | PASS | Same error body/status and dummy hash work. Precise timing equivalence remains unverified. |
| Registration account enumeration | FAIL | 409 versus 201 is distinguishable under the existing registration contract. |
| Input rejection and auth response redaction | PASS | app/api/schemas.py and app/main.py:40. Length, empty and malformed credential tests cover generic responses. |
| SQL and vector query injection | PASS | Reviewed identity and document filters use ORM bind parameters. Qdrant receives structured filter predicates and scoped values. |
| Mass assignment | PASS | Reviewed writes construct explicit ORM fields from typed models. |
| Open redirects | PASS | Reviewed login flow redirects to the fixed app route. |
| CSRF protection | PASS | Cookie login, logout and authenticated mutations require an exact configured Origin. SameSite=Lax is an additional browser control. Explicit bearer clients supply their own credential. |
| XSS across all rendered content and CSP | NOT VERIFIED | React escapes ordinary text. End-to-end DOM review, CSP, and rendering of all document-derived output require verification. |
| Production CORS | PASS | Production configuration rejects wildcard and non-HTTPS origins. Runtime ingress behavior requires separate verification. |
| HTTP security headers | PASS | API adds no-sniff, denial of framing, referrer and permissions policies, plus HSTS on HTTPS. Frontend header coverage and early/error responses are incomplete. |
| Complete error and stack trace redaction | NOT VERIFIED | Auth validation and document-processing diagnostics redact raw data. Other error paths and production error telemetry are unverified. |
| Unique email and concurrent registration | PASS | Unique ORM column/migration and atomic database conflict handling. |
| Database least privilege | FAIL | Local Compose uses one database identity for application and migrations. |
| Secret placeholders, required startup variables and Git exclusions | PASS | .env.example uses placeholders, application signing key is required, and the root gitignore excludes private env files. |
| Previously committed secrets and build artifact exposure | NOT VERIFIED | This checkout had no Git metadata. A filename-only scan for selected common credential formats returned no matches in included source. Historical rotations and full bundle verification require separate evidence. Docker ignores environment files and accepts only the public API URL as a frontend build argument. |
| Document upload, list, download, delete, index and search workspace authorization | PASS | app/api/routes/documents.py:52 and route-specific tenant predicates. Ownership is workspace-based. |
| Document update route | NOT APPLICABLE | No corresponding public update route in the reviewed router. |
| Per-role workspace authorization | FAIL | Membership alone authorizes reviewed sensitive workspace operations. |
| Vector and metadata tenant filtering | PASS | app/retrieval/qdrant.py:104 and server-side workspace access checks. |
| Conversation and workflow ownership | PASS | app/api/routes/conversations.py:213 and app/api/routes/workflows.py:96. |
| Cross-tenant AI output under adversarial retrieval and against all deployed integrations | NOT VERIFIED | Query scoping exists. End-to-end deployed-provider checks are pending. |
| Object store public access | NOT VERIFIED | API fetches objects with server credentials. Deployed RustFS effective policies and external exposure are unverified. |
| Filename traversal and response header handling | PASS | Path normalization, generated key prefix, filename validation and encoded attachment downloads. |
| File extension and read limits | PASS | Allowed extension list, nonempty content and bounded read. Reverse-proxy upload body maximum requires verification. |
| Format screening and Office expansion budget | PASS | Upload-time checks cover PDF markers, UTF-8 CSV, and Office ZIP package structure and declared size limits. |
| Malware scanning and sandboxed parsing | FAIL | Input screening and dependency updates do not establish isolation or malware coverage. |
| Prompt injection containment and document log redaction | NOT VERIFIED | Evidence is supplied to model generation, and no end-to-end adversarial or telemetry verification was performed. |
| Architecture and UI maintainability | PASS | Existing backend identity dependency reused, request validation stays centralized, and login layout is preserved. |
| Password manager support and duplicate submission | PASS | Explicit name and autocomplete attributes and synchronous submit guard. |
| Responsive and keyboard/screen-reader behavior | NOT VERIFIED | Source includes an alert role. Browser/device checks were not run. |
| Password visibility toggle | NOT APPLICABLE | Existing form has no toggle. |
| Backend dependency advisory scan | PASS | pip-audit reported no known vulnerabilities after targeted upgrades. The local application package itself is not published to PyPI. |
| Frontend dependency advisory scan | PASS | npm audit reported zero advisories at audit time. |
| Production debug behavior | PASS | FastAPI defaults to debug off. Runtime proxy and deployment config are unverified. |

## Reference standards

Mapped source checks to OWASP ASVS sections V3 (frontend), V5 (file handling), V6 (authentication), V7 (sessions), V8 (authorization), V9 (JWT), V12 (TLS) and V16 (logging). Cross-tenant scoping corresponds to API1, auth to API2, resource bounds to API4, and role checks to API5. These are selected mappings, with unresolved and unverified checks shown above. [ASVS index](https://cheatsheetseries.owasp.org/IndexASVS.html), [OWASP Top 10](https://devguide.owasp.org/en/02-foundations/05-top-ten/), [OWASP API Security Top 10](https://owasp.org/www-project-api-security/), [Authentication Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html), [Session Management Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html)

## Files changed

pyproject.toml, .env.example, compose.yaml, app/api/routes/auth.py, app/api/routes/documents.py, app/api/schemas.py, app/core/config.py, app/core/database.py, app/core/middleware.py, app/core/security.py, app/core/sessions.py, app/api/dependencies.py, app/main.py, app/ingestion/service.py, app/ingestion/worker.py, app/ingestion/validation.py, .dockerignore, frontend/.dockerignore, frontend/Dockerfile, frontend/src/app/login/page.tsx, frontend/src/app/app/page.tsx, frontend/src/app/page.tsx, frontend/src/lib/auth.tsx, frontend/src/lib/api.ts, tests/test_auth_security.py, tests/test_phase4.py, and SECURITY_AUDIT.md. No schema migration was added.

## Production configuration and manual verification

- Set ENVIRONMENT=production, generate a random signing secret of at least 32 bytes, and set CORS_ORIGINS to the precise HTTPS frontend origins. Set NEXT_PUBLIC_API_BASE_URL to the public HTTPS API base URL at build time. The frontend and API must share a site for SameSite cookies, for example app.example.com and api.example.com. Protect Redis and restrict network and identity access to the session store. Configure TLS termination, trusted forwarded headers and private backends. Exercise the deployed HTTPS path and confirm all relevant security headers.
- Use separate least-privilege application and migration roles, private object storage and vector endpoints, secure service transport, managed secrets and tested backup restoration.
- Use two accounts in separate workspaces and verify list, download, delete, search, citation and chat access. Use a pair of users within one workspace to verify role policy after it is defined.
- Verify login and logout in real browsers, including keyboard-only usage, a password manager, and operation across reloads. Confirm that the session survives a reload, the cookie is HttpOnly and Secure in production, logout expires the cookie and revokes the session, and a foreign Origin cannot mutate workspace state.
- Inspect production ingress, application, worker and provider logs using synthetic documents. Confirm approval and retention controls for the optional external AI provider before sending customer content.

## Automated verification

- Full backend suite with the approved session change and patched dependencies passed 108 tests in an isolated Docker stack. The final focused run passed 12 authentication and document tests, including revocation, expiry, Secure and HttpOnly cookie settings, origin enforcement, token signature, format matching, Office expansion limits, and cross-workspace access. These counts overlap. Ruff and the frontend ESLint and TypeScript checks passed.
- npm audit reported zero advisories. npm outdated reported React and React DOM patch updates and newer major versions of some development tools. The frontend lockfile was preserved.
- The baseline Python scan reported 133 entries, including duplicates, across PyJWT, pypdf, python-multipart and pytest. The manifest now pins PyJWT 2.15.0, pypdf 6.21.4, python-multipart 0.0.31, pytest 9.0.3, and pytest-asyncio 1.3.0 for compatibility. pip-audit reported no known vulnerabilities with the patched versions. The local application package was excluded because it is not on PyPI. A fully pinned Python transitive lock, OS package and image scans, and a complete dependency currency review are NOT VERIFIED.
- Tests emitted PyJWT warnings for the existing local JWT key, which is below the production length requirement. The local key was preserved to avoid invalidating existing API credentials.
- The final backend Docker image built successfully. The frontend production image built with the browser session changes, and the final frontend source passed Next.js production compilation after the Unicode compatibility correction. Compose configuration validation passed.
- Browser end-to-end checks against the deployed ingress, legacy bearer revocation, distributed rate limiting and provider isolation remain unverified or open as listed above. The existing local stack was restarted and returned frontend HTTP 200 and API database readiness. The audited builds were verified separately from that stack.

