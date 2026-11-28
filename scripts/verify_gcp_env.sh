#!/usr/bin/env bash
# Phase 0 pre-flight verification for GCP project `sd-proj-382223` and AlphaEvolve APIs.
#
# Usage:
#   ./scripts/verify_gcp_env.sh                      # Read-only verification
#   ./scripts/verify_gcp_env.sh --enable             # Enable missing required APIs
#   ./scripts/verify_gcp_env.sh --check-ae           # Also run Discovery Engine session probe

set -euo pipefail

PROJECT_ID="${GCP_PROJECT_ID:-sd-proj-382223}"
ENGINE_ID="${AE_ENGINE_ID:-adani-airports-alphaevolve-engine}"
LOCATION="${AE_LOCATION:-global}"
ENABLE_APIS=false
CHECK_AE=false

for arg in "$@"; do
  case "$arg" in
    --enable) ENABLE_APIS=true ;;
    --check-ae) CHECK_AE=true ;;
    *)
      echo "Unknown argument: $arg" >&2
      exit 2
      ;;
  esac
done

REQUIRED_APIS=(
  "discoveryengine.googleapis.com"
  "aiplatform.googleapis.com"
  "run.googleapis.com"
  "cloudbuild.googleapis.com"
  "artifactregistry.googleapis.com"
)

echo "=== 1. Active gcloud Identity ==="
gcloud auth list --format="table(account,status)"

echo ""
echo "=== 2. Application Default Credentials (ADC) ==="
if gcloud auth application-default print-access-token >/dev/null 2>&1; then
  echo "OK: ADC access token acquired."
else
  echo "MISSING: Run 'gcloud auth application-default login' and 'gcloud auth application-default set-quota-project ${PROJECT_ID}'."
fi

echo ""
echo "=== 3. Target Project Access (${PROJECT_ID}) ==="
gcloud projects describe "${PROJECT_ID}" --format="table(projectId,projectNumber,name,lifecycleState)"

echo ""
echo "=== 4. Required API Status ==="
ENABLED_LIST="$(gcloud services list --enabled --project="${PROJECT_ID}" --format="value(config.name)")"
MISSING_APIS=()
for api in "${REQUIRED_APIS[@]}"; do
  if grep -qx "${api}" <<< "${ENABLED_LIST}"; then
    echo "  [ENABLED] ${api}"
  else
    echo "  [MISSING] ${api}"
    MISSING_APIS+=("${api}")
  fi
done

if [[ "${#MISSING_APIS[@]}" -gt 0 ]]; then
  if [[ "${ENABLE_APIS}" == "true" ]]; then
    echo ""
    echo "Enabling missing APIs on ${PROJECT_ID}..."
    gcloud services enable "${MISSING_APIS[@]}" --project="${PROJECT_ID}"
  else
    echo ""
    echo "To enable missing APIs, run:"
    echo "  gcloud services enable ${MISSING_APIS[*]} --project=${PROJECT_ID}"
  fi
fi

if [[ "${CHECK_AE}" == "true" ]]; then
  echo ""
  echo "=== 5. AlphaEvolve Discovery Engine Session Probe ==="
  python3 - <<PY
import sys
sys.path.insert(0, "scripts")
from alphaevolve_client import AlphaEvolveRestClient

client = AlphaEvolveRestClient(
    project_id="${PROJECT_ID}",
    engine_id="${ENGINE_ID}",
    location="${LOCATION}",
)
session = client.create_session()
print(f"OK: Created Discovery Engine session: {session}")
PY
fi

echo ""
echo "Phase 0 GCP check completed."
