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

"""Catalog of 16 Account Servicing & Money-Movement MCP tools (10 read-only, 6 mutation)."""

from __future__ import annotations
from typing import Any


def _acct_schema(props: dict[str, Any], req: list[str], is_mutation: bool) -> dict[str, Any]:
    merged = {
        "account_id": {
            "type": "string",
            "pattern": "^ACCT-[0-9]{6,10}$",
            "description": "Brokerage or advisory household account ID formatted as ACCT-XXXXXX.",
        },
        **props,
        "include_household_rollup": {
            "type": "boolean",
            "default": False,
            "description": "When true, includes household-level aggregation metadata across linked sub-accounts.",
        },
        "mask_tax_identifiers": {
            "type": "boolean",
            "default": True,
            "description": "Mask SSN/EIN fields to last-4 digits in returned servicing records.",
        },
        "servicing_context": {
            "type": "object",
            "description": "Advisor/service-center entitlement, supervisory branch, and PII redaction controls.",
            "properties": {
                "caller_role": {
                    "type": "string",
                    "enum": ["ACCOUNT_OWNER", "AUTHORIZED_TRADING_AGENT", "INDEPENDENT_RIA_ADVISOR", "OPERATIONS_SPECIALIST"],
                    "description": "Relationship capacity of the authenticated principal.",
                },
                "accounting_basis": {
                    "type": "string",
                    "enum": ["TRADE_DATE", "SETTLEMENT_DATE", "TAX_BASIS_ADJUSTED"],
                    "description": "Balance and position valuation basis.",
                },
                "pagination": {
                    "type": "object",
                    "properties": {
                        "page_size": {"type": "integer", "minimum": 1, "maximum": 200, "default": 50},
                        "page_token": {"type": "string", "description": "Opaque cursor from prior response."},
                    },
                },
            },
        },
    }
    if is_mutation:
        merged["client_attestation_id"] = {
            "type": "string",
            "description": "Recorded verbal or digital client authorization reference ID required for money-movement or profile updates.",
        }
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": merged,
        "required": req,
    }


