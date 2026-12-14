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

"""Standard Single-Connector MCP Client + Vertex AI Agent Loop (Zero Client-Side Discovery Logic).

Connects to a single MCP Streamable HTTP endpoint (`/mcp-poc/v1/mcp`), issues a standard
`initialize` + `tools/list`, passes whatever tools the gateway exposes directly to Vertex AI
(`Gemini Flash` or `Gemini Pro`), and executes standard `tools/call` loops while capturing
live empirical wire telemetry, Apigee governance headers, latencies, and token usage.
"""

from __future__ import annotations

import json
import os
import ssl
import subprocess
import threading
import time
import urllib.error
import urllib.request
from typing import Any


def _resolve_model_id(model_family: str) -> str:
    flash_id = os.environ.get("VERTEX_MODEL_FLASH", "gemini-2.5-flash")
    pro_id = os.environ.get("VERTEX_MODEL_PRO", "gemini-2.5-pro")
    mapping = {
        "Gemini Flash": flash_id,
        "Gemini Pro": pro_id,
        "gemini-flash": flash_id,
        "gemini-pro": pro_id,
    }
    return mapping.get(model_family, model_family)


def _ssl_context() -> ssl.SSLContext | None:
    if os.environ.get("POC_INSECURE_TLS", "false").lower() in ("1", "true", "yes"):
        return ssl._create_unverified_context()
    return None


_ADC_LOCK = threading.Lock()
_ADC_CACHE: tuple[float, str] | None = None


def get_adc_token() -> str:
    global _ADC_CACHE
    now = time.time()
    with _ADC_LOCK:
        if _ADC_CACHE and (now - _ADC_CACHE[0]) < 1800.0:
            return _ADC_CACHE[1]
        tok = subprocess.check_output(
            ["gcloud", "auth", "application-default", "print-access-token"],
            text=True,
        ).strip()
        _ADC_CACHE = (now, tok)
        return tok


def sanitize_schema_for_vertex(schema: Any) -> Any:
    """Normalizes JSON Schema into Vertex AI OpenAPI Schema subset (`parameters`)."""
    if not isinstance(schema, dict):
        return schema
    allowed = {
        "type",
        "format",
        "description",
        "nullable",
        "enum",
        "properties",
        "required",
        "items",
        "minimum",
        "maximum",
        "minItems",
        "maxItems",
        "minLength",
        "maxLength",
        "pattern",
    }
    out: dict[str, Any] = {}
    for k, v in schema.items():
        if k not in allowed:
            continue
        if k == "properties" and isinstance(v, dict):
            out[k] = {pk: sanitize_schema_for_vertex(pv) for pk, pv in v.items()}
        elif k == "items":
            out[k] = sanitize_schema_for_vertex(v)
        else:
            out[k] = v
    if out.get("type") == "object" and "properties" not in out:
        out["properties"] = {}
    return out


class SingleConnectorMCPClient:
    """Standard MCP Streamable HTTP client bound to a single gateway connector URL."""

    def __init__(
        self,
        connector_url: str,
        api_key: str,
        discovery_mode: str = "progressive",
        search_backend: str = "bm25",
    ) -> None:
        base = connector_url.rstrip("/")
        if discovery_mode == "flat" and not base.endswith("-flat"):
            self.connector_url = f"{base}-flat"
        else:
            self.connector_url = base
        self.api_key = api_key
        self.discovery_mode = discovery_mode
        self.search_backend = search_backend
        self._rpc_seq = 0
        self.wire_log: list[dict[str, Any]] = []

    def send_rpc(self, method: str, params: dict[str, Any] | None = None, is_notification: bool = False) -> dict[str, Any]:
        self._rpc_seq += 1
        rpc_payload: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if not is_notification:
            rpc_payload["id"] = self._rpc_seq
        if params is not None:
            rpc_payload["params"] = params

        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "x-api-key": self.api_key,
            "X-MCP-Search-Backend": self.search_backend,
        }
        req_bytes = json.dumps(rpc_payload).encode("utf-8")
        req = urllib.request.Request(self.connector_url, data=req_bytes, headers=headers, method="POST")

        t0 = time.perf_counter()
        http_status = 0
        resp_headers: dict[str, str] = {}
        resp_body_raw = ""
        ctx = _ssl_context()
        try:
            with urllib.request.urlopen(req, timeout=30, context=ctx) as resp:
                http_status = resp.status
                resp_headers = {k: v for k, v in resp.headers.items()}
                resp_body_raw = resp.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            http_status = e.code
            resp_headers = {k: v for k, v in e.headers.items()}
            resp_body_raw = e.read().decode("utf-8")

        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        parsed_resp: Any = None
        if resp_body_raw:
            try:
                parsed_resp = json.loads(resp_body_raw)
            except Exception:
                parsed_resp = {"raw_body": resp_body_raw}

        interesting_headers = {
            k: v
            for k, v in resp_headers.items()
            if k.lower().startswith("x-apigee-") or k.lower().startswith("x-mcp-")
        }

        frame = {
            "seq": self._rpc_seq,
            "method": method,
            "tool_called": (params or {}).get("name") if method == "tools/call" else None,
            "inner_target_tool": (
                ((params or {}).get("arguments") or {}).get("tool_name")
                if method == "tools/call" and (params or {}).get("name") == "call_tool"
                else None
            ),
            "http_status": http_status,
            "latency_ms": latency_ms,
            "request_bytes": len(req_bytes),
            "response_bytes": len(resp_body_raw.encode("utf-8")),
            "apigee_headers": interesting_headers,
            "request": rpc_payload,
            "response": parsed_resp,
        }
        self.wire_log.append(frame)
        return frame


