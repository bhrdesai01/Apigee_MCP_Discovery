// Copyright 2026 Google LLC
//
// Licensed under the Apache License, Version 2.0 (the "License");
// you may not use this file except in compliance with the License.
// You may obtain a copy of the License at
//
//     http://www.apache.org/licenses/LICENSE-2.0
//
// Unless required by applicable law or agreed to in writing, software
// distributed under the License is distributed on an "AS IS" BASIS,
// WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
// See the License for the specific language governing permissions and
// limitations under the License.
//
// SPDX-License-Identifier: Apache-2.0

// Resolves <domain>__<tool> against the KVM domain registry and rewrites native JSON-RPC tools/call.
// Reads operation, id, and params.name directly from ParsePayload-MCP flow variables.
var rpcIdRaw = context.getVariable("parsepayload.ParsePayload-MCP.json-rpc.request.id");
var rpcId = rpcIdRaw !== null && rpcIdRaw !== undefined && String(rpcIdRaw) !== "" ? rpcIdRaw : 1;
try {
  var origReqObj = JSON.parse(context.getVariable("request.content") || "{}");
  if (origReqObj && origReqObj.id !== undefined) {
    rpcId = origReqObj.id;
  }
} catch (eId) {}
var operation = context.getVariable("parsepayload.ParsePayload-MCP.operation") || "";
var rawParamName = context.getVariable("parsepayload.ParsePayload-MCP.json-rpc.request.params.name") || "";

var regRaw = context.getVariable("private.domain_registry_json") || "[]";
var registry = [];
try { registry = JSON.parse(regRaw); } catch (e) {}
var regMap = {};
var validIds = [];
for (var i = 0; i < registry.length; i++) {
  regMap[String(registry[i].id).toLowerCase()] = registry[i];
  validIds.push(registry[i].id);
}

var fullToolName = "";
var innerArgs = {};

if (operation === "tools/call/call_tool") {
  fullToolName = String(context.getVariable("mcp.arg.tool_name") || "");
  var innerRaw = context.getVariable("mcp.arg.inner_arguments_json") || "";
  try {
    innerArgs = innerRaw ? JSON.parse(innerRaw) : {};
  } catch (e) {
    try { innerArgs = ((JSON.parse(context.getVariable("request.content") || "{}").params || {}).arguments || {}).arguments || {}; } catch (e2) { innerArgs = {}; }
  }
} else {
  // Flat endpoint direct tools/call/<domain>__<tool>
  fullToolName = String(rawParamName);
  var flatRaw = context.getVariable("mcp.arg.flat_arguments_json") || "";
  try {
    innerArgs = flatRaw ? JSON.parse(flatRaw) : {};
  } catch (e) {
    try { innerArgs = (JSON.parse(context.getVariable("request.content") || "{}").params || {}).arguments || {}; } catch (e2) { innerArgs = {}; }
  }
}

var sepIdx = fullToolName.indexOf("__");
if (sepIdx <= 0) {
  context.setVariable("mcp.route_valid", "false");
  context.setVariable("mcp.route_error_msg", "Tool identifier must use '<domain>__<tool>' namespace format.");
} else {
  var domKey = fullToolName.substring(0, sepIdx).toLowerCase();
  var bareTool = fullToolName.substring(sepIdx + 2);
  var domEntry = regMap[domKey];
  if (!domEntry) {
    context.setVariable("mcp.route_valid", "false");
    context.setVariable("mcp.route_error_msg", "Unknown MCP domain namespace '" + domKey + "'. Registered domains: " + validIds.join(", "));
  } else {
    context.setVariable("mcp.route_valid", "true");
    context.setVariable("mcp.target_local_relpath", String(domEntry.local_path || "").replace(/^\/+/, ""));
    context.setVariable("mcp.target_transport", String(domEntry.transport || "local"));
    var callParams = {
      name: bareTool,
      arguments: innerArgs || {}
    };
    if (domEntry.transport === "https") {
      context.setVariable("request.header.Accept", "application/json, text/event-stream");
    }
    var incomingProto = String(context.getVariable("request.header.MCP-Protocol-Version") || "");
    if (incomingProto) {
      context.setVariable("mcp.client_protocol_version", incomingProto);
    }
    if (domEntry.mcp_protocol_version) {
      callParams._meta = {
        "io.modelcontextprotocol/protocolVersion": domEntry.mcp_protocol_version
      };
      context.setVariable("request.header.MCP-Protocol-Version", domEntry.mcp_protocol_version);
      context.setVariable("request.header.Accept", "application/json, text/event-stream");
    } else if (incomingProto) {
      context.removeVariable("request.header.MCP-Protocol-Version");
    }
    var rewritten = {
      jsonrpc: "2.0",
      id: rpcId,
      method: "tools/call",
      params: callParams
    };
    context.setVariable("request.content", JSON.stringify(rewritten));
    context.setVariable("request.header.Content-Type", "application/json");
  }
}
