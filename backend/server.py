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

"""Multi-Domain Synthetic Brokerage MCP Backend Server (Streamable HTTP JSON-RPC 2.0).

Exposes three isolated MCP domain servers over a single lightweight container/process:
  - POST /trading/mcp    (96 tools: 68 read-only + 28 mutation)
  - POST /accounts/mcp   (16 tools: 10 read-only + 6 mutation)
  - POST /knowledge/mcp  (12 tools: 12 read-only)
  - GET  /healthz        (Readiness & catalog summary)

Supports both stateful (`initialize` + `notifications/initialized`) and stateless
(`server/discover`, MCP 2026-07-28) JSON-RPC 2.0 handshakes, `ping`, `tools/list`,
and `tools/call`. Uses pure Python 3 standard library for zero external dependencies,
instant local startup, and <150ms Cloud Run cold starts.
"""

from __future__ import annotations

import hmac
import json
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlparse

from catalogs import (
    build_accounts_catalog,
    build_knowledge_catalog,
    build_trading_catalog,
    execute_accounts_tool,
    execute_knowledge_tool,
    execute_trading_tool,
)

DOMAIN_CONFIGS: dict[str, dict[str, Any]] = {
    "trading": {
        "server_name": "brokerage-trading-mcp",
        "title": "Retail & Derivatives Trading MCP Server",
        "version": "1.0.0",
        "tools_internal": build_trading_catalog(),
        "executor": execute_trading_tool,
    },
    "accounts": {
        "server_name": "brokerage-accounts-mcp",
        "title": "Account Servicing & Money Movement MCP Server",
        "version": "1.0.0",
        "tools_internal": build_accounts_catalog(),
        "executor": execute_accounts_tool,
    },
    "knowledge": {
        "server_name": "brokerage-knowledge-mcp",
        "title": "Margin, Settlement & Policy Knowledge MCP Server",
        "version": "1.0.0",
        "tools_internal": build_knowledge_catalog(),
        "executor": execute_knowledge_tool,
    },
}

# Precompute wire-format MCP tool definitions per domain
for _domain, _cfg in DOMAIN_CONFIGS.items():
    _wire_tools: list[dict[str, Any]] = []
    _tool_map: dict[str, dict[str, Any]] = {}
    for _t in _cfg["tools_internal"]:
        _wire = {
            "name": _t["name"],
            "description": _t["description"],
            "inputSchema": _t["inputSchema"],
            "annotations": {
                "title": _t["name"].replace("_", " ").title(),
                "category": _t["category"],
                "readOnlyHint": not _t["is_mutation"],
                "destructiveHint": bool(_t["is_mutation"]),
                "openWorldHint": False,
            },
        }
        _wire_tools.append(_wire)
        _tool_map[_t["name"]] = _t
    _cfg["wire_tools"] = _wire_tools
    _cfg["tool_map"] = _tool_map

GATEWAY_SHARED_SECRET = os.environ.get("BACKEND_GATEWAY_TOKEN", "").strip()


def handle_mcp_rpc(domain: str, rpc: dict[str, Any]) -> tuple[int, dict[str, Any] | None]:
    """Processes a single JSON-RPC 2.0 MCP message for the target domain."""
    cfg = DOMAIN_CONFIGS[domain]
    req_id = rpc.get("id")
    method = rpc.get("method", "")
    params = rpc.get("params") or {}

    if rpc.get("jsonrpc") != "2.0" or not isinstance(method, str):
        return 400, {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32600, "message": "Invalid JSON-RPC 2.0 request envelope"},
        }

    # Notifications (no id) -> 202 Accepted with no body
    if method.startswith("notifications/") and req_id is None:
        return 202, None

    if method == "ping":
        return 200, {"jsonrpc": "2.0", "id": req_id, "result": {}}

    if method in ("initialize", "server/discover"):
        requested_version = params.get("protocolVersion") or "2025-06-18"
        return 200, {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": requested_version,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {
                    "name": cfg["server_name"],
                    "title": cfg["title"],
                    "version": cfg["version"],
                },
            },
        }

    if method == "tools/list":
        return 200, {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"tools": cfg["wire_tools"]},
        }

    if method == "tools/call":
        tool_name = params.get("name")
        arguments = params.get("arguments") or {}
        if not tool_name or tool_name not in cfg["tool_map"]:
            return 200, {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {
                    "code": -32602,
                    "message": f"Unknown tool '{tool_name}' on domain '{domain}'",
                },
            }
        output = cfg["executor"](tool_name, arguments)
        return 200, {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "content": [{"type": "text", "text": json.dumps(output, indent=2)}],
                "structuredContent": output,
                "isError": False,
            },
        }

    return 200, {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method '{method}' not found"},
    }


class MCPRequestHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args: Any) -> None:
        # Concise structured stdout log for Cloud Run & local debugging
        print(f"[MCP-BACKEND] {self.command} {self.path} -> {fmt % args}", flush=True)

    def _send_json(self, status: int, payload: Any, extra_headers: dict[str, str] | None = None) -> None:
        raw = b"" if payload is None else json.dumps(payload).encode("utf-8")
        self.send_response(status)
        if payload is not None:
            self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        if raw:
            self.wfile.write(raw)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path in ("/", "/healthz"):
            summary = {
                "status": "ok",
                "service": "multi-domain-financial-mcp-backend",
                "domains": {
                    d: {
                        "endpoint": f"/{d}/mcp",
                        "total_tools": len(c["tools_internal"]),
                        "read_only_tools": sum(1 for t in c["tools_internal"] if not t["is_mutation"]),
                        "mutation_tools": sum(1 for t in c["tools_internal"] if t["is_mutation"]),
                    }
                    for d, c in DOMAIN_CONFIGS.items()
                },
                "total_tools": sum(len(c["tools_internal"]) for c in DOMAIN_CONFIGS.values()),
            }
            self._send_json(200, summary)
            return
        self._send_json(404, {"error": "Not found; POST JSON-RPC 2.0 to /{trading|accounts|knowledge}/mcp"})

    def do_POST(self) -> None:
        t0 = time.perf_counter()
        parsed = urlparse(self.path)
        parts = [p for p in parsed.path.split("/") if p]
        if len(parts) != 2 or parts[1] != "mcp" or parts[0] not in DOMAIN_CONFIGS:
            self._send_json(404, {"error": f"Unknown MCP route '{parsed.path}'"})
            return

        domain = parts[0]

        if GATEWAY_SHARED_SECRET:
            supplied = self.headers.get("X-Backend-Gateway-Token", "")
            if not hmac.compare_digest(supplied, GATEWAY_SHARED_SECRET):
                self._send_json(
                    403,
                    {"error": "Direct backend access forbidden; traffic must traverse Apigee MCP Gateway"},
                )
                return

        content_len = int(self.headers.get("Content-Length", "0"))
        body_bytes = self.rfile.read(content_len) if content_len > 0 else b""
        try:
            payload = json.loads(body_bytes.decode("utf-8"))
        except Exception:
            self._send_json(
                400,
                {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}},
            )
            return

        status, resp_obj = handle_mcp_rpc(domain, payload)
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        self._send_json(
            status,
            resp_obj,
            extra_headers={
                "X-MCP-Backend-Domain": domain,
                "X-MCP-Backend-Latency-Ms": str(elapsed_ms),
            },
        )


def run_server(host: str = "0.0.0.0", port: int | None = None) -> None:
    listen_port = port or int(os.environ.get("PORT", "8080"))
    httpd = ThreadingHTTPServer((host, listen_port), MCPRequestHandler)
    print(f"Multi-Domain Financial MCP Backend listening on http://{host}:{listen_port}", flush=True)
    httpd.serve_forever()


if __name__ == "__main__":
    run_server()
