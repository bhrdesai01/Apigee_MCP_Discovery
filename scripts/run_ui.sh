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

# Launch the interactive Split-Screen Demo Console UI.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

if [[ -f "${REPO_ROOT}/.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "${REPO_ROOT}/.env"
  set +a
fi

POC_RUNTIME_CONFIG="${POC_RUNTIME_CONFIG:-${REPO_ROOT}/.runtime_config.json}"
if [[ "${POC_RUNTIME_CONFIG}" != /* ]]; then
  POC_RUNTIME_CONFIG="${REPO_ROOT}/${POC_RUNTIME_CONFIG}"
fi

export POC_RUNTIME_CONFIG
exec python3 "${REPO_ROOT}/demo/ui/server.py" \
  --host "${DEMO_UI_HOST:-127.0.0.1}" \
  --port "${DEMO_UI_PORT:-8787}" \
  --runtime-config "${POC_RUNTIME_CONFIG}" \
  "$@"
