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

# Run static hygiene checks, live E2E RBAC & discovery tests, and optional multi-trial benchmark.
# Usage:
#   ./scripts/run_tests.sh [--static-only] [--benchmark] [--trials N]
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

if [[ -f "${REPO_ROOT}/.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "${REPO_ROOT}/.env"
  set +a
fi

STATIC_ONLY="false"
RUN_BENCH="false"
TRIALS="3"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --static-only) STATIC_ONLY="true"; shift ;;
    --benchmark) RUN_BENCH="true"; shift ;;
    --trials) TRIALS="$2"; shift 2 ;;
    -h|--help) sed -n '18,20p' "$0"; exit 0 ;;
    *) echo "Unknown option: $1" >&2; exit 1 ;;
  esac
done

POC_RUNTIME_CONFIG="${POC_RUNTIME_CONFIG:-${REPO_ROOT}/.runtime_config.json}"
if [[ "${POC_RUNTIME_CONFIG}" != /* ]]; then
  POC_RUNTIME_CONFIG="${REPO_ROOT}/${POC_RUNTIME_CONFIG}"
fi
export POC_RUNTIME_CONFIG

echo "==> 1. Running static anti-mocking & hygiene tests..."
python3 "${REPO_ROOT}/tests/test_no_mocked_telemetry.py"

if [[ "${STATIC_ONLY}" == "true" ]]; then
  exit 0
fi

echo ""
echo "==> 2. Running live Apigee E2E discovery & Zero-Trust RBAC tests..."
python3 "${REPO_ROOT}/tests/test_e2e_rbac_and_discovery.py"

if [[ "${RUN_BENCH}" == "true" ]]; then
  echo ""
  echo "==> 3. Running live multi-trial consistency benchmark (trials=${TRIALS})..."
  python3 "${REPO_ROOT}/demo/benchmark_consistency.py" --trials "${TRIALS}"
fi
