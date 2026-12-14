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

"""Live End-to-End Integration & Zero-Trust RBAC Verification Suite on Apigee."""

from __future__ import annotations

import json
import os
import pathlib
import sys
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "demo"))

from mcp_client import SingleConnectorMCPClient  # noqa: E402

RUNTIME_CFG_PATH = os.environ.get("POC_RUNTIME_CONFIG", str(REPO_ROOT / ".runtime_config.json"))


class TestLiveApigeeProgressiveDiscoveryAndRBAC(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cfg_path = pathlib.Path(RUNTIME_CFG_PATH)
        if not cfg_path.exists():
            raise RuntimeError(f"Runtime config not found at {cfg_path}. Run ./scripts/deploy.sh or set POC_RUNTIME_CONFIG.")
        cls.cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        cls.url = cls.cfg["single_connector_url"]
        cls.analyst_key = cls.cfg["personas"]["analyst_readonly"]["api_key"]
        cls.advisor_key = cls.cfg["personas"]["advisor_full"]["api_key"]

    def test_01_progressive_tools_list_exposes_exactly_3_meta_tools(self) -> None:
        client = SingleConnectorMCPClient(self.url, self.analyst_key, discovery_mode="progressive")
        frame = client.send_rpc("tools/list")
        self.assertEqual(frame["http_status"], 200, frame)
        tools = frame["response"]["result"]["tools"]
        names = [t["name"] for t in tools]
        self.assertEqual(names, ["list_domains", "search_tools", "call_tool"])
        self.assertLess(frame["response_bytes"], 3500)

    def test_02_flat_mode_exposes_80_tools_for_analyst_and_124_for_advisor(self) -> None:
        analyst_flat = SingleConnectorMCPClient(self.url, self.analyst_key, discovery_mode="flat")
        f_an = analyst_flat.send_rpc("tools/list")
        self.assertEqual(f_an["http_status"], 200)
        an_tools = f_an["response"]["result"]["tools"]
        self.assertEqual(len(an_tools), 80, f"Analyst should see 68 trading + 12 knowledge = 80 tools, got {len(an_tools)}")

        advisor_flat = SingleConnectorMCPClient(self.url, self.advisor_key, discovery_mode="flat")
        f_ad = advisor_flat.send_rpc("tools/list")
        self.assertEqual(f_ad["http_status"], 200)
        ad_tools = f_ad["response"]["result"]["tools"]
        self.assertEqual(len(ad_tools), 124, f"Advisor should see 96 + 16 + 12 = 124 tools, got {len(ad_tools)}")

    def test_03_list_domains_filters_unauthorized_domains_and_counts(self) -> None:
        analyst = SingleConnectorMCPClient(self.url, self.analyst_key, discovery_mode="progressive")
        f_an = analyst.send_rpc("tools/call", {"name": "list_domains", "arguments": {}})
        self.assertEqual(f_an["http_status"], 200)
        an_sc = f_an["response"]["result"]["structuredContent"]
        an_domains = {d["domain"]: d["authorized_tool_count"] for d in an_sc["domains"]}
        self.assertEqual(an_domains, {"trading": 68, "knowledge": 12})
        self.assertNotIn("accounts", an_domains)

        advisor = SingleConnectorMCPClient(self.url, self.advisor_key, discovery_mode="progressive")
        f_ad = advisor.send_rpc("tools/call", {"name": "list_domains", "arguments": {}})
        self.assertEqual(f_ad["http_status"], 200)
        ad_sc = f_ad["response"]["result"]["structuredContent"]
        ad_domains = {d["domain"]: d["authorized_tool_count"] for d in ad_sc["domains"]}
        self.assertEqual(ad_domains, {"trading": 96, "accounts": 16, "knowledge": 12})

    def test_04_search_tools_bm25_and_chunked_cache_hit_both_personas(self) -> None:
        client = SingleConnectorMCPClient(self.url, self.analyst_key, discovery_mode="progressive", search_backend="bm25")
        f1 = client.send_rpc("tools/call", {"name": "search_tools", "arguments": {"query": "option chain greeks", "limit": 5}})
        self.assertEqual(f1["http_status"], 200)
        sc1 = f1["response"]["result"]["structuredContent"]
        returned_names = [t["tool_name"] for t in sc1["tools"]]
        self.assertIn("trading__get_option_chain", returned_names)
        f2 = client.send_rpc("tools/call", {"name": "search_tools", "arguments": {"query": "pattern day trading margin", "limit": 3}})
        self.assertEqual(f2["response"]["result"]["structuredContent"]["cache_status"], "HIT")

        adv = SingleConnectorMCPClient(self.url, self.advisor_key, discovery_mode="progressive", search_backend="bm25")
        adv.send_rpc("tools/call", {"name": "list_domains", "arguments": {}})
        f_adv = adv.send_rpc(
            "tools/call",
            {
                "name": "search_tools",
                "arguments": {
                    "queries": [
                        "accounts:household accounts balances",
                        "trading:option chain greeks",
                    ],
                    "limit": 3,
                },
            },
        )
        self.assertEqual(f_adv["http_status"], 200)
        sc_adv = f_adv["response"]["result"]["structuredContent"]
        self.assertEqual(sc_adv["cache_status"], "HIT", f"Expected chunked cache HIT for 124-tool Advisor catalog, got {sc_adv}")
        self.assertEqual(sc_adv["queries_executed"], 2)
        adv_names = [t["tool_name"] for t in sc_adv["tools"]]
        self.assertIn("accounts__list_household_accounts", adv_names)
        self.assertIn("trading__get_option_chain", adv_names)

    def test_05_zero_trust_rbac_blocks_hidden_mutation_and_allows_advisor(self) -> None:
        analyst = SingleConnectorMCPClient(self.url, self.analyst_key, discovery_mode="progressive")
        ok = analyst.send_rpc(
            "tools/call",
            {
                "name": "call_tool",
                "arguments": {
                    "tool_name": "trading__get_option_chain",
                    "arguments": {"symbol": "AAPL", "expiration_date": "2026-12-18"},
                },
            },
        )
        self.assertEqual(ok["http_status"], 200)
        self.assertIn("calls", ok["response"]["result"]["structuredContent"])

        blocked_trade = analyst.send_rpc(
            "tools/call",
            {
                "name": "call_tool",
                "arguments": {
                    "tool_name": "trading__place_equity_order",
                    "arguments": {"account_id": "ACCT-104829", "symbol": "AAPL", "side": "BUY", "quantity": 10, "order_type": "MARKET"},
                },
            },
        )
        self.assertIn(blocked_trade["http_status"], (401, 403))
        self.assertIn("error", blocked_trade["response"])

        blocked_acct = analyst.send_rpc(
            "tools/call",
            {
                "name": "call_tool",
                "arguments": {
                    "tool_name": "accounts__get_account_balances",
                    "arguments": {"account_id": "ACCT-104829"},
                },
            },
        )
        self.assertIn(blocked_acct["http_status"], (401, 403))

        advisor = SingleConnectorMCPClient(self.url, self.advisor_key, discovery_mode="progressive")
        adv_acct = advisor.send_rpc(
            "tools/call",
            {
                "name": "call_tool",
                "arguments": {
                    "tool_name": "accounts__get_account_balances",
                    "arguments": {"account_id": "ACCT-104829"},
                },
            },
        )
        self.assertEqual(adv_acct["http_status"], 200)
        self.assertEqual(adv_acct["response"]["result"]["structuredContent"]["net_liquidating_value_usd"], 642890.50)

        adv_order = advisor.send_rpc(
            "tools/call",
            {
                "name": "call_tool",
                "arguments": {
                    "tool_name": "trading__place_covered_call_order",
                    "arguments": {
                        "account_id": "ACCT-104829",
                        "symbol": "AAPL",
                        "expiration_date": "2026-12-18",
                        "short_call_strike": 235,
                        "contracts": 1,
                        "limit_credit": 3.80,
                    },
                },
            },
        )
        self.assertEqual(adv_order["http_status"], 200)
        self.assertEqual(adv_order["response"]["result"]["structuredContent"]["status"], "ACCEPTED_WORKING")

    def test_06_knowledge_via_apigee_mcp_discovery_proxy_and_mock_rest(self) -> None:
        analyst = SingleConnectorMCPClient(self.url, self.analyst_key, discovery_mode="progressive")
        ld = analyst.send_rpc("tools/call", {"name": "list_domains", "arguments": {}})
        self.assertEqual(ld["http_status"], 200)
        domains_by_id = {d["domain"]: d for d in ld["response"]["result"]["structuredContent"]["domains"]}
        self.assertEqual(domains_by_id["knowledge"]["backend_type"], "apigee-mcp-discovery-proxy")
        self.assertEqual(domains_by_id["knowledge"]["read_only_tools"], 12)
        self.assertEqual(domains_by_id["knowledge"]["mutation_tools"], 0)
        self.assertEqual(domains_by_id["trading"]["backend_type"], "cloud-run-mcp")

        k_call = analyst.send_rpc(
            "tools/call",
            {
                "name": "call_tool",
                "arguments": {
                    "tool_name": "knowledge__get_option_approval_level_rules",
                    "arguments": {"approval_tier": "TIER_0_COVERED"},
                },
            },
        )
        self.assertEqual(k_call["http_status"], 200, k_call)
        sc = k_call["response"]["result"]["structuredContent"]
        self.assertEqual(sc["backend_source"], "apigee-mcp-discovery-proxy -> apigee-mock-rest-api")
        self.assertEqual(sc["tiers"][0]["tier"], "TIER_0_COVERED")

        flat = SingleConnectorMCPClient(self.url, self.analyst_key, discovery_mode="flat")
        k_flat = flat.send_rpc(
            "tools/call",
            {
                "name": "knowledge__search_margin_policy_handbook",
                "arguments": {"query": "pattern day trading covered call"},
            },
        )
        self.assertEqual(k_flat["http_status"], 200, k_flat)
        sc_flat = k_flat["response"]["result"]["structuredContent"]
        self.assertEqual(sc_flat["backend_source"], "apigee-mcp-discovery-proxy -> apigee-mock-rest-api")
        self.assertIn("FINRA Rule 4210", sc_flat["summary"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
