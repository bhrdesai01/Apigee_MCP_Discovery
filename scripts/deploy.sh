#!/usr/bin/env bash
# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
# SPDX-License-Identifier: Apache-2.0

# =============================================================================
# Deploy the Apigee MCP Progressive Discovery PoC
#
# Deploys:
#   1. Authenticated Cloud Run synthetic MCP backend (Trading + Accounts)
#   2. Apigee SharedFlow: sf-mcp-domain-governance
#   3. Apigee Mocked REST API proxy: mcp-poc-knowledge-rest-api
#   4. Native Apigee MCP Discovery Proxy: mcp-poc-knowledge (/mcp -> REST API)
#   5. Thin Layer 1 proxies: mcp-poc-trading, mcp-poc-accounts
#   6. Layer 2 Progressive Discovery Gateway: mcp-poc-gateway (/mcp-poc/v1/mcp & /mcp-poc/v1/mcp-flat)
#   7. Environment KVM (mcp-poc-config), 6 modular API Products, and 2 Developer Apps
#
# Usage:
#   cp .env.example .env && $EDITOR .env
#   ./scripts/deploy.sh [--enable-apis] [--skip-cloud-run] [--only-gateway] [--only-knowledge]
# =============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

if [[ -f "${REPO_ROOT}/.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "${REPO_ROOT}/.env"
  set +a
fi

ENABLE_APIS="false"
APIGEE_EXTRA_FLAGS=()
SKIP_CLOUD_RUN="false"

for arg in "$@"; do
  case "$arg" in
    --enable-apis)
      ENABLE_APIS="true"
      ;;
    --skip-cloud-run)
      SKIP_CLOUD_RUN="true"
      ;;
    --only-gateway)
      APIGEE_EXTRA_FLAGS+=("--only-gateway")
      SKIP_CLOUD_RUN="true"
      ;;
    --only-knowledge)
      APIGEE_EXTRA_FLAGS+=("--only-knowledge")
      SKIP_CLOUD_RUN="true"
      ;;
    -h|--help)
      sed -n '18,33p' "$0"
      exit 0
      ;;
    *)
      echo "Unknown option: $arg" >&2
      exit 1
      ;;
  esac
done

require_var() {
  local name="$1"
  local val="${!name:-}"
  if [[ -z "$val" || "$val" == *"your-"* || "$val" == "<"* ]]; then
    echo "ERROR: Required environment variable '$name' is unset or still uses a placeholder." >&2
    echo "       Copy .env.example to .env and fill in your values first." >&2
    exit 1
  fi
}

require_var GCP_PROJECT
require_var GCP_REGION
require_var CLOUD_RUN_SERVICE
require_var APIGEE_ORG
require_var APIGEE_ENV
require_var APIGEE_INGRESS_HOST
require_var APIGEE_RUNTIME_SA
require_var APIGEE_DEV_EMAIL

