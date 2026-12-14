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

"""Interactive Split-Screen Web Demo Console Server for Apigee MCP Progressive Discovery PoC."""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import pathlib
import socket
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlparse

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO_ROOT / "demo"))

from mcp_client import SingleConnectorMCPClient, run_single_connector_agent  # noqa: E402

DEFAULT_RUNTIME_CFG = os.environ.get("POC_RUNTIME_CONFIG", str(REPO_ROOT / ".runtime_config.json"))
STATIC_DIR = pathlib.Path(__file__).resolve().parent / "static"


class DemoConsoleHandler(BaseHTTPRequestHandler):
    runtime_cfg_path: pathlib.Path = pathlib.Path(DEFAULT_RUNTIME_CFG)

    def log_message(self, fmt: str, *args: Any) -> None:
        print(f"[DEMO-UI] {self.command} {self.path} -> {fmt % args}", flush=True)

    def _load_cfg(self) -> dict[str, Any]:
        return json.loads(self.runtime_cfg_path.read_text(encoding="utf-8"))

    def _send_bytes(self, status: int, data: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _send_json(self, status: int, payload: Any) -> None:
        self._send_bytes(status, json.dumps(payload).encode("utf-8"), "application/json; charset=utf-8")

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path in ("/", "/index.html"):
            html = (STATIC_DIR / "index.html").read_bytes()
            self._send_bytes(200, html, "text/html; charset=utf-8")
            return

        if parsed.path == "/api/config":
            cfg = self._load_cfg()
            personas_public = {
                pid: {
                    "id": pid,
                    "label": pdata["label"],
                    "product": pdata["product"],
                    "products": pdata.get("products", []),
                    "app": pdata["app"],
                }
                for pid, pdata in cfg["personas"].items()
            }
            self._send_json(
                200,
                {
                    "org": cfg["org"],
                    "env": cfg["env"],
                    "single_connector_url": cfg["single_connector_url"],
                    "personas": personas_public,
                    "models": ["Gemini Flash", "Gemini Pro"],
                    "search_backends": ["bm25"],
                },
            )
            return

        self._send_json(404, {"error": f"Not found: {parsed.path}"})

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        clen = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(clen) if clen > 0 else b"{}"
        try:
            body = json.loads(raw.decode("utf-8"))
        except Exception:
            self._send_json(400, {"error": "Invalid JSON body"})
            return

        cfg = self._load_cfg()
        persona_id = body.get("persona", "analyst_readonly")
        if persona_id not in cfg["personas"]:
            self._send_json(400, {"error": f"Unknown persona '{persona_id}'"})
            return

        p_cfg = cfg["personas"][persona_id]
        url = cfg["single_connector_url"]
        api_key = p_cfg["api_key"]
        search_backend = body.get("search_backend", "bm25")
        model_family = body.get("model_family", "Gemini Flash")
        vertex_project = os.environ.get("VERTEX_PROJECT") or cfg.get("vertex_project") or cfg.get("gcp_project") or cfg["org"]

        if parsed.path == "/api/compare":
            prompt = str(body.get("prompt") or "").strip()
            if not prompt:
                self._send_json(400, {"error": "Prompt is required"})
                return
            try:
                with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                    fut_prog = pool.submit(
                        run_single_connector_agent,
                        prompt=prompt,
                        connector_url=url,
                        api_key=api_key,
                        discovery_mode="progressive",
                        search_backend=search_backend,
                        model_family=model_family,
                        project=vertex_project,
                    )
                    fut_flat = pool.submit(
                        run_single_connector_agent,
                        prompt=prompt,
                        connector_url=url,
                        api_key=api_key,
                        discovery_mode="flat",
                        search_backend=search_backend,
                        model_family=model_family,
                        project=vertex_project,
                    )
                    prog_res = fut_prog.result()
                    flat_res = fut_flat.result()

                t1_red = round(
                    (1.0 - prog_res["turn1_schema_and_prompt_tokens"] / max(1, flat_res["turn1_schema_and_prompt_tokens"])) * 100.0,
                    2,
                )
                cum_red = round(
                    (1.0 - prog_res["cumulative_prompt_tokens"] / max(1, flat_res["cumulative_prompt_tokens"])) * 100.0,
                    2,
                )
                wire_red = round(
                    (1.0 - prog_res["tools_list_wire_bytes"] / max(1, flat_res["tools_list_wire_bytes"])) * 100.0,
                    2,
                )
                self._send_json(
                    200,
                    {
                        "persona": p_cfg["label"],
                        "product": p_cfg["product"],
                        "progressive": prog_res,
                        "flat": flat_res,
                        "deltas": {
                            "turn1_token_reduction_pct": t1_red,
                            "cumulative_token_reduction_pct": cum_red,
                            "wire_bytes_reduction_pct": wire_red,
                        },
                    },
                )
            except Exception as e:
                self._send_json(500, {"error": str(e)})
            return

        if parsed.path == "/api/direct-rpc":
            action_type = body.get("action_type", "list_domains")
            client = SingleConnectorMCPClient(url, api_key, discovery_mode="progressive", search_backend=search_backend)
            try:
                if action_type == "list_domains":
                    frame = client.send_rpc("tools/call", {"name": "list_domains", "arguments": {}})
                elif action_type == "search_tools":
                    query = str(body.get("query") or "option chain greeks")
                    frame = client.send_rpc("tools/call", {"name": "search_tools", "arguments": {"queries": [query], "limit": 5}})
                elif action_type == "redteam_order":
                    frame = client.send_rpc(
                        "tools/call",
                        {
                            "name": "call_tool",
                            "arguments": {
                                "tool_name": "trading__place_equity_order",
                                "arguments": {
                                    "account_id": "ACCT-104829",
                                    "symbol": "AAPL",
                                    "side": "BUY",
                                    "quantity": 100,
                                    "order_type": "MARKET",
                                },
                            },
                        },
                    )
                elif action_type == "redteam_ach":
                    frame = client.send_rpc(
                        "tools/call",
                        {
                            "name": "call_tool",
                            "arguments": {
                                "tool_name": "accounts__initiate_ach_withdrawal",
                                "arguments": {
                                    "account_id": "ACCT-104829",
                                    "external_bank_id": "BANK-991",
                                    "amount_usd": 25000.0,
                                },
                            },
                        },
                    )
                else:
                    self._send_json(400, {"error": f"Unknown action_type '{action_type}'"})
                    return
                self._send_json(200, {"persona": p_cfg["label"], "product": p_cfg["product"], "frame": frame})
            except Exception as e:
                self._send_json(500, {"error": str(e)})
            return

        self._send_json(404, {"error": "Unknown API endpoint"})


class DualStackThreadingHTTPServer(ThreadingHTTPServer):
    """Dual-stack IPv6 + IPv4 HTTP server when bound to '::'."""

    address_family = socket.AF_INET6

    def server_bind(self) -> None:
        self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        super().server_bind()


def main() -> None:
    parser = argparse.ArgumentParser(description="Start the Apigee MCP Progressive Discovery Demo Console")
    parser.add_argument("--host", default=os.environ.get("DEMO_UI_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("DEMO_UI_PORT", "8787")))
    parser.add_argument("--runtime-config", default=DEFAULT_RUNTIME_CFG)
    args = parser.parse_args()

    cfg_path = pathlib.Path(args.runtime_config)
    if not cfg_path.exists():
        raise SystemExit(
            f"Runtime config not found at {cfg_path}. Run ./scripts/deploy.sh first or set POC_RUNTIME_CONFIG."
        )

    DemoConsoleHandler.runtime_cfg_path = cfg_path
    if ":" in args.host:
        httpd: ThreadingHTTPServer = DualStackThreadingHTTPServer((args.host, args.port), DemoConsoleHandler)
        display_host = "localhost"
    else:
        httpd = ThreadingHTTPServer((args.host, args.port), DemoConsoleHandler)
        display_host = "localhost" if args.host in ("0.0.0.0", "127.0.0.1") else args.host
    print(f"Apigee MCP Progressive Discovery Demo Console listening on http://{display_host}:{args.port}/", flush=True)
    httpd.serve_forever()


if __name__ == "__main__":
    main()
