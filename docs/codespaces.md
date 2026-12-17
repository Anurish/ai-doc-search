# DocuMind in GitHub Codespaces

Use Codespaces for development, testing, and temporary demonstrations with synthetic accounts and documents. Your laptop can be off while the Codespace is running. Use the existing Compose stack and local BGE retrieval. Cloud research is off by default.

## Create a Codespace

1. Sign in to a personal GitHub account with free Codespaces allowance available. Leave billing upgrades and paid Codespaces usage disabled. Open the [Codespace creation page for `main`](https://codespaces.new/Anurish/ai-doc-search/tree/main).
2. Select branch **main**, configuration **DocuMind V3**, and the **2-core, 8 GB RAM, 32 GB disk** machine (`basicLinux32gb`). Choose **Create codespace**. An existing Codespace for this repository can be reused after pulling the latest `main` and rebuilding its development container to pick up the configuration.
3. On first start, the development container installs Docker with Compose, then builds and starts the application. The first upload downloads the BGE model into a shared Docker volume. Wait for processing to complete and use small synthetic files.
4. From the browser editor, open **Ports**, find **DocuMind** on port **3000**, and select **Open in Browser**. Use the HTTPS address shown in the panel.

## Commands

Run these in the Codespace terminal from the repository root.

```bash
# Start or resume with the existing images and volumes
bash .devcontainer/documind.sh up

# Inspect container health and print the forwarded application origin
bash .devcontainer/documind.sh ps --all
bash .devcontainer/documind.sh url

# Stop only the application
bash .devcontainer/documind.sh stop

# Restart the application, reusing images and volumes
bash .devcontainer/documind.sh stop && bash .devcontainer/documind.sh up

# Rebuild after changing application code or Dockerfiles
bash .devcontainer/documind.sh build api frontend && bash .devcontainer/documind.sh up
```

To stop compute usage, stop the **Codespace** from [Your codespaces](https://github.com/codespaces) or use **Codespaces: Stop Current Codespace**. Stopping the application alone leaves the Codespace running. Reopen the same Codespace to resume. [GitHub Codespaces lifecycle](https://docs.github.com/en/codespaces/about-codespaces/understanding-the-codespace-lifecycle)

## HTTPS and temporary sharing

The application origin is `https://${CODESPACE_NAME}-3000.${GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN}`, normally `https://<codespace-name>-3000.app.github.dev`. GitHub terminates HTTPS. The Codespaces-only gateway serves Next.js and forwards `/api/` and the Google callback to FastAPI on the internal Docker network. FastAPI accepts the exact forwarded browser origin and issues Secure, HttpOnly cookies. PostgreSQL, Redis, Qdrant, RustFS, and the FastAPI listener have no host port mappings in this profile.

Port 3000 starts **Private**. For a temporary demo, right-click **3000** in **Ports**, choose **Port Visibility → Public**, and share its HTTPS URL. A public port removes GitHub’s access gate, so anyone can reach DocuMind’s login and registration pages. Use synthetic data and switch back to **Private** after the demo. Public visibility can be restricted by policy and can reset on restart. [GitHub port forwarding](https://docs.github.com/en/codespaces/developing-in-a-codespace/forwarding-ports-in-your-codespace) · [Codespaces security](https://docs.github.com/en/codespaces/reference/security-in-github-codespaces)

## Authentication

The base demo requires **no Codespaces Secrets**. The setup generates random PostgreSQL, Redis, Qdrant, RustFS, and signing credentials in the ignored `.env.codespaces` inside the Codespace. The file is needed by the same volumes on subsequent starts. The setup uses a fresh Compose project and never imports the laptop’s configuration or data.

Add the following under **GitHub Settings → Codespaces → Secrets**, and grant each secret access to `Anurish/ai-doc-search`. Stop and reopen the Codespace after changing secrets. Keep the values out of scripts and Git. [GitHub Codespaces Secrets](https://docs.github.com/en/codespaces/managing-your-codespaces/managing-your-account-specific-secrets-for-github-codespaces)

| Optional integration | Secrets |
| --- | --- |
| Google Sign-In | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` |
| Gmail verification and recovery | `SMTP_USERNAME` (full Gmail address), `SMTP_PASSWORD` (Google app password) |
| Cloud research using an eligible free provider | `GROQ_API_KEY` or `GEMINI_API_KEY`, plus `RESEARCH_CLOUD_ENABLED=true` if you choose to enable it |

The application still requires provider-specific approval for each cloud request. Leave cloud research off if you want no provider account, quota, or billing dependency. The Codespaces profile disables paid provider routing and leaves the existing provider integrations available in the base application. For durable optional semantic memory, set `RESEARCH_SEMANTIC_MEMORY_ENABLED=true` in the Codespace environment before starting. Conversational history and graph data already use PostgreSQL.

### Google Sign-In

1. Get the exact origin with `bash .devcontainer/documind.sh url`. For the exact callback, run `printf '%s/auth/google/callback\n' "$(bash .devcontainer/documind.sh url)"`.
2. In **Google Auth Platform → Clients**, create or edit a **Web application** client. Under **Authorized redirect URIs**, add the exact HTTPS callback, for example `https://<codespace-name>-3000.app.github.dev/auth/google/callback`. Leave any existing localhost callback in place. This server-side flow does not require an **Authorized JavaScript origin**. If you configure one, use the exact HTTPS origin without a path.
3. Configure the Google consent screen and add your demo Google account to **Audience → Test users** if the external app uses testing mode. Save the client values in the two Codespaces Secrets and reopen the Codespace.
4. Open DocuMind from the forwarded HTTPS URL. For a private port, stay signed into GitHub in that browser so it can reach the callback. Repeat the redirect-URI setup when a new Codespace changes the hostname. [Google web server OAuth](https://developers.google.com/identity/protocols/oauth2/web-server) · [Google Auth Platform setup](https://support.google.com/cloud/answer/15544987)

### Gmail SMTP

With both SMTP secrets present, the profile uses Gmail on port 587 with STARTTLS and sends mail from `SMTP_USERNAME`. Google requires 2-Step Verification and an account eligible for app passwords. Verification and password-reset links use the same forwarded HTTPS origin. Open verification links in the browser that started registration. On a private port, the recipient also needs access to the Codespace’s forwarded port. With no SMTP secrets, registration and password sign-in work immediately, and email verification and recovery are unavailable. [Gmail SMTP settings](https://support.google.com/mail/answer/7104828) · [Google app passwords](https://support.google.com/accounts/answer/185833)

## Data and free usage

The dedicated `documind-codespaces` Compose project keeps PostgreSQL data, Redis state, Qdrant indexes, RustFS originals, and the model cache in named volumes on the Codespace’s Docker daemon. Normal stops and starts reuse the same images and volumes. The initial build shares one API image across migration, API, and worker. Container logs are capped, and the model is downloaded once into the shared cache.

Deleting the Codespace, including automatic deletion after the configured retention period, removes its data and container storage. A full development-container rebuild can also discard the Docker data. Save permitted files before either action. Keep private documents and backups out of this demo environment and Git. [Codespaces lifecycle](https://docs.github.com/en/codespaces/about-codespaces/understanding-the-codespace-lifecycle)

GitHub Free personal accounts include **120 core-hours** and **15 GB-month** of Codespaces storage each month. The 2-core machine uses two core-hours per hour, so the compute allowance is about 60 running hours. Storage accrues while stopped. The 32 GB machine disk is capacity, and the 15 GB-month figure is a usage allowance. Monitor GitHub’s usage dashboard and run `docker system df` in the Codespace to inspect Docker storage. Without a payment method, GitHub blocks additional usage when either allowance is exhausted. [Included usage](https://docs.github.com/en/billing/reference/product-usage-included) · [Codespaces billing](https://docs.github.com/en/billing/concepts/product-billing/github-codespaces)

## Verify the Codespace

1. Open the forwarded HTTPS address and sign in with a synthetic account. Check `/api/health/ready` at the same origin. If sharing the app, confirm access in a private browser window after making port 3000 public.
2. Create a workspace and upload a text file containing `Employees must return their loan equipment within 14 calendar days of leaving the project.` Wait for completed ingestion. Select the file and ask **What is the equipment return deadline?** in Basic Search. Confirm the result cites the file.
3. Stop and reopen the same Codespace. Confirm the account, indexed file and conversation are still present. With optional credentials configured, test Google sign-in and check that one verification and one password-reset email arrive with links to the forwarded hostname.

The **Codespaces compatibility** GitHub Actions workflow runs the Compose stack with synthetic data on an Ubuntu runner. It checks internal routing, secure cookies, the OAuth redirect URL, ingestion, a cited hybrid retrieval turn, and Compose restart persistence. GitHub’s forwarded public URL, Codespace lifecycle, and live Google and Gmail behavior require testing in an actual Codespace.
