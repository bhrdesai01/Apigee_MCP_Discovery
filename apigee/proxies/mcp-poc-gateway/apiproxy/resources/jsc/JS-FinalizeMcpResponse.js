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

// Preserves exact JSON-RPC id type (number vs string) and negotiates MCP 2026-07-28 (server/discover)
// alongside legacy stateful versions (2025-03-26 / 2025-06-18) so standard clients like MCP Inspector
// and Claude connect cleanly out of the box.
var verb = String(context.getVariable("request.verb") || "").toUpperCase();
if (verb === "POST") {
  var reqRaw = String(context.getVariable("request.content") || "").trim();
  var respRaw = String(context.getVariable("response.content") || "").trim();
  if (reqRaw && respRaw && respRaw.charAt(0) === "{") {
    try {
      var reqObj = JSON.parse(reqRaw);
      var respObj = JSON.parse(respRaw);
      if (reqObj && reqObj.id !== undefined && respObj && typeof respObj === "object") {
        respObj.id = reqObj.id;
      }
      var method = String((reqObj && reqObj.method) || "");
      var params = (reqObj && reqObj.params) || {};
      var meta = params._meta || {};
      var hdrProto = String(context.getVariable("mcp.client_protocol_version") || context.getVariable("request.header.MCP-Protocol-Version") || "");
      var reqProto = String(params.protocolVersion || meta["io.modelcontextprotocol/protocolVersion"] || hdrProto || "");
      if (respObj && respObj.result && typeof respObj.result === "object") {
        if (method === "server/discover") {
          var versions = ["2026-07-28", "2025-06-18", "2025-03-26"];
          respObj.result.resultType = "complete";
          respObj.result.protocolVersion = "2026-07-28";
          respObj.result.protocolVersions = versions;
          respObj.result.supportedVersions = versions;
          respObj.result.ttlMs = 60000;
          respObj.result.cacheScope = "public";
          if (respObj.result.serverInfo) {
            respObj.result._meta = respObj.result._meta || {};
            respObj.result._meta["io.modelcontextprotocol/serverInfo"] = respObj.result.serverInfo;
          }
        } else if (method === "initialize") {
          respObj.result.protocolVersion = reqProto || "2025-06-18";
        } else if (reqProto === "2026-07-28") {
          if (!respObj.result.resultType) {
            respObj.result.resultType = "complete";
          }
          if (method === "tools/list") {
            if (respObj.result.ttlMs === undefined) respObj.result.ttlMs = 60000;
            if (!respObj.result.cacheScope) respObj.result.cacheScope = "private";
          }
        }
      }
      context.setVariable("response.content", JSON.stringify(respObj));
    } catch (e) {}
  }
}
