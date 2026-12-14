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

// Normalizes SSE (text/event-stream) MCP responses into clean JSON-RPC 2.0 application/json,
// and injects structuredContent when a downstream MCP Discovery Proxy returns JSON text in content[0].text.
var raw = String(context.getVariable("response.content") || "").trim();
if (raw) {
  var jsonStr = raw;
  if (raw.charAt(0) !== "{") {
    var lines = raw.split(/\r?\n/);
    for (var i = 0; i < lines.length; i++) {
      var ln = lines[i].trim();
      if (ln.indexOf("data:") === 0) {
        var cand = ln.substring(5).trim();
        if (cand && cand.charAt(0) === "{") {
          jsonStr = cand;
        }
      }
    }
  }
  try {
    var obj = JSON.parse(jsonStr);
    if (obj && obj.result && !obj.result.structuredContent && obj.result.content && obj.result.content.length > 0) {
      var firstTxt = obj.result.content[0] && obj.result.content[0].text;
      if (typeof firstTxt === "string" && firstTxt.trim().charAt(0) === "{") {
        try { obj.result.structuredContent = JSON.parse(firstTxt); } catch (e2) {}
      }
    }
    context.setVariable("response.content", JSON.stringify(obj));
    context.setVariable("response.header.Content-Type", "application/json; charset=utf-8");
  } catch (e) {}
}