POC_RUNTIME_CONFIG="${POC_RUNTIME_CONFIG:-${REPO_ROOT}/.runtime_config.json}"
if [[ "${POC_RUNTIME_CONFIG}" != /* ]]; then
  POC_RUNTIME_CONFIG="${REPO_ROOT}/${POC_RUNTIME_CONFIG}"
fi

echo "==> Checking local tooling and Application Default Credentials..."
command -v gcloud >/dev/null 2>&1 || { echo "ERROR: gcloud CLI is required." >&2; exit 1; }
command -v python3 >/dev/null 2>&1 || { echo "ERROR: python3 is required." >&2; exit 1; }
gcloud auth application-default print-access-token >/dev/null 2>&1 || {
  echo "ERROR: Application Default Credentials not found. Run: gcloud auth application-default login" >&2
  exit 1
}

if [[ "$ENABLE_APIS" == "true" ]]; then
  echo "==> Enabling required Google Cloud APIs in project '${GCP_PROJECT}'..."
  gcloud services enable \
    apigee.googleapis.com \
    apihub.googleapis.com \
    run.googleapis.com \
    cloudbuild.googleapis.com \
    artifactregistry.googleapis.com \
    aiplatform.googleapis.com \
    iam.googleapis.com \
    --project="${GCP_PROJECT}"
fi

echo "==> Ensuring runtime service account '${APIGEE_RUNTIME_SA}' exists..."
SA_NAME="${APIGEE_RUNTIME_SA%%@*}"
SA_PROJECT="${APIGEE_RUNTIME_SA#*@}"
SA_PROJECT="${SA_PROJECT%%.iam.gserviceaccount.com}"
if ! gcloud iam service-accounts describe "${APIGEE_RUNTIME_SA}" --project="${SA_PROJECT}" >/dev/null 2>&1; then
  gcloud iam service-accounts create "${SA_NAME}" \
    --display-name="Apigee MCP PoC Runtime SA" \
    --project="${SA_PROJECT}"
fi

echo "==> Ensuring encrypted backend gateway token in '${POC_RUNTIME_CONFIG}'..."
BACKEND_GATEWAY_TOKEN="$(python3 - "${POC_RUNTIME_CONFIG}" <<'PY'
import json, os, pathlib, secrets, sys
p = pathlib.Path(sys.argv[1])
cfg = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
tok = cfg.get("backend_gateway_token") or os.environ.get("BACKEND_GATEWAY_TOKEN") or secrets.token_urlsafe(24)
cfg["backend_gateway_token"] = tok
p.parent.mkdir(parents=True, exist_ok=True)
p.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
os.chmod(p, 0o600)
print(tok)
PY
)"

if [[ "$SKIP_CLOUD_RUN" == "false" ]]; then
  echo "==> Building & deploying Cloud Run MCP backend '${CLOUD_RUN_SERVICE}' in '${GCP_REGION}'..."
  gcloud run deploy "${CLOUD_RUN_SERVICE}" \
    --source "${REPO_ROOT}/backend" \
    --project "${GCP_PROJECT}" \
    --region "${GCP_REGION}" \
    --no-allow-unauthenticated \
    --set-env-vars "BACKEND_GATEWAY_TOKEN=${BACKEND_GATEWAY_TOKEN}" \
    --quiet

  echo "==> Granting roles/run.invoker on '${CLOUD_RUN_SERVICE}' to '${APIGEE_RUNTIME_SA}'..."
  gcloud run services add-iam-policy-binding "${CLOUD_RUN_SERVICE}" \
    --project "${GCP_PROJECT}" \
    --region "${GCP_REGION}" \
    --member="serviceAccount:${APIGEE_RUNTIME_SA}" \
    --role="roles/run.invoker" \
    --quiet >/dev/null
fi

CLOUD_RUN_URL="$(gcloud run services describe "${CLOUD_RUN_SERVICE}" \
  --project "${GCP_PROJECT}" \
  --region "${GCP_REGION}" \
  --format='value(status.url)')"

if [[ -z "${CLOUD_RUN_URL}" ]]; then
  echo "ERROR: Could not resolve Cloud Run URL for service '${CLOUD_RUN_SERVICE}'." >&2
  exit 1
fi
echo "    Cloud Run backend URL: ${CLOUD_RUN_URL}"

echo "==> Deploying Apigee SharedFlow, proxies, KVM, API products, and developer apps..."
python3 "${REPO_ROOT}/apigee/deploy_apigee.py" \
  --org "${APIGEE_ORG}" \
  --env "${APIGEE_ENV}" \
  --ingress-host "${APIGEE_INGRESS_HOST}" \
  --cloud-run-url "${CLOUD_RUN_URL}" \
  --service-account "${APIGEE_RUNTIME_SA}" \
  --developer-email "${APIGEE_DEV_EMAIL}" \
  --runtime-config "${POC_RUNTIME_CONFIG}" \
  "${APIGEE_EXTRA_FLAGS[@]}"

echo ""
echo "=============================================================================="
echo " Deployment Complete!"
echo "=============================================================================="
echo " Progressive MCP Endpoint : https://${APIGEE_INGRESS_HOST}/mcp-poc/v1/mcp"
echo " Flat Benchmark Endpoint  : https://${APIGEE_INGRESS_HOST}/mcp-poc/v1/mcp-flat"
echo " Runtime Config (local)   : ${POC_RUNTIME_CONFIG}"
echo ""
echo " Next steps:"
echo "   1. Run E2E verification : ./scripts/run_tests.sh"
echo "   2. Start Demo Web UI    : ./scripts/run_ui.sh"
echo "   3. Or connect MCP Inspector to https://${APIGEE_INGRESS_HOST}/mcp-poc/v1/mcp"
echo "=============================================================================="
