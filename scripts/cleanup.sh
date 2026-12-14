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
# Clean up ALL resources created by the Apigee MCP Progressive Discovery PoC.
#
# Deletes ONLY PoC-named resources (never touches pre-existing Apigee proxies,
# environments, or API hub instances):
#   - Developer Apps (mcp-poc-analyst-app, mcp-poc-advisor-app) & Developer
#   - 6 API Products (mcp-poc-*)
#   - 5 Apigee Proxies (mcp-poc-gateway, mcp-poc-trading, mcp-poc-accounts,
#     mcp-poc-knowledge, mcp-poc-knowledge-rest-api)
#   - 1 Apigee SharedFlow (sf-mcp-domain-governance)
#   - 1 Environment KVM (mcp-poc-config)
#   - 1 Cloud Run Service ($CLOUD_RUN_SERVICE)
#   - Local .runtime_config.json & generated bundle folders
#
# Usage:
#   ./scripts/cleanup.sh [--yes] [--keep-developer]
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

AUTO_YES="false"
KEEP_DEV="false"
for arg in "$@"; do
  case "$arg" in
    -y|--yes) AUTO_YES="true" ;;
    --keep-developer) KEEP_DEV="true" ;;
    -h|--help) sed -n '18,34p' "$0"; exit 0 ;;
    *) echo "Unknown option: $arg" >&2; exit 1 ;;
  esac
done

for v in GCP_PROJECT GCP_REGION CLOUD_RUN_SERVICE APIGEE_ORG APIGEE_ENV APIGEE_DEV_EMAIL; do
  if [[ -z "${!v:-}" || "${!v}" == *"your-"* ]]; then
    echo "ERROR: Environment variable '$v' must be set (in .env or shell)." >&2
    exit 1
  fi
done

POC_RUNTIME_CONFIG="${POC_RUNTIME_CONFIG:-${REPO_ROOT}/.runtime_config.json}"
if [[ "${POC_RUNTIME_CONFIG}" != /* ]]; then
  POC_RUNTIME_CONFIG="${REPO_ROOT}/${POC_RUNTIME_CONFIG}"
fi

echo "This will delete all PoC resources in:"
echo "  Apigee Org / Env : ${APIGEE_ORG} / ${APIGEE_ENV}"
echo "  Cloud Run Service: ${CLOUD_RUN_SERVICE} (${GCP_PROJECT} / ${GCP_REGION})"
echo "  Developer Email  : ${APIGEE_DEV_EMAIL} (keep=${KEEP_DEV})"
if [[ "${AUTO_YES}" != "true" ]]; then
  read -r -p "Proceed with cleanup? [y/N] " ans
  [[ "${ans}" =~ ^[Yy]$ ]] || { echo "Aborted."; exit 0; }
fi

python3 - "${APIGEE_ORG}" "${APIGEE_ENV}" "${APIGEE_DEV_EMAIL}" "${KEEP_DEV}" <<'PY'
import json, subprocess, sys, urllib.error, urllib.parse, urllib.request

org, env, dev_email, keep_dev = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4] == "true"
tok = subprocess.check_output(["gcloud", "auth", "application-default", "print-access-token"], text=True).strip()

def req(method, path):
    url = f"https://apigee.googleapis.com/v1/organizations/{org}{path}"
    r = urllib.request.Request(url, headers={"Authorization": f"Bearer {tok}", "x-goog-user-project": org}, method=method)
    try:
        with urllib.request.urlopen(r, timeout=30) as resp:
            txt = resp.read().decode("utf-8")
            return resp.status, json.loads(txt) if txt else {}
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8")[:300]

print("==> Removing Developer Apps...")
for app in ["mcp-poc-analyst-app", "mcp-poc-advisor-app"]:
    st, _ = req("DELETE", f"/developers/{urllib.parse.quote(dev_email)}/apps/{urllib.parse.quote(app)}")
    print(f"  [APP] {app}: HTTP {st}")

if not keep_dev:
    st, _ = req("DELETE", f"/developers/{urllib.parse.quote(dev_email)}")
    print(f"  [DEV] {dev_email}: HTTP {st}")

print("==> Removing API Products...")
for prod in [
    "mcp-poc-gateway-product",
    "mcp-poc-trading-marketdata",
    "mcp-poc-trading-analytics",
    "mcp-poc-trading-execution",
    "mcp-poc-accounts-product",
    "mcp-poc-knowledge-product",
]:
    st, _ = req("DELETE", f"/apiproducts/{prod}")
    print(f"  [PRODUCT] {prod}: HTTP {st}")

print("==> Undeploying & removing Apigee proxies...")
for proxy in [
    "mcp-poc-gateway",
    "mcp-poc-trading",
    "mcp-poc-accounts",
    "mcp-poc-knowledge",
    "mcp-poc-knowledge-rest-api",
]:
    st_d, deps = req("GET", f"/environments/{env}/apis/{proxy}/deployments")
    if st_d == 200 and isinstance(deps, dict):
        for d in deps.get("deployments", []):
            rev = d.get("revision")
            if rev:
                st_u, _ = req("DELETE", f"/environments/{env}/apis/{proxy}/revisions/{rev}/deployments")
                print(f"  [UNDEPLOY] {proxy} rev {rev}: HTTP {st_u}")
    st_del, _ = req("DELETE", f"/apis/{proxy}")
    print(f"  [DELETE PROXY] {proxy}: HTTP {st_del}")

print("==> Undeploying & removing SharedFlow sf-mcp-domain-governance...")
sf = "sf-mcp-domain-governance"
st_sd, sdeps = req("GET", f"/environments/{env}/sharedflows/{sf}/deployments")
if st_sd == 200 and isinstance(sdeps, dict):
    for d in sdeps.get("deployments", []):
        rev = d.get("revision")
        if rev:
            st_u, _ = req("DELETE", f"/environments/{env}/sharedflows/{sf}/revisions/{rev}/deployments")
            print(f"  [UNDEPLOY SF] {sf} rev {rev}: HTTP {st_u}")
st_sdel, _ = req("DELETE", f"/sharedflows/{sf}")
print(f"  [DELETE SF] {sf}: HTTP {st_sdel}")

print("==> Removing Environment KVM mcp-poc-config...")
st_k, _ = req("DELETE", f"/environments/{env}/keyvaluemaps/mcp-poc-config")
print(f"  [DELETE KVM] mcp-poc-config: HTTP {st_k}")
PY

echo "==> Deleting Cloud Run service '${CLOUD_RUN_SERVICE}'..."
gcloud run services delete "${CLOUD_RUN_SERVICE}" \
  --project="${GCP_PROJECT}" \
  --region="${GCP_REGION}" \
  --quiet || echo "  (Cloud Run service already deleted or not found)"

echo "==> Cleaning local build artifacts and runtime config..."
rm -rf \
  "${REPO_ROOT}/apigee/.build" \
  "${REPO_ROOT}/apigee/products" \
  "${POC_RUNTIME_CONFIG}"

echo "==> Cleanup complete."
