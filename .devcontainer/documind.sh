#!/usr/bin/env bash
set -euo pipefail

if [[ ${CODESPACES:-} != true ]]; then
    echo 'Run this command inside GitHub Codespaces. Use compose.yaml directly for localhost.' >&2
    exit 1
fi

cd "$(dirname "${BASH_SOURCE[0]}")/.."
name=${CODESPACE_NAME:?Missing CODESPACE_NAME}
domain=${GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN:?Missing Codespaces forwarding domain}
if [[ ! $name =~ ^[a-z0-9][a-z0-9-]*$ || ! $domain =~ ^[a-z0-9-]+(\.[a-z0-9-]+)+$ ]]; then
    echo 'Invalid Codespaces forwarding hostname.' >&2
    exit 1
fi
export AUTH_WEB_ORIGIN="https://${name}-3000.${domain}"
export CORS_ORIGINS="$AUTH_WEB_ORIGIN"
export GOOGLE_REDIRECT_URI="$AUTH_WEB_ORIGIN/auth/google/callback"

if [[ ${1:-up} == url ]]; then
    printf '%s\n' "$AUTH_WEB_ORIGIN"
    exit
fi

# This file belongs to the Codespace's fresh volumes. Never import the local .env.
env_file=.env.codespaces
(
    umask 077
    flock 9
    if [[ ! -f $env_file ]]; then
        temp_file=$(mktemp "${env_file}.XXXXXX")
        {
            printf 'POSTGRES_DB=documind\nPOSTGRES_USER=documind\n'
            for key in POSTGRES_PASSWORD REDIS_PASSWORD QDRANT_API_KEY RUSTFS_ACCESS_KEY RUSTFS_SECRET_KEY JWT_SECRET; do
                value=$(openssl rand -hex 32)
                printf '%s=%s\n' "$key" "$value"
            done
        } > "$temp_file"
        mv -- "$temp_file" "$env_file"
    fi
) 9>"${env_file}.lock"

if [[ -n ${SMTP_USERNAME:-} && -n ${SMTP_PASSWORD:-} ]]; then
    export SMTP_HOST=smtp.gmail.com SMTP_PORT=587 SMTP_SECURITY=starttls
    export SMTP_FROM="DocuMind <${SMTP_USERNAME}>"
elif [[ -n ${SMTP_USERNAME:-}${SMTP_PASSWORD:-} ]]; then
    echo 'Set both SMTP_USERNAME and SMTP_PASSWORD in Codespaces Secrets.' >&2
    exit 1
fi
if [[ -n ${GOOGLE_CLIENT_ID:-} && -z ${GOOGLE_CLIENT_SECRET:-} ||
      -z ${GOOGLE_CLIENT_ID:-} && -n ${GOOGLE_CLIENT_SECRET:-} ]]; then
    echo 'Set both GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in Codespaces Secrets.' >&2
    exit 1
fi

compose=(docker compose --project-name documind-codespaces --env-file "$env_file"
         -f compose.yaml -f .devcontainer/compose.codespaces.yaml)

if [[ ${1:-up} == up ]]; then
    if ! docker image inspect documind-api:codespaces >/dev/null 2>&1 ||
       ! docker image inspect documind-frontend:codespaces >/dev/null 2>&1; then
        "${compose[@]}" build api frontend
    fi
    "${compose[@]}" up -d --no-build --wait --wait-timeout 180
    printf 'DocuMind: %s\n' "$AUTH_WEB_ORIGIN"
else
    exec "${compose[@]}" "$@"
fi
