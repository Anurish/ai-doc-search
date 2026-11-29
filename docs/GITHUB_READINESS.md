# GitHub readiness

| Item | Status | Evidence |
| --- | --- | --- |
| Quick start and privacy notes | PASS | Root README and deployment guide cover three modes, Windows install and outbound data. |
| Contributor and security contacts | PASS | CONTRIBUTING.md and SECURITY.md describe local checks and responsible disclosure. |
| Synthetic example data | PASS | examples/research-fixtures.json contains invented documents and evaluation queries. |
| CI definition | PASS | .github/workflows/ci.yml builds the frontend and runs the backend suite with Compose. |
| CI on GitHub | NOT VERIFIED | This work was kept local. Run CI after reviewing and publishing changes. |
| Project license | NOT APPLICABLE | License choice is pending owner confirmation. |
| Private paths and Git history | PASS | Targeted file and pattern checks cover repository refs visible locally. The historical audit is preserved. A full secret history audit is still appropriate before a wider release. |
| Docker dependency constraints | PASS | requirements-docker.lock pins the tested Linux Python dependency set, including optional extras. The frontend uses package-lock.json. Cross-platform native Python builds and OS base image reproducibility are unverified. |
| Synthetic screenshot | PASS | [Basic Search screenshot](screenshots/basic-search.png) captured the running app with synthetic data in an isolated browser session. |
| Hosted production readiness | FAIL | Deployment, abuse handling, backup restoration and isolation controls require additional work. |
