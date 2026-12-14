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

// Pure Apigee mocked REST API for Brokerage Policy, Margin & Settlement Knowledge Base.
// Backed by loopback routing so Apigee MCP Discovery Proxy transcodes MCP JSON-RPC -> REST
// without any external Cloud Run MCP server.
var pathSuffix = String(context.getVariable("proxy.pathsuffix") || "/").replace(/\/+$/, "");
if (!pathSuffix) pathSuffix = "/";

function qp(name, fallback) {
  var v = context.getVariable("request.queryparam." + name);
  if (v === null || v === undefined || String(v) === "") return fallback;
  return String(v);
}

var audience = qp("audience_segment", "ACTIVE_TRADER");
var includeCitations = qp("include_regulatory_citations", "true") !== "false";
var jurisdiction = qp("jurisdiction", "US_DOMESTIC_FINRA_SEC");

var status = 200;
var body = null;

if (pathSuffix === "/" || pathSuffix === "/healthz") {
  body = {
    status: "ok",
    service: "mcp-poc-knowledge-rest-api",
    backend_source: "apigee-mock-rest-api",
    endpoints: 12
  };
} else if (pathSuffix === "/options/approval-levels") {
  var tierFilter = qp("approval_tier", "ALL");
  var tiers = [
    { tier: "TIER_0_COVERED", min_equity_usd: 0, permitted: ["Covered Calls", "Cash-Secured Puts", "Protective Puts"] },
    { tier: "TIER_1_LONG", min_equity_usd: 0, permitted: ["Long Calls", "Long Puts", "Long Straddles/Strangles"] },
    { tier: "TIER_2_SPREADS", min_equity_usd: 2000, margin_required: true, permitted: ["Vertical Debit/Credit Spreads", "Iron Condors", "Calendar/Diagonal Spreads"] },
    { tier: "TIER_3_UNCOVERED", min_equity_usd: 25000, margin_required: true, permitted: ["Uncovered Short Calls/Puts", "Short Straddles/Strangles"] }
  ];
  if (tierFilter && tierFilter !== "ALL") {
    var filtered = [];
    for (var i = 0; i < tiers.length; i++) {
      if (tiers[i].tier === tierFilter) filtered.push(tiers[i]);
    }
    if (filtered.length > 0) tiers = filtered;
  }
  body = {
    domain: "knowledge",
    tool: "get_option_approval_level_rules",
    backend_source: "apigee-mcp-discovery-proxy -> apigee-mock-rest-api",
    policy_doc_id: "KB-DERIV-204",
    effective_date: "2026-01-15",
    audience_segment: audience,
    jurisdiction: jurisdiction,
    tiers: tiers,
    citations: includeCitations ? ["FINRA Rule 2360(b)(16)", "OCC Characteristics & Risks of Standardized Options"] : []
  };
} else if (pathSuffix === "/margin-policy/pdt" || pathSuffix === "/margin-policy/search") {
  var isSearch = (pathSuffix === "/margin-policy/search");
  body = {
    domain: "knowledge",
    tool: isSearch ? "search_margin_policy_handbook" : "get_pattern_day_trading_policy",
    backend_source: "apigee-mcp-discovery-proxy -> apigee-mock-rest-api",
    policy_doc_id: "KB-MARGIN-4210",
    audience_segment: audience,
    jurisdiction: jurisdiction,
    summary: "Under FINRA Rule 4210, accounts executing 4 or more intraday round-trip trades within 5 rolling business days (where day trades exceed 6% of total trades) are designated Pattern Day Traders and must maintain at least $25,000 start-of-day net liquidating equity (excluding crypto and non-marginable penny stocks) for 4x day-trade buying power.",
    covered_call_margin_note: "Covered call overwrites against 100 settled long shares per contract require $0 additional maintenance margin beyond the underlying stock requirement.",
    citations: includeCitations ? ["FINRA Rule 4210(f)(8)(B)", "Federal Reserve Regulation T Section 220.4"] : [],
    query_echo: qp("query", "pattern day trading & margin")
  };
} else if (pathSuffix === "/settlement/rules") {
  body = {
    domain: "knowledge",
    tool: "lookup_settlement_cycle_rules",
    backend_source: "apigee-mcp-discovery-proxy -> apigee-mock-rest-api",
    policy_doc_id: "KB-SETTLE-15C6",
    instrument_type: qp("instrument_type", "EQUITY"),
    summary: "Standard T+1 settlement applies to US equities, corporate bonds, and listed options under SEC Rule 15c6-1. Selling shares bought with unsettled proceeds triggers a Good-Faith Violation (GFV); 3 GFVs in 12 months restrict the account to settled cash for 90 days.",
    citations: includeCitations ? ["SEC Rule 15c6-1", "Federal Reserve Regulation T Section 220.8"] : []
  };
} else if (pathSuffix === "/fees/schedule") {
  body = {
    domain: "knowledge",
    tool: "search_fee_and_commission_schedule",
    backend_source: "apigee-mcp-discovery-proxy -> apigee-mock-rest-api",
    policy_doc_id: "KB-FEES-2026",
    category: qp("category", "ALL"),
    summary: "Online US-listed equity and ETF trades carry $0.00 commission; listed options carry $0.65 per contract; outgoing domestic wires are $25 ($0 for qualifying advisor/private tiers); broker-assisted trades are $25.",
    citations: includeCitations ? ["Brokerage Fee Schedule 2026", "FINRA Rule 2232"] : []
  };
} else if (pathSuffix === "/retirement/ira-rules") {
  body = {
    domain: "knowledge",
    tool: "get_ira_contribution_and_distribution_rules",
    backend_source: "apigee-mcp-discovery-proxy -> apigee-mock-rest-api",
    policy_doc_id: "KB-RETIRE-408",
    tax_year: parseInt(qp("tax_year", "2026"), 10) || 2026,
    summary: "Annual Traditional and Roth IRA contribution limits are subject to IRS annual caps plus age 50+ catch-up contributions; Required Minimum Distributions (RMDs) begin at age 73 under SECURE 2.0.",
    citations: includeCitations ? ["IRS Publication 590-A", "IRS Publication 590-B", "SECURE 2.0 Act"] : []
  };
} else if (pathSuffix === "/retirement/wash-sale") {
  body = {
    domain: "knowledge",
    tool: "lookup_wash_sale_tax_guidance",
    backend_source: "apigee-mcp-discovery-proxy -> apigee-mock-rest-api",
    policy_doc_id: "KB-TAX-550",
    scenario: qp("scenario", "substantially identical equity or option replacement"),
    summary: "Under IRS Publication 550, selling a security at a loss and acquiring a substantially identical stock or deep-in-the-money call option within 30 days before or after disallows the loss and adds it to replacement cost basis (permanently disallowed if replaced inside an IRA).",
    citations: includeCitations ? ["IRS Publication 550", "IRC Section 1091", "Rev. Rul. 2008-5"] : []
  };
} else if (pathSuffix === "/margin-policy/reg-t-vs-portfolio") {
  body = {
    domain: "knowledge",
    tool: "get_reg_t_vs_portfolio_margin_comparison",
    backend_source: "apigee-mcp-discovery-proxy -> apigee-mock-rest-api",
    policy_doc_id: "KB-MARGIN-PM",
    summary: "Reg-T margin requires $2,000 minimum equity with 50% initial / 25% standard maintenance requirements. Portfolio Margin requires $125,000+ minimum equity, Option Tier 2/3 approval, and computes real-time OCC TIMS stress-test margin (typically +/-15% equity shock) with higher capital efficiency for hedged positions.",
    citations: includeCitations ? ["FINRA Rule 4210(g)", "Federal Reserve Regulation T"] : []
  };
} else if (pathSuffix === "/trading-ops/order-routing-faq") {
  body = {
    domain: "knowledge",
    tool: "search_order_routing_and_execution_quality_faq",
    backend_source: "apigee-mcp-discovery-proxy -> apigee-mock-rest-api",
    policy_doc_id: "KB-EXEC-606",
    topic: qp("topic", "NBBO price improvement"),
    summary: "Quarterly SEC Rule 606 reports disclose venue routing percentages and payment-for-order-flow statistics; retail marketable equity orders are evaluated against NBBO for price improvement and fill speed.",
    citations: includeCitations ? ["SEC Rule 605", "SEC Rule 606", "FINRA Rule 5310"] : []
  };
} else if (pathSuffix === "/trading-ops/extended-hours") {
  body = {
    domain: "knowledge",
    tool: "get_extended_hours_trading_disclosures",
    backend_source: "apigee-mcp-discovery-proxy -> apigee-mock-rest-api",
    policy_doc_id: "KB-EXT-2265",
    summary: "Pre-market (7:00 AM-9:25 AM ET) and after-hours (4:05 PM-8:00 PM ET) sessions accept limit orders only, carry lower liquidity and wider bid-ask spreads, and do not guarantee partial-fill execution across sessions.",
    citations: includeCitations ? ["FINRA Rule 2265"] : []
  };
} else if (pathSuffix === "/trading-ops/corporate-actions") {
  body = {
    domain: "knowledge",
    tool: "lookup_corporate_action_handling_policy",
    backend_source: "apigee-mcp-discovery-proxy -> apigee-mock-rest-api",
    policy_doc_id: "KB-CORP-ACT",
    action_type: qp("action_type", "STOCK_SPLIT"),
    summary: "Mandatory corporate actions (forward/reverse splits, mandatory mergers) process automatically; voluntary tender elections require client instructions before the brokerage cutoff (typically 1-2 business days prior to depository expiration). OCC option contracts adjust per OCC memos.",
    citations: includeCitations ? ["OCC By-Laws Article VI Section 11A"] : []
  };
} else if (pathSuffix === "/servicing/acat-timeline") {
  body = {
    domain: "knowledge",
    tool: "get_account_transfer_acat_timeline",
    backend_source: "apigee-mcp-discovery-proxy -> apigee-mock-rest-api",
    policy_doc_id: "KB-ACAT-11870",
    transfer_type: qp("transfer_type", "FULL_ACAT"),
    summary: "NSCC ACATS full and partial brokerage transfers typically complete in 5-7 business days after validation; residual dividend/cash sweeps run automatically for 6 months following a full transfer.",
    citations: includeCitations ? ["FINRA Rule 11870", "NSCC ACATS Settlement Guide"] : []
  };
} else {
  status = 404;
  body = { error: "Unknown knowledge REST endpoint", path: pathSuffix };
}

context.setVariable("response.status.code", status);
context.setVariable("response.header.Content-Type", "application/json; charset=utf-8");
context.setVariable("response.header.X-Knowledge-Backend", "apigee-mock-rest-api");
context.setVariable("response.content", JSON.stringify(body));