RAW_ACCOUNTS_SPECS: list[tuple[str, str, bool, str, dict[str, Any], list[str]]] = [
    ("list_household_accounts", "account_overview", False, "List all brokerage, IRA, Roth IRA, and trust accounts linked under a client household ID.", {"household_id": {"type": "string", "description": "Client household identifier (e.g. HH-88210)."}}, ["household_id"]),
    ("get_account_balances", "account_overview", False, "Retrieve total net liquidating value, cash sweep balance, margin debit/credit, and pending settlement amounts.", {}, ["account_id"]),
    ("get_cash_sweep_yield", "account_overview", False, "Retrieve current APY, FDIC bank sweep allocation tiers, and money-market fund yield comparison for idle cash.", {}, ["account_id"]),
    ("list_recent_transactions", "history_documents", False, "List posted trades, dividends, interest credits, ACH transfers, and advisory fee debits over a date range.", {"days": {"type": "integer", "default": 30, "minimum": 1, "maximum": 365}}, ["account_id"]),
    ("get_monthly_statements", "history_documents", False, "List available monthly brokerage account statement metadata and document IDs.", {"year": {"type": "integer", "default": 2026}}, ["account_id"]),
    ("get_tax_1099_documents", "history_documents", False, "List Consolidated 1099-B/DIV/INT and Form 5498/1099-R tax reporting packages and correction status.", {"tax_year": {"type": "integer", "default": 2025}}, ["account_id"]),
    ("get_beneficiary_designations", "profile_governance", False, "Retrieve primary and contingent beneficiary allocation percentages and per-stirpes elections.", {}, ["account_id"]),
    ("list_linked_bank_accounts", "money_movement", False, "List verified external ABA/routing ACH and wire instructions on file with daily transfer limits.", {}, ["account_id"]),
    ("get_account_fee_tier", "profile_governance", False, "Lookup advisory wrap fee schedule, option contract rate, and household AUM tier breakpoints.", {}, ["account_id"]),
    ("get_trusted_contact_profile", "profile_governance", False, "Retrieve FINRA Rule 4512 trusted contact person designation status on an account.", {}, ["account_id"]),
    ("initiate_ach_deposit", "money_movement", True, "Initiate an inbound ACH electronic funds pull from a verified external bank account.", {"external_bank_id": {"type": "string"}, "amount_usd": {"type": "number", "minimum": 1.0}}, ["account_id", "external_bank_id", "amount_usd"]),
    ("initiate_ach_withdrawal", "money_movement", True, "Initiate an outbound ACH disbursement to a verified external bank account.", {"external_bank_id": {"type": "string"}, "amount_usd": {"type": "number", "minimum": 1.0}}, ["account_id", "external_bank_id", "amount_usd"]),
    ("submit_internal_journal_transfer", "money_movement", True, "Transfer cash between two identically titled accounts within the same client household.", {"destination_account_id": {"type": "string"}, "amount_usd": {"type": "number", "minimum": 1.0}}, ["account_id", "destination_account_id", "amount_usd"]),
    ("submit_wire_transfer_request", "money_movement", True, "Stage a domestic Fedwire outbound cash wire request subject to dual-control release.", {"wire_instruction_id": {"type": "string"}, "amount_usd": {"type": "number", "minimum": 100.0}, "memo": {"type": "string"}}, ["account_id", "wire_instruction_id", "amount_usd"]),
    ("update_dividend_reinvestment_mode", "profile_governance", True, "Enable or disable automatic DRIP dividend reinvestment on eligible positions in an account.", {"symbol": {"type": "string"}, "reinvest_dividends": {"type": "boolean"}}, ["account_id", "symbol", "reinvest_dividends"]),
    ("enroll_paperless_delivery", "profile_governance", True, "Update e-delivery preferences for trade confirmations, statements, prospectuses, and tax forms.", {"document_category": {"type": "string", "enum": ["ALL", "STATEMENTS", "CONFIRMATIONS", "TAX_FORMS"]}, "paperless_enabled": {"type": "boolean"}}, ["account_id", "document_category", "paperless_enabled"]),
]


def build_accounts_catalog() -> list[dict[str, Any]]:
    tools: list[dict[str, Any]] = []
    for name, category, is_mutation, desc, props, req in RAW_ACCOUNTS_SPECS:
        tools.append(
            {
                "name": name,
                "category": category,
                "is_mutation": is_mutation,
                "description": f"[{category}] {desc}",
                "inputSchema": _acct_schema(props, req, is_mutation),
            }
        )
    assert len(tools) == 16, f"Expected 16 account tools, got {len(tools)}"
    return tools


def execute_accounts_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    acct = str(arguments.get("account_id", "ACCT-104829"))
    if name == "get_account_balances":
        return {
            "domain": "accounts",
            "tool": name,
            "account_id": acct,
            "account_type": "INDIVIDUAL_MARGIN",
            "net_liquidating_value_usd": 642890.50,
            "long_market_value_usd": 494640.50,
            "cash_sweep_balance_usd": 148250.00,
            "pending_ach_usd": 0.00,
            "margin_debit_usd": 0.00,
        }
    if name == "list_household_accounts":
        return {
            "domain": "accounts",
            "tool": name,
            "household_id": arguments.get("household_id", "HH-88210"),
            "accounts": [
                {"account_id": "ACCT-104829", "registration": "Individual Margin", "nlv_usd": 642890.50, "options_tier": "TIER_2_SPREADS"},
                {"account_id": "ACCT-209411", "registration": "Traditional IRA", "nlv_usd": 318400.00, "options_tier": "TIER_0_COVERED"},
            ],
        }
    return {
        "domain": "accounts",
        "tool": name,
        "account_id": acct,
        "status": "COMPLETED" if not name.startswith(("initiate_", "submit_")) else "PENDING_SETTLEMENT_VERIFICATION",
        "reference_id": f"SVC-{abs(hash(name + acct)) % 900000 + 100000}",
        "parameters_echo": arguments,
    }
