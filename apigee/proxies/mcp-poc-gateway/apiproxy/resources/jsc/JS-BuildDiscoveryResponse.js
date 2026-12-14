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

// Formats list_domains, in-Apigee BM25 search_tools, or flat tools/list from chunked Apigee Cache.
// Uses ParsePayload-MCP and ExtractVariables flow variables (zero control-plane runtime dependencies).
var operation = context.getVariable("parsepayload.ParsePayload-MCP.operation") || "";
var rpcId = context.getVariable("parsepayload.ParsePayload-MCP.json-rpc.request.id") || "1";

var fanoutRan = String(context.getVariable("mcp.fanout_ran") || "") === "true";
var cacheStatus = fanoutRan ? "MISS" : "HIT";
context.setVariable("mcp.cache_status", cacheStatus);

var catRaw = context.getVariable("mcp.cached_catalog_json") || "";
if (!catRaw) {
  var c0 = String(context.getVariable("mcp.cat_chunk_0") || "");
  var sepIdx = c0.indexOf("#");
  if (sepIdx > 0) {
    var expected = parseInt(c0.substring(0, sepIdx), 10) || 1;
    var assembled = c0.substring(sepIdx + 1);
    for (var ci = 1; ci < expected; ci++) {
      assembled += String(context.getVariable("mcp.cat_chunk_" + ci) || "");
    }
    catRaw = assembled;
  } else {
    catRaw = c0;
  }
}

var catalog = { domain_order: [], domains: {} };
try { catalog = JSON.parse(catRaw || "{}"); } catch (e) {}

var domainsObj = catalog.domains || {};
var domainOrder = catalog.domain_order || Object.keys(domainsObj);

function sendJson(status, obj) {
  context.setVariable("response.status.code", status);
  context.setVariable("response.header.Content-Type", "application/json; charset=utf-8");
  context.setVariable("response.content", JSON.stringify(obj));
}

