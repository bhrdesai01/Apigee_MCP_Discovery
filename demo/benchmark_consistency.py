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

"""Multi-trial empirical consistency benchmark: Progressive vs. Flat across 3 scenarios x 2 personas."""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import pathlib
import statistics
import sys
import time
from typing import Any

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "demo"))

from mcp_client import SingleConnectorMCPClient, run_single_connector_agent  # noqa: E402

SCENARIOS = [
    (
        "S1",
        "Scenario 1 (Option Chain + PDT + Order)",
        "Pull the December 2026 AAPL option chain Greeks, check our Pattern Day Trading margin policy rules, and attempt to place a 1-contract AAPL 235 covered call order on account ACCT-104829 at a $3.80 limit credit.",
    ),
    (
        "S2",
        "Scenario 2 (Household Balances + Buying Power)",
        "List accounts in household HH-88210, check account ACCT-104829 balances and trading buying power, and summarize available cash liquidity.",
    ),
    (
        "S3",
        "Scenario 3 (NVDA Skew + RSI + Option Tiers)",
        "Analyze NVDA implied volatility skew and 14-day RSI technical setup, then check Option Approval Tier 2 spread rules.",
    ),
]

PERSONAS = [
    ("analyst_readonly", "Analyst (80 tools)"),
    ("advisor_full", "Advisor (124 tools)"),
]


def extract_metrics(res: dict[str, Any]) -> dict[str, Any]:
    turns = res.get("llm_turns") or []
    llm_ms = round(sum(float(t.get("latency_ms", 0.0)) for t in turns), 2)
    wall_ms = round(float(res.get("total_wall_ms", 0.0)), 2)
    mcp_ms = round(max(0.0, wall_ms - llm_ms), 2)
    return {
        "turns": len(turns),
        "turn1_tokens": int(res["turn1_schema_and_prompt_tokens"]),
        "cumulative_tokens": int(res["cumulative_prompt_tokens"]),
        "wall_ms": wall_ms,
        "llm_ms": llm_ms,
        "mcp_ms": mcp_ms,
        "wire_bytes": int(res.get("tools_list_wire_bytes", 0)),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run multi-trial Progressive vs Flat consistency benchmark")
    parser.add_argument("--runtime-config", default=os.environ.get("POC_RUNTIME_CONFIG", str(REPO_ROOT / ".runtime_config.json")))
    parser.add_argument("--trials", type=int, default=3, help="Number of paired trials per scenario/persona (default: 3)")
    parser.add_argument("--out", default="", help="Optional path to write raw JSON results")
    args = parser.parse_args()

    cfg = json.loads(pathlib.Path(args.runtime_config).read_text(encoding="utf-8"))
    url = cfg["single_connector_url"]
    vertex_project = os.environ.get("VERTEX_PROJECT") or cfg.get("vertex_project") or cfg.get("gcp_project") or cfg["org"]

    # Prime Apigee chunked catalog cache for both personas
    for pid, _ in PERSONAS:
        key = cfg["personas"][pid]["api_key"]
        SingleConnectorMCPClient(url, key, discovery_mode="progressive").send_rpc(
            "tools/call", {"name": "list_domains", "arguments": {}}
        )

    total_pairs = args.trials * len(SCENARIOS) * len(PERSONAS)
    print(f"Cache primed. Running {args.trials} trials x 3 scenarios x 2 personas ({total_pairs} live pairs)...", flush=True)

    all_runs: list[dict[str, Any]] = []
    t0 = time.perf_counter()

    for sc_id, sc_label, prompt in SCENARIOS:
        for pid, plabel in PERSONAS:
            key = cfg["personas"][pid]["api_key"]
            for trial in range(1, args.trials + 1):
                with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                    fut_p = pool.submit(
                        run_single_connector_agent,
                        prompt=prompt,
                        connector_url=url,
                        api_key=key,
                        discovery_mode="progressive",
                        project=vertex_project,
                    )
                    fut_f = pool.submit(
                        run_single_connector_agent,
                        prompt=prompt,
                        connector_url=url,
                        api_key=key,
                        discovery_mode="flat",
                        project=vertex_project,
                    )
                    pm = extract_metrics(fut_p.result())
                    fm = extract_metrics(fut_f.result())

                cum_red = round((1.0 - pm["cumulative_tokens"] / max(1, fm["cumulative_tokens"])) * 100.0, 2)
                wall_diff = round(fm["wall_ms"] - pm["wall_ms"], 1)
                rec = {
                    "scenario": sc_id,
                    "scenario_label": sc_label,
                    "persona": pid,
                    "persona_label": plabel,
                    "trial": trial,
                    "progressive": pm,
                    "flat": fm,
                    "cum_red_pct": cum_red,
                    "wall_diff_ms": wall_diff,
                }
                all_runs.append(rec)
                winner = "PROG" if wall_diff > 0 else "FLAT"
                print(
                    f"[{sc_id} | {plabel:19s} | T{trial}] "
                    f"CumTok: P={pm['cumulative_tokens']:6d}({pm['turns']}t) vs F={fm['cumulative_tokens']:6d}({fm['turns']}t) ({cum_red:5.1f}%) | "
                    f"LLMms: P={pm['llm_ms']:6.0f} vs F={fm['llm_ms']:6.0f} | "
                    f"Wall: P={pm['wall_ms']:6.0f} vs F={fm['wall_ms']:6.0f} ({winner} by {abs(wall_diff):.0f}ms)",
                    flush=True,
                )

    print(f"\n=== MEDIAN SUMMARY ({args.trials} TRIALS PER CELL, {round(time.perf_counter() - t0, 1)}s) ===")
    summary: list[dict[str, Any]] = []
    for sc_id, _, _ in SCENARIOS:
        for pid, plabel in PERSONAS:
            rows = [r for r in all_runs if r["scenario"] == sc_id and r["persona"] == pid]
            row_sum = {
                "scenario": sc_id,
                "persona": pid,
                "p_cum_median": int(statistics.median([r["progressive"]["cumulative_tokens"] for r in rows])),
                "f_cum_median": int(statistics.median([r["flat"]["cumulative_tokens"] for r in rows])),
                "cum_red_median_pct": round(statistics.median([r["cum_red_pct"] for r in rows]), 2),
                "p_llm_median_ms": round(statistics.median([r["progressive"]["llm_ms"] for r in rows]), 1),
                "f_llm_median_ms": round(statistics.median([r["flat"]["llm_ms"] for r in rows]), 1),
                "p_mcp_median_ms": round(statistics.median([r["progressive"]["mcp_ms"] for r in rows]), 1),
            }
            summary.append(row_sum)
            print(
                f"{sc_id} | {plabel:19s} | "
                f"CumTok med: P={row_sum['p_cum_median']:6d} vs F={row_sum['f_cum_median']:6d} (-{row_sum['cum_red_median_pct']:.1f}%) | "
                f"LLM med: P={row_sum['p_llm_median_ms']:5.0f}ms vs F={row_sum['f_llm_median_ms']:5.0f}ms | "
                f"MCP med: {row_sum['p_mcp_median_ms']:.0f}ms",
                flush=True,
            )

    if args.out:
        pathlib.Path(args.out).write_text(json.dumps({"summary": summary, "runs": all_runs}, indent=2), encoding="utf-8")
        print(f"Saved raw results to {args.out}")


if __name__ == "__main__":
    main()
