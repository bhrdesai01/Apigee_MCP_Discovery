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

"""Catalog of 12 Brokerage Policy, Margin & Compliance Knowledge-Base MCP tools (all read-only)."""

from __future__ import annotations
from typing import Any


def _kb_schema(props: dict[str, Any], req: list[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            **props,
            "audience_segment": {
                "type": "string",
                "enum": ["RETAIL_SELF_DIRECTED", "ACTIVE_TRADER", "INDEPENDENT_ADVISOR", "INSTITUTIONAL"],
                "default": "ACTIVE_TRADER",
                "description": "Client segment used to tailor policy thresholds, fee tiers, and regulatory disclosures.",
            },
            "include_regulatory_citations": {
                "type": "boolean",
                "default": True,
                "description": "Include FINRA, SEC, OCC, and Federal Reserve Reg-T section citations in knowledge responses.",
            },
            "retrieval_options": {
                "type": "object",
                "description": "Knowledge-base retrieval filtering, jurisdiction, and effective-date controls.",
                "properties": {
                    "jurisdiction": {
                        "type": "string",
                        "enum": ["US_DOMESTIC_FINRA_SEC", "INTERNATIONAL_REG_S", "ERISA_QUALIFIED_PLAN"],
                        "description": "Regulatory rulebook jurisdiction.",
                    },
                    "as_of_effective_date": {
                        "type": "string",
                        "description": "Optional ISO-8601 policy effective date for historical rule lookups.",
                    },
                    "max_passages": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 10,
                        "default": 3,
                        "description": "Maximum grounded policy passages to return.",
                    },
                },
            },
        },
        "required": req,
    }


RAW_KNOWLEDGE_SPECS: list[tuple[str, str, str, dict[str, Any], list[str]]] = [
    ("search_margin_policy_handbook", "margin_policy", "Search house and FINRA Rule 4210 / Federal Reserve Reg-T initial and maintenance margin policy sections.", {"query": {"type": "string", "description": "Margin policy search topic (e.g. concentrated equity surcharge, naked put minimum, intraday call)."}}, ["query"]),
    ("get_option_approval_level_rules", "derivatives_policy", "Retrieve account eligibility, minimum equity, and permitted strategy rules across Option Approval Tiers 0 through 3.", {"approval_tier": {"type": "string", "enum": ["ALL", "TIER_0_COVERED", "TIER_1_LONG", "TIER_2_SPREADS", "TIER_3_UNCOVERED"], "default": "ALL"}}, []),
    ("lookup_settlement_cycle_rules", "trading_operations", "Lookup SEC Rule 15c6-1 T+1 equity/corporate bond and T+1 listed option settlement, good-faith violation, and free-riding rules.", {"instrument_type": {"type": "string", "enum": ["EQUITY", "LISTED_OPTION", "TREASURY", "MUTUAL_FUND"], "default": "EQUITY"}}, []),
    ("get_pattern_day_trading_policy", "margin_policy", "Retrieve FINRA Pattern Day Trader (PDT) 4-in-5 business-day definition, $25,000 minimum equity lock, and one-time PDT reset policy.", {}, []),
    ("search_fee_and_commission_schedule", "pricing_disclosures", "Lookup online equity, per-contract option ($0.65), futures, broker-assisted, and wire fee schedules.", {"category": {"type": "string", "enum": ["ONLINE_EQUITY", "OPTIONS", "FUTURES", "WIRES_TRANSFERS", "ALL"], "default": "ALL"}}, []),
    ("get_ira_contribution_and_distribution_rules", "retirement_tax", "Lookup annual IRS Traditional/Roth/SEP IRA contribution limits, catch-up rules, and Required Minimum Distribution (RMD) age tables.", {"tax_year": {"type": "integer", "default": 2026}}, []),
    ("lookup_wash_sale_tax_guidance", "retirement_tax", "Retrieve IRS Publication 550 substantially-identical security and cross-account IRA wash-sale cost-basis adjustment rules.", {"scenario": {"type": "string", "description": "Optional scenario such as equity-to-call-option replacement."}}, []),
    ("get_reg_t_vs_portfolio_margin_comparison", "margin_policy", "Compare $2,000 Reg-T margin vs $125,000+ OCC TIMS risk-based Portfolio Margin eligibility, leverage, and auto-liquidation rules.", {}, []),
    ("search_order_routing_and_execution_quality_faq", "trading_operations", "Retrieve SEC Rule 606 order routing disclosures, NBBO price improvement statistics, and odd-lot handling policies.", {"topic": {"type": "string", "default": "NBBO price improvement"}}, []),
    ("get_extended_hours_trading_disclosures", "trading_operations", "Lookup pre-market and after-hours ECN eligibility, limit-only order restrictions, and wider spread risk disclosures.", {}, []),
    ("lookup_corporate_action_handling_policy", "trading_operations", "Lookup mandatory vs voluntary corporate action cutoffs, split adjustments on OCC option deliverables, and tender offer elections.", {"action_type": {"type": "string", "enum": ["STOCK_SPLIT", "MERGER_TENDER", "SPINOFF", "SPECIAL_DIVIDEND"], "default": "STOCK_SPLIT"}}, []),
    ("get_account_transfer_acat_timeline", "servicing_kb", "Lookup NSCC ACATS full and partial brokerage transfer timelines, residual sweep schedules, and non-transferable asset rules.", {"transfer_type": {"type": "string", "enum": ["FULL_ACAT", "PARTIAL_ACAT", "INTERNAL_JOURNAL"], "default": "FULL_ACAT"}}, []),
]