if (operation === "tools/list") {
  // Used exclusively by the /mcp-poc/v1/mcp-flat benchmark baseline endpoint
  var flatTools = [];
  for (var dIdx = 0; dIdx < domainOrder.length; dIdx++) {
    var dk = domainOrder[dIdx];
    if (!domainsObj[dk]) continue;
    var dTools = domainsObj[dk].tools || [];
    for (var tIdx = 0; tIdx < dTools.length; tIdx++) {
      var t = dTools[tIdx];
      flatTools.push({
        name: dk + "__" + t.name,
        description: "[" + dk + "] " + t.description,
        inputSchema: t.inputSchema,
        annotations: t.annotations || {}
      });
    }
  }
  sendJson(200, { jsonrpc: "2.0", id: rpcId, result: { tools: flatTools } });
} else if (operation === "tools/call/list_domains") {
  var summaryList = [];
  var totalAuthorized = 0;
  for (var i = 0; i < domainOrder.length; i++) {
    var dKey = domainOrder[i];
    var dEntry = domainsObj[dKey];
    if (!dEntry) continue;
    var toolsArr = dEntry.tools || [];
    totalAuthorized += toolsArr.length;
    var catCounts = {};
    var readOnlyCount = 0;
    var mutationCount = 0;
    for (var j = 0; j < toolsArr.length; j++) {
      var ann = toolsArr[j].annotations || {};
      var cat = ann.category || "";
      if (!cat && toolsArr[j].description) {
        var mCat = String(toolsArr[j].description).match(/^\[([a-z0-9_-]+)\]/i);
        if (mCat) cat = mCat[1].toLowerCase();
      }
      if (!cat) cat = "general";
      catCounts[cat] = (catCounts[cat] || 0) + 1;
      if (ann.destructiveHint === true || ann.readOnlyHint === false) {
        mutationCount++;
      } else {
        readOnlyCount++;
      }
    }
    summaryList.push({
      domain: dKey,
      title: dEntry.title,
      description: dEntry.description,
      backend_type: dEntry.backend_type || "mcp",
      authorized_tool_count: toolsArr.length,
      read_only_tools: readOnlyCount,
      mutation_tools: mutationCount,
      categories: catCounts
    });
  }
  var outPayload = {
    gateway: "apigee-mcp-progressive-gateway",
    cache_status: cacheStatus,
    authorized_domain_count: summaryList.length,
    total_authorized_tools: totalAuthorized,
    domains: summaryList,
    usage_hint: "Batch all needed tool lookups into ONE search_tools(queries=['<domain>:<keywords>', ...]) call (e.g. ['trading:option chain greeks', 'knowledge:pattern day trading margin']) to load full inputSchemas, then invoke via call_tool(tool_name='<domain>__<tool>', arguments={...}). If a domain is omitted or reports mutation_tools=0, this credential is not authorized for that domain or for write/order mutations—do not include queries for unauthorized domains or mutations."
  };
  sendJson(200, {
    jsonrpc: "2.0",
    id: rpcId,
    result: {
      content: [{ type: "text", text: JSON.stringify(outPayload, null, 2) }],
      structuredContent: outPayload,
      isError: false
    }
  });
} else if (operation === "tools/call/search_tools") {
  var queriesRaw = context.getVariable("mcp.arg.queries_json") || "";
  var topLimRaw = context.getVariable("mcp.arg.limit") || "";
  var subQueries = [];
  if (queriesRaw) {
    try {
      var parsedQ = JSON.parse(queriesRaw);
      if (parsedQ && parsedQ.length) {
        for (var qi = 0; qi < parsedQ.length && qi < 5; qi++) {
          var entry = parsedQ[qi];
          if (typeof entry === "string" && entry.trim()) {
            var s = entry.trim();
            var colonIdx = s.indexOf(":");
            if (colonIdx > 0 && colonIdx < 24 && /^[a-z0-9_-]+$/i.test(s.substring(0, colonIdx))) {
              subQueries.push({
                domain: s.substring(0, colonIdx).toLowerCase(),
                query: s.substring(colonIdx + 1).trim(),
                limit: topLimRaw ? parseInt(topLimRaw, 10) : undefined
              });
            } else {
              subQueries.push({
                query: s,
                domain: String(context.getVariable("mcp.arg.domain") || ""),
                limit: topLimRaw ? parseInt(topLimRaw, 10) : undefined
              });
            }
          } else if (entry && typeof entry === "object") {
            subQueries.push(entry);
          }
        }
      }
    } catch (e) {}
  }
  if (subQueries.length === 0) {
    // Backwards-compatible fallback for single-query callers
    subQueries.push({
      query: String(context.getVariable("mcp.arg.query") || ""),
      domain: String(context.getVariable("mcp.arg.domain") || ""),
      category: String(context.getVariable("mcp.arg.category") || ""),
      limit: parseInt(context.getVariable("mcp.arg.limit") || "5", 10)
    });
  }

  var isBatched = subQueries.length > 1;
  var totalCap = isBatched ? 10 : 15;
  var stopWords = { "the": 1, "and": 1, "for": 1, "with": 1, "from": 1, "that": 1, "this": 1, "how": 1, "can": 1, "tool": 1, "tools": 1 };
  var ignoredProps = {
    "audit_context": 1,
    "data_entitlement_options": 1,
    "routing_and_compliance_controls": 1,
    "servicing_context": 1,
    "retrieval_options": 1
  };

  // Pre-tokenize all authorized tools once across all domains
  var allDocs = [];
  for (var di = 0; di < domainOrder.length; di++) {
    var domKey = domainOrder[di];
    if (!domainsObj[domKey]) continue;
    var domTools = domainsObj[domKey].tools || [];
    for (var k = 0; k < domTools.length; k++) {
      var tl = domTools[k];
      var tAnn = tl.annotations || {};
      var tCat = String(tAnn.category || "").toLowerCase();
      if (!tCat && tl.description) {
        var mCat2 = String(tl.description).match(/^\[([a-z0-9_-]+)\]/i);
        if (mCat2) tCat = mCat2[1].toLowerCase();
      }
      var propNames = [];
      if (tl.inputSchema && tl.inputSchema.properties) {
        for (var pk in tl.inputSchema.properties) {
          if (!ignoredProps[pk]) {
            propNames.push(pk.toLowerCase());
          }
        }
      }
      var nameText = tl.name.toLowerCase().replace(/_/g, " ");
      var descText = String(tl.description || "").toLowerCase();
      var fullText = domKey + " " + tCat.replace(/_/g, " ") + " " + nameText + " " + nameText + " " + propNames.join(" ") + " " + descText;
      var docTokens = fullText.split(/[^a-z0-9]+/);
      var tf = {};
      var uniqueTerms = [];
      var seen = {};
      for (var w = 0; w < docTokens.length; w++) {
        var word = docTokens[w];
        if (!word) continue;
        tf[word] = (tf[word] || 0) + 1;
        if (!seen[word]) {
          seen[word] = true;
          uniqueTerms.push(word);
        }
      }
      allDocs.push({
        domain: domKey,
        tool: tl,
        category: tCat,
        nameLower: tl.name.toLowerCase(),
        tf: tf,
        uniqueTerms: uniqueTerms,
        docLen: docTokens.length
      });
    }
  }

  function runSingleSearch(sq) {
    var qStr = String(sq.query || "").toLowerCase();
    var domF = String(sq.domain || "").toLowerCase();
    var catF = String(sq.category || "").toLowerCase();
    var defaultLim = isBatched ? 3 : 5;
    var lim = parseInt(sq.limit !== undefined ? String(sq.limit) : String(defaultLim), 10);
    if (isNaN(lim) || lim < 1) lim = defaultLim;
    if (lim > (isBatched ? 8 : 15)) lim = isBatched ? 8 : 15;

    var rawTerms = qStr.split(/[^a-z0-9_]+/);
    var terms = [];
    for (var ti = 0; ti < rawTerms.length; ti++) {
      var tok = rawTerms[ti];
      if (tok && tok.length >= 2 && !stopWords[tok]) {
        terms.push(tok);
        if (tok.length > 4 && tok.charAt(tok.length - 1) === "s") {
          terms.push(tok.substring(0, tok.length - 1));
        }
      }
    }

    var docs = [];
    var df = {};
    var totalLen = 0;
    for (var ai = 0; ai < allDocs.length; ai++) {
      var ad = allDocs[ai];
      if (domF && ad.domain !== domF) continue;
      if (catF && ad.category !== catF) continue;
      docs.push(ad);
      totalLen += ad.docLen;
      for (var ui = 0; ui < ad.uniqueTerms.length; ui++) {
        var ut = ad.uniqueTerms[ui];
        df[ut] = (df[ut] || 0) + 1;
      }
    }

    var N = docs.length || 1;
    var avgDl = (totalLen / N) || 1;
    var k1 = 1.5;
    var bParam = 0.75;
    var scored = [];
    for (var idx = 0; idx < docs.length; idx++) {
      var d = docs[idx];
      var score = 0.0;
      for (var q = 0; q < terms.length; q++) {
        var qt = terms[q];
        var f = d.tf[qt] || 0;
        if (f > 0) {
          var n_q = df[qt] || 0;
          var idf = Math.log(1.0 + (N - n_q + 0.5) / (n_q + 0.5));
          var tfNorm = (f * (k1 + 1.0)) / (f + k1 * (1.0 - bParam + bParam * (d.docLen / avgDl)));
          score += idf * tfNorm;
        }
        if (d.nameLower.indexOf(qt) !== -1) score += 2.2;
        if (d.category.indexOf(qt) !== -1) score += 1.1;
      }
      if (terms.length === 0) score = 1.0;
      if (score > 0) {
        scored.push({ score: Math.round(score * 1000) / 1000, doc: d, query: String(sq.query || "") });
      }
    }
    scored.sort(function(a, b) { return b.score - a.score; });
    return { candidates: docs.length, matches: scored.slice(0, lim) };
  }

  // Merge and deduplicate matches across sub-queries (round-robin order so every sub-query is represented)
  var perQueryResults = [];
  for (var si = 0; si < subQueries.length; si++) {
    perQueryResults.push(runSingleSearch(subQueries[si]));
  }
  var dedupMap = {};
  var topMatches = [];
  var maxRounds = 15;
  for (var r = 0; r < maxRounds && topMatches.length < totalCap; r++) {
    var addedInRound = false;
    for (var pi = 0; pi < perQueryResults.length && topMatches.length < totalCap; pi++) {
      var mArr = perQueryResults[pi].matches;
      if (r < mArr.length) {
        addedInRound = true;
        var item = mArr[r];
        var fullName = item.doc.domain + "__" + item.doc.tool.name;
        if (!dedupMap[fullName]) {
          dedupMap[fullName] = true;
          topMatches.push({
            tool_name: fullName,
            domain: item.doc.domain,
            category: item.doc.category,
            matched_query: item.query,
            relevance_score: item.score,
            description: item.doc.tool.description,
            inputSchema: item.doc.tool.inputSchema
          });
        }
      }
    }
    if (!addedInRound) break;
  }

  var searchOut = {
    search_engine: "apigee-runtime-bm25",
    cache_status: cacheStatus,
    queries_executed: subQueries.length,
    total_authorized_candidates_searched: allDocs.length,
    returned_count: topMatches.length,
    rbac_filtering_note: "Only tools authorized by the caller's Apigee API Product PayloadOperations are indexed. If mutation or restricted-domain tools do not appear in search results, this credential is read-only or restricted for that domain.",
    tools: topMatches
  };
  sendJson(200, {
    jsonrpc: "2.0",
    id: rpcId,
    result: {
      content: [{ type: "text", text: JSON.stringify(searchOut, null, 2) }],
      structuredContent: searchOut,
      isError: false
    }
  });
}
