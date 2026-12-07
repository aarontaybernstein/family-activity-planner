#!/usr/bin/env bash
# Idempotent Google Cloud provisioning script for the Family Activity Planner agent.
# Enables required APIs, ensures the (default) Firestore Native database exists in
# us-central1, and configures the least-privilege family-planner-sa service account.

set -euo pipefail

REGION="us-central1"
SA_NAME="family-planner-sa"

PROJECT_ID="${PROJECT_ID:-$(gcloud config get-value project 2>/dev/null || true)}"
if [[ -z "${PROJECT_ID}" || "${PROJECT_ID}" == "(unset)" ]]; then
  echo "ERROR: No active Google Cloud project configured." >&2
  echo "Set one with: gcloud config set project <YOUR_PROJECT_ID>" >&2
  exit 1
fi

SA_EMAIL="${SA_NAME}@${PROJECT_ID}.iam.gserviceaccount.com"

echo "=================================================================="
echo "Provisioning Family Activity Planner infrastructure"
echo "  Project ID : ${PROJECT_ID}"
echo "  Region     : ${REGION}"
echo "  Runtime SA : ${SA_EMAIL}"
echo "=================================================================="

echo ""
echo "[1/4] Enabling required Google Cloud APIs..."
APIS=(
  "aiplatform.googleapis.com"
  "firestore.googleapis.com"
  "iam.googleapis.com"
  "cloudtrace.googleapis.com"
  "monitoring.googleapis.com"
  "logging.googleapis.com"
  "telemetry.googleapis.com"
  "cloudbuild.googleapis.com"
  "artifactregistry.googleapis.com"
  "storage.googleapis.com"
  "agentregistry.googleapis.com"
  "modelarmor.googleapis.com"
)
gcloud services enable "${APIS[@]}" \
  --project="${PROJECT_ID}" \
  --quiet

echo ""
echo "[2/4] Ensuring (default) Cloud Firestore Native database exists in ${REGION}..."
if gcloud firestore databases describe --database="(default)" --project="${PROJECT_ID}" >/dev/null 2>&1; then
  echo "  -> Firestore '(default)' database already exists."
else
  gcloud firestore databases create \
    --database="(default)" \
    --location="${REGION}" \
    --type="firestore-native" \
    --project="${PROJECT_ID}" \
    --quiet
  echo "  -> Created Firestore Native '(default)' database in ${REGION}."
fi

echo ""
echo "[3/4] Ensuring dedicated service account '${SA_EMAIL}' exists..."
if gcloud iam service-accounts describe "${SA_EMAIL}" \
  --project="${PROJECT_ID}" \
  --quiet >/dev/null 2>&1; then
  echo "  -> Service account '${SA_EMAIL}' already exists."
else
  gcloud iam service-accounts create "${SA_NAME}" \
    --display-name="Family Activity Planner Runtime Service Account" \
    --description="Least-privilege runtime identity for the Family Activity Planner ADK agent" \
    --project="${PROJECT_ID}" \
    --quiet
  echo "  -> Created service account '${SA_EMAIL}'. Waiting 15s for IAM propagation..."
  sleep 15
fi

echo ""
echo "[4/4] Binding 8 least-privilege IAM roles to '${SA_EMAIL}'..."
ROLES=(
  "roles/aiplatform.user"
  "roles/aiplatform.sessionUser"
  "roles/aiplatform.memoryUser"
  "roles/datastore.user"
  "roles/logging.logWriter"
  "roles/cloudtrace.agent"
  "roles/monitoring.metricWriter"
  "roles/telemetry.tracesWriter"
)
for ROLE in "${ROLES[@]}"; do
  echo "  -> Granting ${ROLE}"
  gcloud projects add-iam-policy-binding "${PROJECT_ID}" \
    --member="serviceAccount:${SA_EMAIL}" \
    --role="${ROLE}" \
    --condition=None \
    --quiet >/dev/null
done

echo ""
echo "Setup complete for project '${PROJECT_ID}'."
echo "Next steps:"
echo "  1. Seed synthetic demo data: uv run python -m app.seed_db"
echo "  2. Deploy to Agent Runtime : ./scripts/deploy.sh"
