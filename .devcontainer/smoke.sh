#!/usr/bin/env bash
# Runs only in the disposable GitHub Actions project with synthetic data.
set -euo pipefail
[[ ${GITHUB_ACTIONS:-} == true && ${CODESPACE_NAME:-} == documind-smoke ]]
cd "$(dirname "${BASH_SOURCE[0]}")/.."

origin=$(bash .devcontainer/documind.sh url)
gateway=http://localhost:3000
fixture_dir=$(mktemp -d)
cookies="$fixture_dir/cookies"
headers="$fixture_dir/headers"
touch "$cookies"

api() {
    local path=$1
    shift
    curl --fail-with-body --silent --show-error --max-time 120 --cookie "$cookies" \
        --cookie-jar "$cookies" -H "Origin: $origin" "$@" "$gateway/api$path"
}
json() {
    api "$1" -H 'Content-Type: application/json' --data "$2"
}

curl -fsS --max-time 15 "$gateway/login" | grep -F 'Sign in to DocuMind' >/dev/null
api /health/ready | jq -e '.status == "ready"' >/dev/null
api /auth/options | jq -e '.google and (.email_verification | not)' >/dev/null
auth_url=$(curl -fsS --max-time 15 -D "$headers" --cookie-jar "$cookies" \
    -H 'Origin: http://localhost:3000' -H 'Sec-Fetch-Site: same-origin' \
    -H "X-Forwarded-Host: ${origin#https://}" -H 'X-Forwarded-Proto: https' \
    --data '{}' "$gateway/api/auth/google/start" | jq -er .authorization_url)
grep -Ei '^set-cookie: __Host-documind_google=.*;.*Secure' "$headers" >/dev/null
state=$(python3 - "$auth_url" "$origin" <<'PY'
import sys
from urllib.parse import parse_qs, urlsplit

url = urlsplit(sys.argv[1])
params = parse_qs(url.query)
assert url.hostname == "accounts.google.com"
assert params["redirect_uri"] == [sys.argv[2] + "/auth/google/callback"]
print(params["state"][0])
PY
)
curl -fsS --max-time 15 --cookie "$cookies" --get --data-urlencode "state=$state" \
    --data 'error=access_denied' -D "$headers" -o /dev/null "$gateway/auth/google/callback"
grep -Fi "location: $origin/login?google=canceled" "$headers" >/dev/null
printf 'Frontend, readiness, and Google callback routing verified.\n'

credentials='{"email":"codespaces-smoke@example.com","password":"synthetic-smoke-password"}'
json /auth/register "$(jq -c '. + {display_name: "Codespaces smoke"}' <<<"$credentials")" >/dev/null
api /auth/session -H 'Content-Type: application/json' --data "$credentials" -D "$headers" >/dev/null
grep -Ei '^set-cookie: __Host-documind_session=.*;.*Secure' "$headers" >/dev/null
api /auth/me | jq -e '.email == "codespaces-smoke@example.com"' >/dev/null
untrusted_status=$(curl -sS --max-time 15 -o /dev/null -w '%{http_code}' \
    -H 'Origin: https://untrusted.example.com' -H 'Sec-Fetch-Site: cross-site' \
    -H "X-Forwarded-Host: ${origin#https://}" -H 'X-Forwarded-Proto: https' \
    --data '{}' "$gateway/api/auth/google/start")
[[ $untrusted_status == 403 ]]

org=$(json /organizations '{"name":"Synthetic library","slug":"synthetic-library"}' | jq -er .id)
workspace=$(json "/organizations/$org/workspaces" '{"name":"Demo","slug":"demo"}' | jq -er .id)
scope="/organizations/$org/workspaces/$workspace"
printf '# Equipment return policy\n\nEmployees must return their loan equipment within 14 calendar days of leaving the project.\n' > "$fixture_dir/return-policy.txt"
document=$(api "$scope/documents" -F "file=@$fixture_dir/return-policy.txt;type=text/plain" | jq -er .id)

for attempt in {1..90}; do
    status=$(api "$scope/documents" | jq -r --arg id "$document" '.[] | select(.id == $id) | .status')
    [[ $status != failed ]] || { echo 'Synthetic document ingestion failed.' >&2; exit 1; }
    [[ $status != completed ]] || break
    sleep 3
done
[[ $status == completed ]]

conversation=$(json "$scope/conversations" '{"title":"Equipment return"}' | jq -er .id)
query=$(jq -nc --arg id "$document" '{
    mode: "basic", question: "What is the equipment return deadline?", document_ids: [$id]}')
json "$scope/conversations/$conversation/chat" "$query" | jq -e --arg id "$document" '
    (.execution_trace.retrieval | index("hybrid")) and
    any(.citations[]; .document_id == $id and (.excerpt | contains("14 calendar days")))' >/dev/null
printf 'Document ingestion and one cited hybrid retrieval turn verified.\n'

bash .devcontainer/documind.sh stop
bash .devcontainer/documind.sh up
api /auth/me | jq -e '.email == "codespaces-smoke@example.com"' >/dev/null
api "$scope/documents" | jq -e --arg id "$document" 'any(.[]; .id == $id and .status == "completed")' >/dev/null
printf 'Session and indexed document persisted after Compose stop and start.\n'