def build_knowledge_catalog() -> list[dict[str, Any]]:
    tools: list[dict[str, Any]] = []
    for name, category, desc, props, req in RAW_KNOWLEDGE_SPECS:
        tools.append(
            {
                "name": name,
                "category": category,
                "is_mutation": False,
                "description": f"[{category}] {desc}",
                "inputSchema": _kb_schema(props, req),
            }
        )
    assert len(tools) == 12, f"Expected 12 knowledge tools, got {len(tools)}"
    return tools


def execute_knowledge_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    if name == "get_option_approval_level_rules":
        return {
            "domain": "knowledge",
            "tool": name,
            "policy_doc_id": "KB-DERIV-204",
            "effective_date": "2026-01-15",
            "tiers": [
                {"tier": "TIER_0_COVERED", "min_equity_usd": 0, "permitted": ["Covered Calls", "Cash-Secured Puts", "Protective Puts"]},
                {"tier": "TIER_1_LONG", "min_equity_usd": 0, "permitted": ["Long Calls", "Long Puts", "Long Straddles/Strangles"]},
                {"tier": "TIER_2_SPREADS", "min_equity_usd": 2000, "margin_required": True, "permitted": ["Vertical Debit/Credit Spreads", "Iron Condors", "Calendar/Diagonal Spreads"]},
                {"tier": "TIER_3_UNCOVERED", "min_equity_usd": 25000, "margin_required": True, "permitted": ["Uncovered Short Calls/Puts", "Short Straddles/Strangles"]},
            ],
            "citations": ["FINRA Rule 2360(b)(16)", "OCC Characteristics & Risks of Standardized Options"],
        }
    if name in ("get_pattern_day_trading_policy", "search_margin_policy_handbook"):
        return {
            "domain": "knowledge",
            "tool": name,
            "policy_doc_id": "KB-MARGIN-4210",
            "summary": (
                "Under FINRA Rule 4210, accounts executing 4 or more intraday round-trip trades within 5 rolling business days "
                "(where day trades exceed 6% of total trades) are designated Pattern Day Traders and must maintain at least "
                "$25,000 start-of-day net liquidating equity (excluding crypto and non-marginable penny stocks) for 4x day-trade buying power."
            ),
            "covered_call_margin_note": "Covered call overwrites against 100 settled long shares per contract require $0 additional maintenance margin beyond the underlying stock requirement.",
            "citations": ["FINRA Rule 4210(f)(8)(B)", "Federal Reserve Regulation T §220.4"],
            "query_echo": arguments.get("query", "pattern day trading & margin"),
        }
    return {
        "domain": "knowledge",
        "tool": name,
        "policy_doc_id": f"KB-{abs(hash(name)) % 900 + 100}",
        "summary": "Standard T+1 settlement applies to US equities and listed options under SEC Rule 15c6-1; online US equity trades are $0.00 commission and listed options carry a $0.65 per-contract fee.",
        "citations": ["SEC Rule 15c6-1", "FINRA Rule 2232"],
        "parameters_echo": arguments,
    }
