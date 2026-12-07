#!/usr/bin/env bash
# Lint and deploy the Family Activity Planner agent to Vertex AI Agent Runtime
# in us-central1 using the dedicated least-privilege service account.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${REPO_ROOT}"

REGION="us-central1"
PROJECT_ID="${PROJECT_ID:-$(gcloud config get-value project 2>/dev/null || true)}"
if [[ -z "${PROJECT_ID}" || "${PROJECT_ID}" == "(unset)" ]]; then
  echo "ERROR: No active Google Cloud project configured." >&2
  echo "Set one with: gcloud config set project <YOUR_PROJECT_ID>" >&2
  exit 1
fi

SA_EMAIL="family-planner-sa@${PROJECT_ID}.iam.gserviceaccount.com"

echo "=================================================================="
echo "Pre-deployment lint check"
echo "=================================================================="
agents-cli lint

echo ""
echo "=================================================================="
echo "Deploying Family Activity Planner to Agent Runtime"
echo "  Target Project : ${PROJECT_ID}"
echo "  Target Region  : ${REGION}"
echo "  Service Account: ${SA_EMAIL}"
echo "  Model Endpoint : GOOGLE_CLOUD_LOCATION=global"
echo "=================================================================="

agents-cli deploy \
  --project "${PROJECT_ID}" \
  --region us-central1 \
  --no-agent-identity \
  --service-account "family-planner-sa@${PROJECT_ID}.iam.gserviceaccount.com" \
  --interactive \
  --update-env-vars="FIRESTORE_PROJECT_ID=${PROJECT_ID},GOOGLE_CLOUD_LOCATION=global,GOOGLE_CLOUD_AGENT_ENGINE_ENABLE_TELEMETRY=true,OTEL_SEMCONV_STABILITY_OPT_IN=gen_ai_latest_experimental,OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT=EVENT_ONLY,FAST_MODEL=gemini-3.8-flash,PLANNER_MODEL=gemini-3.1-pro-preview,CALENDAR_MODE=ics"
