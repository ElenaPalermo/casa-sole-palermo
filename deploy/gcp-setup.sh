#!/usr/bin/env bash
# One-time Google Cloud setup for Casa Sole Palermo (run it in Google Cloud Shell).
#
#   PROJECT_ID=<your-project-id> bash gcp-setup.sh
#
# Creates: Artifact Registry repo (with cleanup policy), two service accounts,
# the Anthropic key in Secret Manager, and keyless GitHub -> Google Cloud login
# (Workload Identity Federation) allowed ONLY for this GitHub repository.
# Safe to run again: existing resources are kept.
set -euo pipefail

PROJECT_ID="${PROJECT_ID:?Set PROJECT_ID, e.g. PROJECT_ID=casa-sole-123456 bash gcp-setup.sh}"
REPO="${GITHUB_REPO:-ElenaPalermo/casa-sole-palermo}"
REGION="europe-west1"           # Belgium: close to Italy
AR_REPO="casa-sole"
SECRET="anthropic-api-key"
POOL="github"
PROVIDER="casa-sole-repo"
DEPLOYER="github-deployer"
RUNTIME="casa-sole-runtime"
DEPLOYER_EMAIL="${DEPLOYER}@${PROJECT_ID}.iam.gserviceaccount.com"
RUNTIME_EMAIL="${RUNTIME}@${PROJECT_ID}.iam.gserviceaccount.com"

step() { printf '\n\033[1;33m==> %s\033[0m\n' "$*"; }

gcloud config set project "$PROJECT_ID" >/dev/null
PROJECT_NUMBER="$(gcloud projects describe "$PROJECT_ID" --format='value(projectNumber)')"

step "Enabling APIs (1-2 minutes)"
gcloud services enable run.googleapis.com artifactregistry.googleapis.com \
  secretmanager.googleapis.com iam.googleapis.com iamcredentials.googleapis.com sts.googleapis.com

step "Artifact Registry repository for Docker images"
gcloud artifacts repositories describe "$AR_REPO" --location="$REGION" >/dev/null 2>&1 ||
  gcloud artifacts repositories create "$AR_REPO" --repository-format=docker \
    --location="$REGION" --description="Casa Sole Palermo images"
# Keep only the 2 newest images: storage stays within the free 0.5 GB as much as possible.
cat > /tmp/cleanup-policy.json <<'JSON'
[
  {"name": "delete-old", "action": {"type": "Delete"}, "condition": {"tagState": "any", "olderThan": "1d"}},
  {"name": "keep-newest", "action": {"type": "Keep"}, "mostRecentVersions": {"keepCount": 2}}
]
JSON
gcloud artifacts repositories set-cleanup-policies "$AR_REPO" --location="$REGION" \
  --policy=/tmp/cleanup-policy.json --no-dry-run >/dev/null

step "Service accounts"
for sa in "$DEPLOYER" "$RUNTIME"; do
  gcloud iam service-accounts describe "${sa}@${PROJECT_ID}.iam.gserviceaccount.com" >/dev/null 2>&1 ||
    gcloud iam service-accounts create "$sa" --display-name="$sa"
done
# The deployer (used by GitHub Actions) may push images and deploy Cloud Run, nothing else.
for role in roles/run.admin roles/artifactregistry.writer; do
  gcloud projects add-iam-policy-binding "$PROJECT_ID" --member="serviceAccount:${DEPLOYER_EMAIL}" \
    --role="$role" --condition=None >/dev/null
done
# ...and run the service as the runtime account.
gcloud iam service-accounts add-iam-policy-binding "$RUNTIME_EMAIL" \
  --member="serviceAccount:${DEPLOYER_EMAIL}" --role=roles/iam.serviceAccountUser >/dev/null

step "Anthropic API key -> Secret Manager"
if ! gcloud secrets describe "$SECRET" >/dev/null 2>&1; then
  gcloud secrets create "$SECRET" --replication-policy=automatic
fi
if [ -z "$(gcloud secrets versions list "$SECRET" --filter='state=enabled' --format='value(name)' --limit=1)" ]; then
  # Typed text is not shown on screen and is not saved in the shell history.
  read -rsp "Paste your Anthropic API key and press Enter: " ANTHROPIC_KEY; echo
  printf '%s' "$ANTHROPIC_KEY" | gcloud secrets versions add "$SECRET" --data-file=- >/dev/null
  unset ANTHROPIC_KEY
  echo "Key saved."
else
  echo "Secret already has a version: keeping it (add a new one to rotate the key)."
fi
# Only the running service can read the key.
gcloud secrets add-iam-policy-binding "$SECRET" --member="serviceAccount:${RUNTIME_EMAIL}" \
  --role=roles/secretmanager.secretAccessor >/dev/null

step "Keyless login for GitHub Actions (Workload Identity Federation)"
gcloud iam workload-identity-pools describe "$POOL" --location=global >/dev/null 2>&1 ||
  gcloud iam workload-identity-pools create "$POOL" --location=global \
    --display-name="GitHub Actions Pool"
gcloud iam workload-identity-pools providers describe "$PROVIDER" --location=global \
  --workload-identity-pool="$POOL" >/dev/null 2>&1 ||
  gcloud iam workload-identity-pools providers create-oidc "$PROVIDER" --location=global \
    --workload-identity-pool="$POOL" --display-name="casa-sole-palermo repo" \
    --issuer-uri="https://token.actions.githubusercontent.com" \
    --attribute-mapping="google.subject=assertion.sub,attribute.repository=assertion.repository,attribute.ref=assertion.ref" \
    --attribute-condition="assertion.repository == '${REPO}' && assertion.ref == 'refs/heads/main'"
gcloud iam service-accounts add-iam-policy-binding "$DEPLOYER_EMAIL" \
  --role=roles/iam.workloadIdentityUser \
  --member="principalSet://iam.googleapis.com/projects/${PROJECT_NUMBER}/locations/global/workloadIdentityPools/${POOL}/attribute.repository/${REPO}" \
  >/dev/null

WIF_PROVIDER="projects/${PROJECT_NUMBER}/locations/global/workloadIdentityPools/${POOL}/providers/${PROVIDER}"

step "Done. GitHub repository variables (not secrets, safe to share):"
echo "GCP_PROJECT_ID=${PROJECT_ID}"
echo "GCP_WIF_PROVIDER=${WIF_PROVIDER}"
echo "GCP_DEPLOY_SA=${DEPLOYER_EMAIL}"
