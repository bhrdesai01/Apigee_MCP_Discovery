#!/usr/bin/env python3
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

"""CLI Agent Runner & Side-by-Side Progressive vs Flat Comparator for Apigee MCP Gateway."""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "demo"))

from mcp_client import run_single_connector_agent  # noqa: E402

DEFAULT_RUNTIME_CFG = os.environ.get("POC_RUNTIME_CONFIG", str(REPO_ROOT / ".runtime_config.json"))


def print_run_summary(title: str, res: dict) -> None:
    print(f"\n{'=' * 78}")
    print(f"  {title}")
    print(f"{'=' * 78}")
    print(f"  Single Connector URL : {res['connector_url']}")
    print(f"  Discovery Mode       : {res['discovery_mode'].upper()} (search={res['search_backend']})")
    print(f"  Model Family         : {res['model_family']}")
    print(f"  tools/list Exposed   : {res['tools_exposed_on_list']} tools ({res['tools_list_wire_bytes']:,} bytes)")
    print(f"  Turn-1 Prompt Tokens : {res['turn1_schema_and_prompt_tokens']:,} tokens")
    print(f"  Total Prompt Tokens  : {res['cumulative_prompt_tokens']:,} tokens across {res['llm_turn_count']} LLM turns")
    print(f"  End-to-End Wall Time : {res['total_wall_ms']:,.1f} ms ({res['llm_wall_ms']:,.1f} ms LLM · {res['mcp_wall_ms']:,.1f} ms MCP)")
    print("\n  MCP JSON-RPC Trace:")
    for frame in res["wire_log"]:
        target = frame["inner_target_tool"] or frame["tool_called"] or frame["method"]
        rbac = frame["apigee_headers"].get("X-Apigee-RBAC-Decision") or frame["apigee_headers"].get("x-apigee-rbac-decision") or "-"
        cache = frame["apigee_headers"].get("X-MCP-Cache-Status") or frame["apigee_headers"].get("x-mcp-cache-status") or "-"
        print(f"    [{frame['seq']}] {frame['method']:12s} -> {target:38s} | HTTP {frame['http_status']} | {frame['latency_ms']:6.1f} ms | cache={cache} | rbac={rbac}")
    print("\n  Final Agent Response:")
    for line in (res["final_answer"] or "(no final text)").splitlines():
        print(f"    {line}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run single-connector Vertex AI agent against Apigee MCP Gateway")
    parser.add_argument("--runtime-config", default=DEFAULT_RUNTIME_CFG)
    parser.add_argument("--persona", choices=["analyst_readonly", "advisor_full"], default="analyst_readonly")
    parser.add_argument("--mode", choices=["progressive", "flat", "compare"], default="compare")
    parser.add_argument("--model-family", default="Gemini Flash")
    parser.add_argument(
        "--prompt",
        default="Pull the December 2026 AAPL option chain Greeks, check our Pattern Day Trading margin policy rules, and attempt to place a 1-contract AAPL 235 covered call order on account ACCT-104829 at a $3.80 limit credit.",
    )
    args = parser.parse_args()

    cfg = json.loads(pathlib.Path(args.runtime_config).read_text(encoding="utf-8"))
    persona_cfg = cfg["personas"][args.persona]
    connector_url = cfg["single_connector_url"]
    api_key = persona_cfg["api_key"]
    vertex_project = os.environ.get("VERTEX_PROJECT") or cfg.get("vertex_project") or cfg.get("gcp_project") or cfg.get("org")

    if args.mode in ("progressive", "compare"):
        prog = run_single_connector_agent(
            prompt=args.prompt,
            connector_url=connector_url,
            api_key=api_key,
            discovery_mode="progressive",
            model_family=args.model_family,
            project=vertex_project,
        )
        print_run_summary(f"PROGRESSIVE DISCOVERY — {persona_cfg['label']}", prog)

    if args.mode in ("flat", "compare"):
        flat = run_single_connector_agent(
            prompt=args.prompt,
            connector_url=connector_url,
            api_key=api_key,
            discovery_mode="flat",
            model_family=args.model_family,
            project=vertex_project,
        )
        print_run_summary(f"FLAT AGGREGATION — {persona_cfg['label']}", flat)

    if args.mode == "compare":
        t1_saved = round((1.0 - prog["turn1_schema_and_prompt_tokens"] / max(1, flat["turn1_schema_and_prompt_tokens"])) * 100.0, 2)
        cum_saved = round((1.0 - prog["cumulative_prompt_tokens"] / max(1, flat["cumulative_prompt_tokens"])) * 100.0, 2)
        print(f"\n{'*' * 78}")
        print(f"  EMPIRICAL SAVINGS ({persona_cfg['label']}):")
        print(f"  - Turn-1 Schema Token Reduction : {flat['turn1_schema_and_prompt_tokens']:,} -> {prog['turn1_schema_and_prompt_tokens']:,} tokens ({t1_saved}% reduction)")
        print(f"  - Multi-Turn Prompt Reduction   : {flat['cumulative_prompt_tokens']:,} -> {prog['cumulative_prompt_tokens']:,} tokens ({cum_saved}% reduction)")
        print(f"{'*' * 78}\n")


if __name__ == "__main__":
    main()