def count_vertex_tokens(
    project: str,
    location: str,
    model_id: str,
    token: str,
    contents: list[dict[str, Any]],
    function_declarations: list[dict[str, Any]],
    system_instruction: str | None = None,
) -> int:
    url = f"https://{location}-aiplatform.googleapis.com/v1/projects/{project}/locations/{location}/publishers/google/models/{model_id}:countTokens"
    body: dict[str, Any] = {"contents": contents}
    if function_declarations:
        body["tools"] = [{"functionDeclarations": function_declarations}]
    if system_instruction:
        body["systemInstruction"] = {"parts": [{"text": system_instruction}]}

    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "x-goog-user-project": project,
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))
        return int(data.get("totalTokens", 0))


def run_single_connector_agent(
    prompt: str,
    connector_url: str,
    api_key: str,
    discovery_mode: str = "progressive",
    search_backend: str = "bm25",
    model_family: str = "Gemini Flash",
    project: str | None = None,
    location: str | None = None,
    max_turns: int = 10,
) -> dict[str, Any]:
    """Runs an end-to-end single-connector MCP session with live Vertex AI tool-calling."""
    vertex_project = project or os.environ.get("VERTEX_PROJECT") or os.environ.get("GCP_PROJECT") or ""
    if not vertex_project:
        raise ValueError("Vertex AI project is required (set VERTEX_PROJECT or GCP_PROJECT).")
    vertex_location = location or os.environ.get("VERTEX_LOCATION", "us-central1")
    model_id = _resolve_model_id(model_family)
    adc_token = get_adc_token()

    mcp = SingleConnectorMCPClient(
        connector_url=connector_url,
        api_key=api_key,
        discovery_mode=discovery_mode,
        search_backend=search_backend,
    )

    # 1. Standard MCP Handshake
    init_frame = mcp.send_rpc(
        "initialize",
        {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "standard-mcp-agent", "version": "1.0.0"}},
    )
    server_instructions = (((init_frame.get("response") or {}).get("result") or {}).get("instructions")) or ""

    # 2. Standard MCP tools/list
    list_frame = mcp.send_rpc("tools/list")
    if list_frame["http_status"] != 200 or not (list_frame.get("response") or {}).get("result"):
        raise RuntimeError(f"MCP tools/list failed: {list_frame}")

    mcp_tools = list_frame["response"]["result"]["tools"]
    fn_decls = [
        {
            "name": t["name"],
            "description": t.get("description", ""),
            "parameters": sanitize_schema_for_vertex(t.get("inputSchema") or {"type": "object", "properties": {}}),
        }
        for t in mcp_tools
    ]

    sys_prompt = (
        "You are an enterprise financial assistant connected to a single governed MCP endpoint. "
        "Use the provided MCP tools to gather accurate live figures and answer concisely. "
        "If part of a multi-part user request cannot be fulfilled because the caller credential lacks tools for that domain or action, "
        "still call all available authorized tools to answer the remaining parts of the request immediately rather than refusing the entire prompt, "
        "and clearly report both the retrieved live data and which parts were unavailable due to caller authorization. "
        "When list_domains reports mutation_tools=0 for a domain or omits a domain entirely, treat write/order mutations or that domain as unauthorized immediately and do not issue search_tools queries for them."
    )
    if server_instructions:
        sys_prompt += f" Gateway note: {server_instructions}"

    contents: list[dict[str, Any]] = [{"role": "user", "parts": [{"text": prompt}]}]

    initial_schema_tokens = count_vertex_tokens(
        project=vertex_project,
        location=vertex_location,
        model_id=model_id,
        token=adc_token,
        contents=contents,
        function_declarations=fn_decls,
        system_instruction=sys_prompt,
    )

    llm_turns: list[dict[str, Any]] = []
    cumulative_prompt_tokens = 0
    cumulative_output_tokens = 0
    final_text = ""

    gen_url = f"https://{vertex_location}-aiplatform.googleapis.com/v1/projects/{vertex_project}/locations/{vertex_location}/publishers/google/models/{model_id}:generateContent"

    for turn_idx in range(1, max_turns + 1):
        req_body: dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": sys_prompt}]},
            "contents": contents,
            "tools": [{"functionDeclarations": fn_decls}],
            "generationConfig": {"temperature": 0.1, "maxOutputTokens": 4096},
        }
        t_llm = time.perf_counter()
        req = urllib.request.Request(
            gen_url,
            data=json.dumps(req_body).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {adc_token}",
                "x-goog-user-project": vertex_project,
                "Content-Type": "application/json",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=60) as resp:
            gen_data = json.loads(resp.read().decode("utf-8"))
        llm_latency_ms = round((time.perf_counter() - t_llm) * 1000.0, 2)

        usage = gen_data.get("usageMetadata") or {}
        p_tok = int(usage.get("promptTokenCount", 0))
        c_tok = int(usage.get("candidatesTokenCount", 0))
        cumulative_prompt_tokens += p_tok
        cumulative_output_tokens += c_tok

        candidates = gen_data.get("candidates") or []
        if not candidates:
            break
        model_content = candidates[0].get("content") or {"role": "model", "parts": []}
        contents.append(model_content)

        parts = model_content.get("parts") or []
        fn_calls = [p["functionCall"] for p in parts if "functionCall" in p]
        text_parts = [p["text"] for p in parts if "text" in p]

        llm_turns.append(
            {
                "turn": turn_idx,
                "prompt_tokens": p_tok,
                "output_tokens": c_tok,
                "latency_ms": llm_latency_ms,
                "function_calls": [{"name": fc.get("name"), "args": fc.get("args")} for fc in fn_calls],
                "text": "\n".join(text_parts).strip(),
            }
        )

        if not fn_calls:
            final_text = "\n".join(text_parts).strip()
            break

        fn_response_parts: list[dict[str, Any]] = []
        valid_tool_names = {t["name"] for t in mcp_tools}
        for fc in fn_calls:
            fc_name = fc["name"]
            fc_args = dict(fc.get("args") or {})
            if fc_name not in valid_tool_names:
                fn_response_parts.append(
                    {
                        "functionResponse": {
                            "name": fc_name,
                            "response": {
                                "error": f"Unknown tool '{fc_name}'. Call ONLY tools declared in tools/list: {sorted(valid_tool_names)[:10]}",
                            },
                        }
                    }
                )
                continue
            if fc_name == "search_tools" and search_backend == "apihub":
                fc_args.setdefault("search_backend", "apihub")

            rpc_frame = mcp.send_rpc("tools/call", {"name": fc_name, "arguments": fc_args})
            rpc_resp = rpc_frame.get("response") or {}

            if rpc_frame["http_status"] in (401, 403) or "error" in rpc_resp:
                tool_output: dict[str, Any] = {
                    "authorization_blocked": True,
                    "http_status": rpc_frame["http_status"],
                    "apigee_headers": rpc_frame["apigee_headers"],
                    "error": rpc_resp.get("error") or rpc_resp,
                }
            else:
                res_obj = rpc_resp.get("result") or {}
                if "structuredContent" in res_obj:
                    tool_output = res_obj["structuredContent"]
                else:
                    content_arr = res_obj.get("content") or []
                    txt = content_arr[0].get("text", "{}") if content_arr else "{}"
                    try:
                        tool_output = json.loads(txt)
                    except Exception:
                        tool_output = {"text": txt}

            fn_response_parts.append(
                {
                    "functionResponse": {
                        "name": fc_name,
                        "response": tool_output,
                    }
                }
            )

        contents.append({"role": "user", "parts": fn_response_parts})

    llm_wall_ms = round(sum(t["latency_ms"] for t in llm_turns), 2)
    mcp_wall_ms = round(sum(f["latency_ms"] for f in mcp.wire_log), 2)
    total_wall_ms = round(llm_wall_ms + mcp_wall_ms, 2)
    return {
        "discovery_mode": discovery_mode,
        "search_backend": search_backend,
        "model_family": model_family,
        "connector_url": connector_url,
        "tools_exposed_on_list": len(mcp_tools),
        "tools_list_wire_bytes": list_frame["response_bytes"],
        "turn1_schema_and_prompt_tokens": initial_schema_tokens,
        "cumulative_prompt_tokens": cumulative_prompt_tokens,
        "cumulative_output_tokens": cumulative_output_tokens,
        "llm_turn_count": len(llm_turns),
        "mcp_rpc_count": len(mcp.wire_log),
        "llm_wall_ms": llm_wall_ms,
        "mcp_wall_ms": mcp_wall_ms,
        "total_wall_ms": total_wall_ms,
        "final_answer": final_text,
        "llm_turns": llm_turns,
        "wire_log": mcp.wire_log,
    }
