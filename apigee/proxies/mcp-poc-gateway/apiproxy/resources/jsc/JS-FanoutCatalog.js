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

// Non-blocking parallel fan-out across all downstream MCP servers registered in KVM.
// Uses Apigee httpClient callbacks (never waitForComplete) so scales dynamically to N servers.
var regRaw = context.getVariable("private.domain_registry_json") || "[]";
var registry = [];
try {
  registry = JSON.parse(regRaw);
} catch (e) {
  registry = [];
}

var payload = context.getVariable("mcp.tools_list_payload") || '{"jsonrpc":"2.0","id":1,"method":"tools/list"}';
var hostHdr = context.getVariable("request.header.host") || "";
var baseUrl = context.getVariable("mcp.fanout_base_url") || ("https://" + hostHdr);
var apiKey = context.getVariable("request.header.x-api-key") || "";
var authHdr = context.getVariable("request.header.authorization") || "";

var baseHeaders = {
  "Content-Type": "application/json",
  "x-api-key": apiKey
};
if (authHdr) {
  baseHeaders["Authorization"] = authHdr;
}

var resultsById = {};
var diag = [];
var completed = 0;
var anySuccess = false;
var authFailures = 0;
var transientErrors = 0;
var total = registry.length;

if (total === 0) {
  context.setVariable("mcp.all_domains_unauthorized", "false");
  context.setVariable("mcp.catalog_nonempty", "false");
  context.setVariable("mcp.cached_catalog_json", JSON.stringify({ domain_order: [], domains: {} }));
} else {
  function parseMcpBody(rawText) {
    var trimmed = String(rawText || "").trim();
    if (!trimmed) return null;
    if (trimmed.charAt(0) === "{") {
      return JSON.parse(trimmed);
    }
    // Parse SSE (text/event-stream) frames: extract last JSON data: line
    var lines = trimmed.split(/\r?\n/);
    var lastJson = null;
    for (var li = 0; li < lines.length; li++) {
      var ln = lines[li].trim();
      if (ln.indexOf("data:") === 0) {
        var candidate = ln.substring(5).trim();
        if (candidate && candidate.charAt(0) === "{") {
          try { lastJson = JSON.parse(candidate); } catch (e) {}
        }
      }
    }
    return lastJson;
  }

  function dispatchDomainFanout(domEntry) {
    var url = domEntry.fanout_url || (baseUrl + domEntry.local_path);
    var reqHeaders = {
      "Content-Type": baseHeaders["Content-Type"],
      "Accept": "application/json, text/event-stream",
      "x-api-key": baseHeaders["x-api-key"]
    };
    if (baseHeaders["Authorization"]) {
      reqHeaders["Authorization"] = baseHeaders["Authorization"];
    }
    if (domEntry.fanout_url && hostHdr) {
      reqHeaders["Host"] = hostHdr;
    }
    var reqBody = payload;
    if (domEntry.mcp_protocol_version) {
      reqHeaders["MCP-Protocol-Version"] = domEntry.mcp_protocol_version;
      reqBody = JSON.stringify({
        jsonrpc: "2.0",
        id: 1,
        method: "tools/list",
        params: {
          _meta: {
            "io.modelcontextprotocol/protocolVersion": domEntry.mcp_protocol_version
          }
        }
      });
    }
    var req = new Request(url, "POST", reqHeaders, reqBody);
    httpClient.send(req, function(response, error) {
      if (response) {
        var rawSt = (response.status && response.status.code !== undefined) ? response.status.code : response.status;
        var st = parseInt(String(rawSt), 10);
        var rawContent = response.content ? String(response.content) : "";
        diag.push(domEntry.id + ":" + st);
        if (st === 200 && rawContent) {
          try {
            var parsed = parseMcpBody(rawContent);
            var tools = (parsed && parsed.result && parsed.result.tools) ? parsed.result.tools : [];
            anySuccess = true;
            if (tools.length > 0) {
              resultsById[domEntry.id] = {
                id: domEntry.id,
                title: domEntry.title || domEntry.id,
                description: domEntry.description || "",
                backend_type: domEntry.backend_type || "mcp",
                tools: tools
              };
            }
          } catch (e) {
            transientErrors++;
            diag.push(domEntry.id + ":JSONERR:" + e);
          }
        } else if (st === 401 || st === 403) {
          authFailures++;
        } else {
          transientErrors++;
        }
      } else {
        transientErrors++;
        diag.push(domEntry.id + ":ERR:" + error);
      }
      completed++;
      if (completed === total) {
        context.setVariable("mcp.fanout_diag", diag.join("|"));
        context.setVariable("mcp.fanout_transient_errors", String(transientErrors));
        if (!anySuccess && authFailures === total) {
          context.setVariable("mcp.all_domains_unauthorized", "true");
          context.setVariable("mcp.catalog_nonempty", "false");
        } else {
          var orderedIds = [];
          var orderedDomains = {};
          for (var j = 0; j < registry.length; j++) {
            var rid = registry[j].id;
            if (resultsById[rid]) {
              orderedIds.push(rid);
              orderedDomains[rid] = resultsById[rid];
            }
          }
          context.setVariable("mcp.all_domains_unauthorized", "false");
          // Skip populating the 60s Apigee cache if any domain had a transient error (e.g. 404 during MCP proxy warmup or 5xx).
          context.setVariable("mcp.catalog_nonempty", (orderedIds.length > 0 && transientErrors === 0) ? "true" : "false");
          context.setVariable("mcp.fanout_ran", "true");
          var fullJson = JSON.stringify({
            generated_at_ms: Date.now(),
            domain_order: orderedIds,
            domains: orderedDomains
          });
          context.setVariable("mcp.cached_catalog_json", fullJson);
          // Split into <=180KB chunks to stay safely below Apigee's 256KB per-cache-entry limit.
          var chunkSize = 180000;
          var parts = [];
          for (var offset = 0; offset < fullJson.length; offset += chunkSize) {
            parts.push(fullJson.substring(offset, offset + chunkSize));
          }
          if (parts.length === 0) {
            parts.push("{}");
          }
          if (parts.length <= 4) {
            context.setVariable("mcp.cat_chunk_0", String(parts.length) + "#" + parts[0]);
            for (var c = 1; c < 4; c++) {
              if (c < parts.length) {
                context.setVariable("mcp.cat_chunk_" + c, parts[c]);
                context.setVariable("mcp.cat_has_chunk_" + c, "true");
              } else {
                context.setVariable("mcp.cat_has_chunk_" + c, "false");
              }
            }
          } else {
            context.setVariable("mcp.catalog_nonempty", "false");
          }
        }
      }
    });
  }

  for (var i = 0; i < total; i++) {
    dispatchDomainFanout(registry[i]);
  }
}
