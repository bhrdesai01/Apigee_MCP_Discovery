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

"""Static Anti-Mocking, Hygiene & Domain-Agnostic Gateway Verification Tests."""

from __future__ import annotations

import ast
import pathlib
import re
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent


class TestZeroMockingAndHygiene(unittest.TestCase):
    def test_no_mocked_fallback_telemetry_in_demo_clients(self) -> None:
        demo_files = [
            REPO_ROOT / "demo" / "mcp_client.py",
            REPO_ROOT / "demo" / "agent_runner.py",
            REPO_ROOT / "demo" / "benchmark_consistency.py",
            REPO_ROOT / "demo" / "ui" / "server.py",
        ]
        forbidden_tokens = [
            "mock_success",
            "fake_tokens",
            "dummy_latency",
            "SIMULATED_TELEMETRY",
            "FALLBACK_METRICS",
        ]
        for fpath in demo_files:
            self.assertTrue(fpath.exists(), f"Missing file: {fpath}")
            src = fpath.read_text(encoding="utf-8")
            ast.parse(src, filename=str(fpath))
            for tok in forbidden_tokens:
                self.assertNotIn(tok, src, f"Forbidden mock token '{tok}' in {fpath}")

    def test_no_hardcoded_secrets_or_personal_paths(self) -> None:
        forbidden_patterns = [
            re.compile(r"BEGIN [A-Z ]*PRIVATE KEY"),
            re.compile(r"AIza[0-9A-Za-z\-_]{35}"),
            re.compile(r"ya29\.[0-9A-Za-z\-_]+"),
            re.compile(r"/(?:Users|home)/[a-zA-Z0-9._-]+/"),
        ]
        for fpath in REPO_ROOT.rglob("*"):
            if not fpath.is_file() or "__pycache__" in fpath.parts or ".git" in fpath.parts:
                continue
            if fpath.name.endswith(".json") and "runtime_config" in fpath.name:
                continue
            if fpath.name in {".env", "test_no_mocked_telemetry.py"}:
                continue
            txt = fpath.read_text(encoding="utf-8", errors="ignore")
            for pat in forbidden_patterns:
                m = pat.search(txt)
                self.assertIsNone(
                    m, f"Potential hardcoded secret or personal path '{m.group(0) if m else ''}' in {fpath}"
                )

    def test_gateway_bundle_contains_zero_hardcoded_domains(self) -> None:
        gw_apiproxy = REPO_ROOT / "apigee" / "proxies" / "mcp-poc-gateway" / "apiproxy"
        self.assertTrue(gw_apiproxy.is_dir(), f"Missing checked-in gateway bundle at {gw_apiproxy}")
        forbidden_domain_literals = [
            "mcp-poc-trading",
            "mcp-poc-accounts",
            "mcp-poc-knowledge",
            "/domains/trading",
            "/domains/accounts",
            "/domains/knowledge",
        ]
        for fpath in gw_apiproxy.rglob("*"):
            if not fpath.is_file():
                continue
            content = fpath.read_text(encoding="utf-8")
            for dom_lit in forbidden_domain_literals:
                self.assertNotIn(dom_lit, content, f"Hardcoded domain literal '{dom_lit}' found in {fpath}")
        targets = sorted(t.name for t in (gw_apiproxy / "targets").glob("*.xml"))
        self.assertEqual(
            targets,
            ["domain-https.xml", "domain-local.xml"],
            "Expected domain-agnostic templated TargetEndpoints domain-https.xml and domain-local.xml",
        )

    def test_checked_in_apigee_bundles_are_parameterized(self) -> None:
        required_bundles = [
            REPO_ROOT / "apigee" / "sharedflows" / "sf-mcp-domain-governance" / "sharedflowbundle",
            REPO_ROOT / "apigee" / "proxies" / "mcp-poc-gateway" / "apiproxy",
            REPO_ROOT / "apigee" / "proxies" / "mcp-poc-trading" / "apiproxy",
            REPO_ROOT / "apigee" / "proxies" / "mcp-poc-accounts" / "apiproxy",
            REPO_ROOT / "apigee" / "proxies" / "mcp-poc-knowledge" / "apiproxy",
            REPO_ROOT / "apigee" / "proxies" / "mcp-poc-knowledge-rest-api" / "apiproxy",
        ]
        for bdir in required_bundles:
            self.assertTrue(bdir.is_dir(), f"Missing Apigee bundle directory: {bdir}")

        trading_target = (
            REPO_ROOT / "apigee" / "proxies" / "mcp-poc-trading" / "apiproxy" / "targets" / "default.xml"
        ).read_text(encoding="utf-8")
        accounts_target = (
            REPO_ROOT / "apigee" / "proxies" / "mcp-poc-accounts" / "apiproxy" / "targets" / "default.xml"
        ).read_text(encoding="utf-8")
        knowledge_target = (
            REPO_ROOT / "apigee" / "proxies" / "mcp-poc-knowledge" / "apiproxy" / "targets" / "default.xml"
        ).read_text(encoding="utf-8")
        knowledge_oas = (
            REPO_ROOT
            / "apigee"
            / "proxies"
            / "mcp-poc-knowledge"
            / "apiproxy"
            / "resources"
            / "oas"
            / "knowledge-api-oas.yaml"
        ).read_text(encoding="utf-8")

        self.assertIn("${CLOUD_RUN_URL}", trading_target)
        self.assertIn("${CLOUD_RUN_URL}", accounts_target)
        self.assertIn("${APIGEE_ORG}", knowledge_target)
        self.assertIn("${APIGEE_INGRESS_HOST}", knowledge_oas)


if __name__ == "__main__":
    unittest.main(verbosity=2)
