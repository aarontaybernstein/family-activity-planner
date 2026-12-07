#!/usr/bin/env bash
# Safely tear down the deployed Agent Runtime instance (including child sessions
# and memories via ?force=true) and remove local deployment_metadata.json.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
METADATA_FILE="${REPO_ROOT}/deployment_metadata.json"

if [[ ! -f "${METADATA_FILE}" ]]; then
  echo "No deployment_metadata.json found at ${METADATA_FILE}; nothing to clean up."
  exit 0
fi

REMOTE_ID="$(python3 -c '
import json, sys
with open(sys.argv[1], encoding="utf-8") as f:
    data = json.load(f)
print((data.get("remote_agent_runtime_id") or "").strip())
' "${METADATA_FILE}")"

if [[ -z "${REMOTE_ID}" ]]; then
  echo "remote_agent_runtime_id is null or empty in ${METADATA_FILE}."
  read -r -p "Remove ${METADATA_FILE} anyway? [y/N]: " REMOVE_EMPTY
  if [[ "${REMOVE_EMPTY}" =~ ^[Yy]$ ]]; then
    rm -f "${METADATA_FILE}"
    echo "Removed ${METADATA_FILE}."
  else
    echo "Aborted."
  fi
  exit 0
fi

if [[ ! "${REMOTE_ID}" =~ ^projects/([^/]+)/locations/([^/]+)/reasoningEngines/([^/]+)$ ]]; then
  echo "ERROR: Unexpected remote_agent_runtime_id format: '${REMOTE_ID}'" >&2
  echo "Expected: projects/<PROJECT>/locations/<LOCATION>/reasoningEngines/<ID>" >&2
  exit 1
fi

PROJECT_ID="${BASH_REMATCH[1]}"
LOCATION="${BASH_REMATCH[2]}"
DELETE_URL="https://${LOCATION}-aiplatform.googleapis.com/v1/${REMOTE_ID}?force=true"

echo "=================================================================="
echo "Agent Runtime Cleanup"
echo "  Resource : ${REMOTE_ID}"
echo "  Endpoint : ${DELETE_URL}"
echo "=================================================================="
read -r -p "Permanently delete this Agent Runtime instance and all child sessions/memories? [y/N]: " CONFIRM
if [[ ! "${CONFIRM}" =~ ^[Yy]$ ]]; then
  echo "Cleanup cancelled."
  exit 0
fi

ACCESS_TOKEN="$(gcloud auth print-access-token)"

echo "Sending DELETE request with force=true..."
HTTP_CODE="$(curl -sS -o /tmp/agent_runtime_cleanup_resp.json -w "%{http_code}" \
  -X DELETE \
  -H "Authorization: Bearer ${ACCESS_TOKEN}" \
  -H "X-Goog-User-Project: ${PROJECT_ID}" \
  -H "Content-Type: application/json" \
  "${DELETE_URL}")"

if [[ "${HTTP_CODE}" -ge 200 && "${HTTP_CODE}" -lt 300 ]]; then
  echo "Delete operation accepted (HTTP ${HTTP_CODE}):"
  cat /tmp/agent_runtime_cleanup_resp.json
  echo ""
elif [[ "${HTTP_CODE}" == "404" ]]; then
  echo "Resource already deleted (HTTP 404)."
else
  echo "ERROR: DELETE failed with HTTP ${HTTP_CODE}:" >&2
  cat /tmp/agent_runtime_cleanup_resp.json >&2
  rm -f /tmp/agent_runtime_cleanup_resp.json
  exit 1
fi

rm -f /tmp/agent_runtime_cleanup_resp.json
rm -f "${METADATA_FILE}"
echo "Removed ${METADATA_FILE}. Cleanup complete."
