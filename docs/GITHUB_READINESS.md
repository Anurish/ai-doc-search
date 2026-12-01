# v0.1.0 Developer Preview release checklist

| Check | Result |
| --- | --- |
| Documentation | README covers clone and setup, provider settings, architecture, screenshots, privacy, and limitations. |
| Docker and dependencies | Compose validated with the template environment. Python direct and optional pins match the Linux container lock. The frontend uses npm ci and the checked-in npm lockfile. An isolated default build using .env.example started the API, worker, and frontend, applied migrations, and passed the API readiness check. Base image tags can move, including the RustFS latest tag. |
| Backend verification | Ruff passed. Full Docker suite on December 2, 2026 passed 168 tests and skipped the opt-in local semantic integration test. Local browser testing exercised Qdrant separately. The test run emitted JWT key-length warnings from its local test configuration. |
| Browser verification | Synthetic CSV and PDF upload, Qdrant queries, persisted consent, model tool selection, validation, and the partial-answer UI were exercised. The approved turn used four Groq calls and 3,749 tokens. Corrective searches in that turn did not add evidence. |
| Repository audit | Reviewed three locally reachable commits, 189 historical path/blob pairs, and publishable working files for common provider tokens, private keys, credentials, personal email patterns, and private or generated paths. Reviewed the historical synthetic screenshot and fictional policy PDF. No real credential or personal upload was identified by these checks. Ignored local configuration remains outside Git. |
| Retained artifacts | Keep the npm and Python locks, synthetic screenshots and fixtures, and the evaluation logs linked by the evaluation report. Browser profiles, caches, local documents, model weights, and service volumes do not belong in the release. |
| Proprietary status | All rights in the original DocuMind source code are reserved. Third-party licenses and GitHub's terms continue to apply. |
| Visibility | The existing public GitHub repository is the destination. The release commit, tag, and publication require explicit owner approval. |
| GitHub CI | Workflow exists and corresponding local checks passed. The GitHub run for the release commit starts after publication. |
| Production | Local developer preview. Full-answer reliability, hosted security controls, and broader browser coverage need more verification. |

The existing `origin` points to `Anurish/ai-doc-search`. At verification, its `main` pointed to `b1eb161` and it had no `v0.1.0` tag. Review the whole staged diff before committing. Obtain explicit owner approval before committing, tagging, pushing, or publishing the GitHub pre-release.

~~~sh
git switch main
git fetch origin --prune --tags
git status --short --branch
git rev-list --left-right --count origin/main...HEAD

git add -A -- . ':(exclude)LICENSE.md'
git diff --cached --check
git diff --cached --stat
git diff --cached --name-status
git diff --cached
git commit -m "Prepare DocuMind v0.1.0 Developer Preview"
git tag -a v0.1.0 -m "DocuMind v0.1.0 Developer Preview"

# Run commit, tag, and push only after explicit owner approval.
git push --atomic origin main refs/tags/v0.1.0
~~~

Before staging, confirm the branch comparison shows `0 0` for the prepared working-tree state. Stop if the remote has diverged, the tag already exists, or the staged paths contain private files. After pushing, check the GitHub Actions run and use the annotated tag to draft a GitHub release marked **pre-release**.
