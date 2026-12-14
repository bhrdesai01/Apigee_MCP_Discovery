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

"""Catalog of 96 realistic retail trading & derivatives MCP tools (68 read-only, 28 mutation).

Designed to empirically mirror enterprise trading MCP scale (~96 tools in a single domain)
with rich JSON Schemas so tools/list produces realistic ~45K-48K prompt token payloads,
using strictly generic brokerage terminology (zero customer-proprietary IP).
"""

from __future__ import annotations
from typing import Any


def _common_account_prop() -> dict[str, Any]:
    return {
        "account_id": {
            "type": "string",
            "pattern": "^ACCT-[0-9]{6,10}$",
            "description": "Brokerage account identifier formatted as ACCT-XXXXXX (for example ACCT-104829).",
        }
    }


def _common_symbol_prop(desc: str = "Exchange-listed ticker symbol in uppercase (for example AAPL, MSFT, SPY, NVDA).") -> dict[str, Any]:
    return {
        "symbol": {
            "type": "string",
            "minLength": 1,
            "maxLength": 12,
            "description": desc,
        }
    }


def _enrich_schema(
    properties: dict[str, Any],
    required: list[str],
    category: str,
    is_mutation: bool,
) -> dict[str, Any]:
    """Adds realistic enterprise audit/session fields so schemas reflect production brokerage specs."""
    merged = dict(properties)
    merged.setdefault(
        "currency",
        {
            "type": "string",
            "enum": ["USD", "CAD", "EUR", "GBP", "JPY"],
            "default": "USD",
            "description": "ISO-4217 settlement or display currency for monetary fields returned by this operation.",
        },
    )
    merged.setdefault(
        "market_session",
        {
            "type": "string",
            "enum": ["REGULAR", "PRE_MARKET", "AFTER_HOURS", "EXTENDED_ALL", "OVERNIGHT"],
            "default": "REGULAR",
            "description": "Trading session filter governing venue liquidity,NBBO quote snapshots, and eligibility checks.",
        },
    )
    merged.setdefault(
        "include_venue_diagnostics",
        {
            "type": "boolean",
            "default": False,
            "description": "When true, includes primary listing exchange, NBBO quote condition codes, and feed latency metadata.",
        },
    )
    merged.setdefault(
        "audit_context",
        {
            "type": "object",
            "description": "Enterprise supervisory, rep-code, and books-and-records audit context propagated across downstream brokerage systems.",
            "properties": {
                "channel": {
                    "type": "string",
                    "enum": ["DESKTOP_PRO_TERMINAL", "WEB_CLIENT", "MOBILE_APP", "ADVISOR_WORKSTATION", "AI_AGENT_COPILOT"],
                    "description": "Originating client channel classification for SEC Rule 17a-4 audit logging.",
                },
                "advisor_rep_code": {
                    "type": "string",
                    "description": "Optional registered representative or RIA advisor rep code when acting under discretionary orsolicited authority.",
                },
                "solicitation_status": {
                    "type": "string",
                    "enum": ["UNSOLICITED", "SOLICITED", "DISCRETIONARY_WRAP"],
                    "description": "FINRA order solicitation classification.",
                },
                "correlation_id": {
                    "type": "string",
                    "description": "End-to-end distributed trace correlation identifier.",
                },
            },
        },
    )
    if not is_mutation:
        merged.setdefault(
            "data_entitlement_options",
            {
                "type": "object",
                "description": "Market-data feed entitlement, consolidation, and quote staleness tolerances.",
                "properties": {
                    "quote_tier": {
                        "type": "string",
                        "enum": ["NBBO_CONSOLIDATED_SIP", "NASDAQ_TOTALVIEW", "NYSE_ARCABOOK", "OPRA_REALTIME", "DELAYED_15M"],
                        "description": "Consolidated or direct-exchange market data entitlement tier.",
                    },
                    "max_staleness_ms": {
                        "type": "integer",
                        "minimum": 0,
                        "maximum": 60000,
                        "description": "Maximum acceptable quote cache age in milliseconds before forcing live venue refresh.",
                    },
                    "greek_conventions": {
                        "type": "string",
                        "enum": ["PER_SHARE_DECIMAL", "DOLLAR_POSITION_NOTIONAL", "BETA_WEIGHTED_SPY"],
                        "description": "Scaling convention applied to returned option sensitivity metrics.",
                    },
                },
            },
        )
    if is_mutation:
        merged.setdefault(
            "idempotency_key",
            {
                "type": "string",
                "minLength": 8,
                "maxLength": 64,
                "description": "Client-supplied idempotency token preventing duplicate order or state submission across retries.",
            },
        )
        merged.setdefault(
            "dry_run_validation_only",
            {
                "type": "boolean",
                "default": False,
                "description": "When true, runs pre-trade buying power, margin, and compliance checks without routing live to exchange.",
            },
        )
        merged.setdefault(
            "routing_and_compliance_controls",
            {
                "type": "object",
                "description": "Smart order router venue constraints, tax-lot relief override, and pre-trade risk collar settings.",
                "properties": {
                    "execution_venue": {
                        "type": "string",
                        "enum": ["SMART_NBBO", "NASDAQ_DIRECT", "NYSE_ARCA", "CBOE_EDGX", "IEX_PROTECTED", "CBOE_COMPLEX_OPTIONS"],
                        "description": "Target execution venue or smart-router liquidity pool.",
                    },
                    "tax_lot_relief_override": {
                        "type": "string",
                        "enum": ["ACCOUNT_DEFAULT", "FIFO", "LIFO", "HIGH_COST", "LOW_COST", "TAX_EFFICIENT_LOSS_HARVESTER", "SPECIFIC_LOT_ID"],
                        "description": "Per-order tax-lot matching override for closing equity or option sales.",
                    },
                    "all_or_none": {
                        "type": "boolean",
                        "description": "Require complete fill without partial execution.",
                    },
                    "do_not_reduce_on_dividend": {
                        "type": "boolean",
                        "description": "Prevent automatic open buy-limit or sell-stop price reduction on ex-dividend dates.",
                    },
                    "max_slippage_bps": {
                        "type": "number",
                        "description": "Maximum tolerated slippage in basis points relative to arrival mid-point price.",
                    },
                },
            },
        )
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": merged,
        "required": required,
    }


RAW_TRADING_SPECS: list[tuple[str, str, bool, str, dict[str, Any], list[str]]] = [
    # --- 1. quotes_market_data (14 read-only) ---
    (
        "get_equity_quote",
        "quotes_market_data",
        False,
        "Retrieve real-time NBBO bid/ask, last trade price, intraday high/low, cumulative volume, VWAP, and 52-week range for a single equity or ETF ticker.",
        {**_common_symbol_prop(), "include_fundamentals": {"type": "boolean", "default": True, "description": "Include P/E ratio, market cap, beta, and dividend yield."}},
        ["symbol"],
    ),
    (
        "get_batch_quotes",
        "quotes_market_data",
        False,
        "Fetch synchronized real-time Level 1 NBBO quotes for up to 50 equity, ETF, or index symbols in a single market-data snapshot.",
        {"symbols": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 50, "description": "List of ticker symbols to quote simultaneously."}, "fields": {"type": "array", "items": {"type": "string", "enum": ["QUOTE", "FUNDAMENTAL", "EXTENDED", "REFERENCE"]}, "description": "Optional projection of quote sub-blocks."}},
        ["symbols"],
    ),
    (
        "get_level2_order_book",
        "quotes_market_data",
        False,
        "Retrieve Level 2 market-by-price depth book across NASDAQ TotalView, NYSE ArcaBook, and EDGX venues showing aggregated bid/ask sizes per price level.",
        {**_common_symbol_prop(), "depth_levels": {"type": "integer", "minimum": 1, "maximum": 25, "default": 10, "description": "Number of price levels per side of the book."}},
        ["symbol"],
    ),
    (
        "get_intraday_bars",
        "quotes_market_data",
        False,
        "Fetch intraday OHLCV candlestick bars at 1m, 5m, 15m, or 30m intervals with volume-weighted average price for charting and execution benchmarking.",
        {**_common_symbol_prop(), "interval": {"type": "string", "enum": ["1m", "5m", "15m", "30m", "1h"], "default": "5m", "description": "Bar aggregation interval."}, "lookback_bars": {"type": "integer", "minimum": 1, "maximum": 390, "default": 78, "description": "Number of trailing bars to return."}},
        ["symbol"],
    ),
    (
        "get_historical_ohlcv",
        "quotes_market_data",
        False,
        "Retrieve split- and dividend-adjusted daily, weekly, or monthly historical OHLCV price bars over multi-year lookback windows.",
        {**_common_symbol_prop(), "frequency": {"type": "string", "enum": ["DAILY", "WEEKLY", "MONTHLY"], "default": "DAILY", "description": "Aggregation cadence."}, "period": {"type": "string", "enum": ["1M", "3M", "6M", "1Y", "3Y", "5Y", "10Y"], "default": "1Y", "description": "Historical lookback horizon."}, "adjust_for_splits": {"type": "boolean", "default": True, "description": "Apply corporate split adjustments."}},
        ["symbol"],
    ),
    (
        "get_market_hours",
        "quotes_market_data",
        False,
        "Return regular, pre-market, after-hours, and holiday schedule status for US Equities, Listed Options, Futures, and Fixed Income venues.",
        {"market_type": {"type": "string", "enum": ["EQUITY", "OPTION", "FUTURE", "BOND", "FOREX"], "description": "Asset class venue group."}, "trade_date": {"type": "string", "description": "Target ISO date YYYY-MM-DD."}},
        ["market_type"],
    ),
    (
        "get_market_movers",
        "quotes_market_data",
        False,
        "List top percentage or volume gainers and decliners within a benchmark index such as SPX, NDX, RUT, or DJI.",
        {"index_symbol": {"type": "string", "enum": ["$SPX", "$NDX", "$RUT", "$DJI", "ALL_US"], "description": "Universe index."}, "direction": {"type": "string", "enum": ["GAINERS", "LOSERS", "MOST_ACTIVE"], "default": "GAINERS", "description": "Mover ranking direction."}, "limit": {"type": "integer", "minimum": 5, "maximum": 50, "default": 10, "description": "Maximum rows."}},
        ["index_symbol"],
    ),
    (
        "get_sector_performance",
        "quotes_market_data",
        False,
        "Retrieve intraday and trailing 1W/1M/YTD return attribution across all 11 GICS equity sectors with breadth and advancing/declining ratios.",
        {"benchmark": {"type": "string", "enum": ["SP500", "RUSSELL1000", "NASDAQ100"], "default": "SP500", "description": "Benchmark universe for sector weights."}},
        [],
    ),
    (
        "get_dividend_history",
        "quotes_market_data",
        False,
        "Lookup historical and declared upcoming cash dividends, ex-dividend dates, record dates, pay dates, and trailing/forward dividend yield.",
        {**_common_symbol_prop(), "years": {"type": "integer", "minimum": 1, "maximum": 10, "default": 3, "description": "Lookback years."}},
        ["symbol"],
    ),
    (
        "get_earnings_calendar",
        "quotes_market_data",
        False,
        "Retrieve confirmed and estimated quarterly earnings release dates, BMO/AMC timing, consensus EPS/revenue estimates, and historical surprise metrics.",
        {**_common_symbol_prop("Optional ticker symbol; omit to list upcoming market-wide earnings."), "days_ahead": {"type": "integer", "minimum": 1, "maximum": 60, "default": 14, "description": "Forward calendar window in days."}},
        [],
    ),
    (
        "get_short_interest",
        "quotes_market_data",
        False,
        "Fetch bi-monthly exchange-reported short interest shares, percentage of float shorted, and days-to-cover ratio for an equity security.",
        {**_common_symbol_prop()},
        ["symbol"],
    ),
    (
        "get_etf_holdings",
        "quotes_market_data",
        False,
        "Retrieve top constituent weights, expense ratio, AUM, tracking benchmark, and sector breakdown for an exchange-traded fund.",
        {**_common_symbol_prop("ETF ticker symbol such as SPY, QQQ, IWM, or XLK."), "top_n": {"type": "integer", "minimum": 5, "maximum": 100, "default": 25, "description": "Number of top holdings."}},
        ["symbol"],
    ),
    (
        "get_halted_securities",
        "quotes_market_data",
        False,
        "List currently halted or LULD limit-up/limit-down paused securities across NYSE and NASDAQ with halt reason codes and resumption timestamps.",
        {"exchange": {"type": "string", "enum": ["ALL", "NYSE", "NASDAQ", "ARCA"], "default": "ALL", "description": "Listing exchange filter."}},
        [],
    ),
    (
        "get_index_constituents",
        "quotes_market_data",
        False,
        "List constituent symbols, float-adjusted weights, and GICS sector classifications for major US equity indices.",
        {"index_code": {"type": "string", "enum": ["SP500", "NASDAQ100", "DOW30"], "description": "Index identifier."}, "sector_filter": {"type": "string", "description": "Optional GICS sector name filter."}},
        ["index_code"],
    ),

    # --- 2. options_analytics (14 read-only) ---
    (
        "get_option_chain",
        "options_analytics",
        False,
        "Fetch listed call and put option chains with live bid/ask, mark, implied volatility, open interest, volume, and first-order Greeks (delta, gamma, theta, vega, rho).",
        {
            **_common_symbol_prop("Underlying equity or index ticker symbol (for example AAPL, NVDA, SPX)."),
            "expiration_date": {"type": "string", "description": "Optional target expiration date in YYYY-MM-DD format; defaults to nearest standard or weekly expiry."},
            "contract_type": {"type": "string", "enum": ["ALL", "CALL", "PUT"], "default": "ALL", "description": "Filter by calls, puts, or straddle view."},
            "strike_count": {"type": "integer", "minimum": 2, "maximum": 40, "default": 10, "description": "Number of strikes above and below at-the-money spot price."},
        },
        ["symbol"],
    ),
    (
        "get_option_expiration_series",
        "options_analytics",
        False,
        "List all available listed option expiration dates (0DTE, Weeklys, Standard Monthlys, Quarterlys, LEAPS) with days-to-expiration and implied move.",
        {**_common_symbol_prop()},
        ["symbol"],
    ),
    (
        "get_option_greeks_surface",
        "options_analytics",
        False,
        "Compute full Black-Scholes / Bjerksund-Stensland implied volatility and Greeks surface across moneyness and term structure for an underlying.",
        {**_common_symbol_prop(), "model": {"type": "string", "enum": ["BJERKSUND_STENSLAND", "BLACK_SCHOLES", "BINOMIAL_CRR"], "default": "BJERKSUND_STENSLAND", "description": "Pricing model."}, "risk_free_rate": {"type": "number", "default": 0.045, "description": "Annualized risk-free interest rate."}},
        ["symbol"],
    ),
    (
        "get_implied_volatility_skew",
        "options_analytics",
        False,
        "Analyze 25-delta put-call skew, ATM implied volatility vs 30-day realized historical volatility, IV rank, and IV percentile.",
        {**_common_symbol_prop(), "dte_target": {"type": "integer", "minimum": 1, "maximum": 365, "default": 30, "description": "Target constant-maturity horizon in days."}},
        ["symbol"],
    ),
    (
        "analyze_vertical_spread",
        "options_analytics",
        False,
        "Evaluate max profit, max loss, breakeven price, probability of profit (POP), net debit/credit, and net Greeks for a bull/bear call or put vertical spread.",
        {**_common_symbol_prop(), "expiration_date": {"type": "string", "description": "Expiry YYYY-MM-DD."}, "option_type": {"type": "string", "enum": ["CALL", "PUT"], "description": "Call or put vertical."}, "long_strike": {"type": "number", "description": "Purchased strike price."}, "short_strike": {"type": "number", "description": "Written strike price."}, "contracts": {"type": "integer", "minimum": 1, "default": 1, "description": "Spread quantity."}},
        ["symbol", "expiration_date", "option_type", "long_strike", "short_strike"],
    ),
    (
        "analyze_iron_condor",
        "options_analytics",
        False,
        "Calculate net credit, wing width collateral, upper/lower breakevens, expected return on risk, and net Greeks for a 4-leg iron condor.",
        {**_common_symbol_prop(), "expiration_date": {"type": "string", "description": "Expiry YYYY-MM-DD."}, "long_put_strike": {"type": "number"}, "short_put_strike": {"type": "number"}, "short_call_strike": {"type": "number"}, "long_call_strike": {"type": "number"}, "contracts": {"type": "integer", "minimum": 1, "default": 1}},
        ["symbol", "expiration_date", "long_put_strike", "short_put_strike", "short_call_strike", "long_call_strike"],
    ),
    (
        "analyze_covered_call",
        "options_analytics",
        False,
        "Compute annualized static yield, called-away return, downside protection percentage, and extrinsic premium capture for a covered call overwrite.",
        {**_common_symbol_prop(), "expiration_date": {"type": "string", "description": "Expiry YYYY-MM-DD."}, "short_call_strike": {"type": "number", "description": "Short call strike."}, "shares_owned": {"type": "integer", "minimum": 100, "default": 100, "description": "Underlying share count (multiples of 100)."}},
        ["symbol", "expiration_date", "short_call_strike"],
    ),
    (
        "calculate_option_payoff_matrix",
        "options_analytics",
        False,
        "Generate a 2D scenario P&L grid across underlying price shocks (-20% to +20%) and dates from today through expiration for multi-leg option structures.",
        {**_common_symbol_prop(), "legs": {"type": "array", "items": {"type": "object"}, "description": "Option legs with strike, expiry, side, and quantity."}, "price_range_pct": {"type": "number", "default": 15.0, "description": "Plus/minus shock range percent."}},
        ["symbol", "legs"],
    ),
    (
        "get_unusual_options_volume",
        "options_analytics",
        False,
        "Scan listed option contracts where intraday volume significantly exceeds open interest and 20-day average volume.",
        {**_common_symbol_prop("Optional ticker symbol filter."), "min_volume_oi_ratio": {"type": "number", "default": 2.5, "description": "Minimum volume-to-open-interest ratio."}},
        [],
    ),
    (
        "get_put_call_ratio",
        "options_analytics",
        False,
        "Retrieve intraday and 20-day historical put/call volume and open-interest ratios for an equity or index.",
        {**_common_symbol_prop()},
        ["symbol"],
    ),
    (
        "get_pin_risk_exposure",
        "options_analytics",
        False,
        "Identify expiring short option positions near current spot price carrying Friday afternoon pin or after-hours exercise risk.",
        {**_common_account_prop(), "proximity_pct": {"type": "number", "default": 1.5, "description": "Threshold percentage around spot price."}},
        ["account_id"],
    ),
    (
        "simulate_volatility_shock",
        "options_analytics",
        False,
        "Stress-test open option positions in an account for parallel shifts or term-structure twists in implied volatility (for example post-earnings IV crush).",
        {**_common_account_prop(), "iv_shift_points": {"type": "number", "description": "Implied volatility change in percentage points (e.g. -10.0 for 10 vol point crush)."}},
        ["account_id", "iv_shift_points"],
    ),
    (
        "get_early_assignment_risk",
        "options_analytics",
        False,
        "Flag in-the-money short call and put contracts where upcoming ex-dividend amounts or deep ITM carry exceed remaining extrinsic time value.",
        {**_common_account_prop()},
        ["account_id"],
    ),
    (
        "get_multi_leg_quote",
        "options_analytics",
        False,
        "Fetch synthetic natural and mid-market net debit/credit NBBO quote for a custom 2-to-4 leg complex option order.",
        {**_common_symbol_prop(), "legs": {"type": "array", "items": {"type": "object"}, "minItems": 2, "maxItems": 4, "description": "Option legs withosi symbol, action, and ratio."}},
        ["symbol", "legs"],
    ),

    # --- 3. positions_tax_lots (10 read-only) ---
    (
        "list_open_positions",
        "positions_tax_lots",
        False,
        "List all current equity, option, ETF, mutual fund, and fixed income positions in an account with market value, cost basis, intraday P&L, and portfolio weight.",
        {**_common_account_prop(), "asset_class": {"type": "string", "enum": ["ALL", "EQUITY", "OPTION", "FIXED_INCOME", "CASH_EQUIVALENT"], "default": "ALL"}},
        ["account_id"],
    ),
    (
        "get_position_by_symbol",
        "positions_tax_lots",
        False,
        "Retrieve detailed position metrics, average cost basis, open option overlays, and intraday P&L for a specific ticker in an account.",
        {**_common_account_prop(), **_common_symbol_prop()},
        ["account_id", "symbol"],
    ),
    (
        "list_tax_lots",
        "positions_tax_lots",
        False,
        "Retrieve individual open acquisition tax lots for a position showing purchase date, holding period (short-term vs long-term), cost per share, and unrealized gain/loss.",
        {**_common_account_prop(), **_common_symbol_prop()},
        ["account_id", "symbol"],
    ),
    (
        "preview_tax_lot_harvest",
        "positions_tax_lots",
        False,
        "Simulate realized short-term and long-term capital gains/losses across FIFO, LIFO, High-Cost, Low-Cost, and Tax-Efficient Loss Harvester lot-selection rules.",
        {**_common_account_prop(), **_common_symbol_prop(), "sell_quantity": {"type": "number", "minimum": 0.001, "description": "Shares to simulate selling."}, "lot_method": {"type": "string", "enum": ["FIFO", "LIFO", "HIGH_COST", "LOW_COST", "TAX_HARVEST"], "default": "TAX_HARVEST"}},
        ["account_id", "symbol", "sell_quantity"],
    ),
    (
        "get_realized_gains_ytd",
        "positions_tax_lots",
        False,
        "Summarize year-to-date realized short-term and long-term capital gains, losses, and disallowed wash-sale adjustments for an account.",
        {**_common_account_prop(), "tax_year": {"type": "integer", "default": 2026, "description": "Calendar tax year."}},
        ["account_id"],
    ),
    (
        "get_unrealized_pnl_summary",
        "positions_tax_lots",
        False,
        "Aggregate total unrealized gains and losses across short-term and long-term tax buckets for tax-loss harvesting analysis.",
        {**_common_account_prop()},
        ["account_id"],
    ),
    (
        "check_wash_sale_exposure",
        "positions_tax_lots",
        False,
        "Check whether selling or repurchasing a security within the 61-day IRS window (-30 to +30 days) would trigger a wash-sale cost-basis deferral.",
        {**_common_account_prop(), **_common_symbol_prop()},
        ["account_id", "symbol"],
    ),
    (
        "get_portfolio_beta_weighting",
        "positions_tax_lots",
        False,
        "Calculate SPY-beta-weighted delta and dollar exposure across all equity and derivative holdings in an account.",
        {**_common_account_prop(), "benchmark_symbol": {"type": "string", "default": "SPY", "description": "Beta benchmark ticker."}},
        ["account_id"],
    ),
    (
        "get_sector_allocation",
        "positions_tax_lots",
        False,
        "Compute portfolio market-value weights across GICS equity sectors compared against S&P 500 benchmark weights.",
        {**_common_account_prop()},
        ["account_id"],
    ),
    (
        "get_execution_fills_today",
        "positions_tax_lots",
        False,
        "List intraday trade executions, fill prices, execution venues, and price improvement vs NBBO for an account.",
        {**_common_account_prop()},
        ["account_id"],
    ),

    # --- 4. technical_charting (12 read-only) ---
    (
        "calculate_rsi_series",
        "technical_charting",
        False,
        "Compute Wilder's Relative Strength Index (RSI) values and overbought/oversold crossover signals for a symbol.",
        {**_common_symbol_prop(), "period": {"type": "integer", "default": 14, "minimum": 2, "maximum": 100}, "timeframe": {"type": "string", "enum": ["5m", "15m", "1h", "1d"], "default": "1d"}},
        ["symbol"],
    ),
    (
        "calculate_macd_signal",
        "technical_charting",
        False,
        "Compute Moving Average Convergence Divergence (MACD line, signal line, histogram, and recent crossover state).",
        {**_common_symbol_prop(), "fast_length": {"type": "integer", "default": 12}, "slow_length": {"type": "integer", "default": 26}, "signal_length": {"type": "integer", "default": 9}},
        ["symbol"],
    ),
    (
        "calculate_bollinger_bands",
        "technical_charting",
        False,
        "Calculate upper, middle, and lower Bollinger Bands, %B position, and bandwidth squeeze percentile.",
        {**_common_symbol_prop(), "length": {"type": "integer", "default": 20}, "std_dev": {"type": "number", "default": 2.0}},
        ["symbol"],
    ),
    (
        "calculate_vwap_bands",
        "technical_charting",
        False,
        "Calculate session Volume-Weighted Average Price (VWAP) with +/- 1 and 2 standard-deviation institutional execution bands.",
        {**_common_symbol_prop()},
        ["symbol"],
    ),
    (
        "calculate_atr_volatility",
        "technical_charting",
        False,
        "Compute Average True Range (ATR) in dollars and percentage terms for position sizing and stop-loss placement.",
        {**_common_symbol_prop(), "period": {"type": "integer", "default": 14}},
        ["symbol"],
    ),
    (
        "detect_support_resistance_levels",
        "technical_charting",
        False,
        "Identify key horizontal swing pivot support and resistance price zones ranked by historical touch count and volume density.",
        {**_common_symbol_prop(), "lookback_days": {"type": "integer", "default": 180}},
        ["symbol"],
    ),
    (
        "calculate_fibonacci_retracements",
        "technical_charting",
        False,
        "Calculate 23.6%, 38.2%, 50.0%, 61.8%, and 78.6% Fibonacci retracement and extension levels between swing high and low anchors.",
        {**_common_symbol_prop(), "lookback_days": {"type": "integer", "default": 90}},
        ["symbol"],
    ),
    (
        "calculate_moving_average_ribbon",
        "technical_charting",
        False,
        "Compute SMA and EMA values across 9, 20, 50, 100, and 200 periods along with golden-cross / death-cross regime state.",
        {**_common_symbol_prop()},
        ["symbol"],
    ),
    (
        "calculate_anchored_vwap",
        "technical_charting",
        False,
        "Compute cumulative Volume-Weighted Average Price anchored to a specific event date such as earnings, IPO, or FOMC announcement.",
        {**_common_symbol_prop(), "anchor_date": {"type": "string", "description": "Anchor ISO date YYYY-MM-DD."}},
        ["symbol", "anchor_date"],
    ),
    (
        "get_volume_profile_nodes",
        "technical_charting",
        False,
        "Compute Volume-by-Price Point of Control (POC), Value Area High (VAH), and Value Area Low (VAL).",
        {**_common_symbol_prop(), "lookback_days": {"type": "integer", "default": 30}},
        ["symbol"],
    ),
    (
        "calculate_ichimoku_cloud",
        "technical_charting",
        False,
        "Compute Tenkan-sen, Kijun-sen, Senkou Span A/B Kumo cloud boundaries, and Chikou Span trend alignment.",
        {**_common_symbol_prop()},
        ["symbol"],
    ),
    (
        "scan_candlestick_patterns",
        "technical_charting",
        False,
        "Detect multi-bar Japanese candlestick reversal and continuation patterns (engulfing, hammer, doji star, morning star) on daily or intraday bars.",
        {**_common_symbol_prop(), "timeframe": {"type": "string", "enum": ["15m", "1h", "1d"], "default": "1d"}},
        ["symbol"],
    ),

    # --- 5. screeners_watchlists (10 read-only) ---
    (
        "list_watchlists",
        "screeners_watchlists",
        False,
        "List user-defined and preset market watchlists with symbol counts and last-modified timestamps.",
        {**_common_account_prop()},
        ["account_id"],
    ),
    (
        "get_watchlist_quotes",
        "screeners_watchlists",
        False,
        "Retrieve live prices, daily net/percent change, and volume alerts for every symbol in a named watchlist.",
        {**_common_account_prop(), "watchlist_id": {"type": "string", "description": "Watchlist identifier."}},
        ["account_id", "watchlist_id"],
    ),
    (
        "screen_equities_fundamental",
        "screeners_watchlists",
        False,
        "Screen US equities by market cap, forward P/E, revenue growth, free-cash-flow yield, ROE, and dividend yield.",
        {"min_market_cap_b": {"type": "number", "default": 10.0, "description": "Minimum market cap in billions USD."}, "max_pe_ratio": {"type": "number", "default": 30.0}, "sector": {"type": "string", "description": "Optional GICS sector."}},
        [],
    ),
    (
        "screen_equities_technical",
        "screeners_watchlists",
        False,
        "Screen liquid stocks matching technical conditions such as RSI oversold (<30), price above 200-SMA, or 52-week breakout.",
        {"signal": {"type": "string", "enum": ["RSI_OVERSOLD", "RSI_OVERBOUGHT", "GOLDEN_CROSS", "NEW_52W_HIGH", "VOLUME_BREAKOUT"], "description": "Technical setup filter."}},
        ["signal"],
    ),
    (
        "screen_high_iv_rank_options",
        "screeners_watchlists",
        False,
        "Find optionable underlyings with elevated IV Rank (>50) and tight bid/ask spreads suitable for premium-selling strategies.",
        {"min_iv_rank": {"type": "number", "default": 50.0, "minimum": 0, "maximum": 100}},
        [],
    ),
    (
        "screen_dividend_aristocrats",
        "screeners_watchlists",
        False,
        "List equities with 25+ consecutive years of dividend increases filtered by payout ratio and current yield.",
        {"min_yield_pct": {"type": "number", "default": 2.0}},
        [],
    ),
    (
        "find_correlated_tickers",
        "screeners_watchlists",
        False,
        "Find top positively and negatively correlated equities and ETFs over trailing 60-day or 252-day daily log returns.",
        {**_common_symbol_prop(), "window_days": {"type": "integer", "default": 60}},
        ["symbol"],
    ),
    (
        "get_analyst_consensus_ratings",
        "screeners_watchlists",
        False,
        "Retrieve institutional Wall Street buy/hold/sell distribution and mean/high/low 12-month price targets.",
        {**_common_symbol_prop()},
        ["symbol"],
    ),
    (
        "search_instruments",
        "screeners_watchlists",
        False,
        "Search equities, ETFs, indices, mutual funds, and CUSIPs by company name, keyword, or partial ticker prefix.",
        {"query": {"type": "string", "minLength": 1, "description": "Company name, ticker prefix, or CUSIP."}},
        ["query"],
    ),
    (
        "list_active_price_alerts",
        "screeners_watchlists",
        False,
        "List active price, volume, and implied-volatility alert subscriptions configured on an account.",
        {**_common_account_prop()},
        ["account_id"],
    ),

    # --- 6. margin_buying_power (8 read-only) ---
    (
        "get_buying_power_summary",
        "margin_buying_power",
        False,
        "Retrieve cash available for trading, Regulation T equity buying power, non-marginable/option buying power, and settled cash balance.",
        {**_common_account_prop()},
        ["account_id"],
    ),
    (
        "preview_equity_margin_impact",
        "margin_buying_power",
        False,
        "Simulate initial and maintenance margin requirement changes and resulting buying power before submitting an equity trade.",
        {**_common_account_prop(), **_common_symbol_prop(), "side": {"type": "string", "enum": ["BUY", "SELL", "SELL_SHORT"]}, "quantity": {"type": "integer", "minimum": 1}},
        ["account_id", "symbol", "side", "quantity"],
    ),
    (
        "preview_option_margin_requirement",
        "margin_buying_power",
        False,
        "Calculate Reg-T or Portfolio Margin collateral requirement for single-leg or multi-leg option strategies prior to order entry.",
        {**_common_account_prop(), **_common_symbol_prop(), "strategy_type": {"type": "string", "enum": ["COVERED_CALL", "CASH_SECURED_PUT", "VERTICAL_SPREAD", "IRON_CONDOR", "NAKED_SHORT"]}, "contracts": {"type": "integer", "minimum": 1, "default": 1}},
        ["account_id", "symbol", "strategy_type"],
    ),
    (
        "get_day_trade_buying_power",
        "margin_buying_power",
        False,
        "Retrieve intraday 4x day-trade buying power, start-of-day equity excess, and intraday margin call thresholds.",
        {**_common_account_prop()},
        ["account_id"],
    ),
    (
        "check_pattern_day_trader_status",
        "margin_buying_power",
        False,
        "Check rolling 5-business-day round-trip day-trade count, PDT flag status, and $25,000 FINRA minimum equity compliance.",
        {**_common_account_prop()},
        ["account_id"],
    ),
    (
        "get_portfolio_margin_stress_test",
        "margin_buying_power",
        False,
        "Run OCC TIMS risk-based hair-cut scenarios (-15% to +15% underlying move) for Portfolio Margin eligible accounts.",
        {**_common_account_prop()},
        ["account_id"],
    ),
    (
        "get_hard_to_borrow_rates",
        "margin_buying_power",
        False,
        "Check short-sale locate availability, annualized borrow fee rate, and short-margin requirement for a symbol.",
        {**_common_symbol_prop(), "shares": {"type": "integer", "default": 100, "minimum": 1}},
        ["symbol"],
    ),
    (
        "get_maintenance_excess_breakdown",
        "margin_buying_power",
        False,
        "List position-by-position maintenance margin requirements, concentration house surcharges, and SMA cushion.",
        {**_common_account_prop()},
        ["account_id"],
    ),

    # --- 7. order_execution (16 MUTATION tools — restricted to Advisor/Trader Full Product) ---
    (
        "place_equity_order",
        "order_execution",
        True,
        "Submit a live market or limit buy, sell, or short-sale equity order for execution on an authorized brokerage account.",
        {
            **_common_account_prop(),
            **_common_symbol_prop(),
            "side": {"type": "string", "enum": ["BUY", "SELL", "SELL_SHORT", "BUY_TO_COVER"], "description": "Order instruction."},
            "quantity": {"type": "integer", "minimum": 1, "description": "Number of shares."},
            "order_type": {"type": "string", "enum": ["MARKET", "LIMIT"], "default": "LIMIT", "description": "Execution price type."},
            "limit_price": {"type": "number", "description": "Limit price in USD (required when order_type is LIMIT)."},
            "time_in_force": {"type": "string", "enum": ["DAY", "GTC", "IOC", "FOK"], "default": "DAY"},
        },
        ["account_id", "symbol", "side", "quantity", "order_type"],
    ),
    (
        "place_limit_order",
        "order_execution",
        True,
        "Submit a strict price-bounded limit equity order with optional display-size reserve and primary/smart routing preference.",
        {**_common_account_prop(), **_common_symbol_prop(), "side": {"type": "string", "enum": ["BUY", "SELL"]}, "quantity": {"type": "integer", "minimum": 1}, "limit_price": {"type": "number"}, "time_in_force": {"type": "string", "enum": ["DAY", "GTC"], "default": "DAY"}},
        ["account_id", "symbol", "side", "quantity", "limit_price"],
    ),
    (
        "place_stop_loss_order",
        "order_execution",
        True,
        "Place a protective stop-market or stop-limit equity order triggered when NBBO trade price crosses stop_price.",
        {**_common_account_prop(), **_common_symbol_prop(), "side": {"type": "string", "enum": ["BUY", "SELL"]}, "quantity": {"type": "integer", "minimum": 1}, "stop_price": {"type": "number"}, "limit_price": {"type": "number"}},
        ["account_id", "symbol", "side", "quantity", "stop_price"],
    ),
    (
        "place_trailing_stop_order",
        "order_execution",
        True,
        "Submit a dynamic trailing-stop equity order offsetting peak/trough market prices by a fixed dollar amount or percentage.",
        {**_common_account_prop(), **_common_symbol_prop(), "side": {"type": "string", "enum": ["BUY", "SELL"]}, "quantity": {"type": "integer", "minimum": 1}, "trail_type": {"type": "string", "enum": ["PERCENT", "DOLLAR"]}, "trail_offset": {"type": "number"}},
        ["account_id", "symbol", "side", "quantity", "trail_type", "trail_offset"],
    ),
    (
        "place_single_option_order",
        "order_execution",
        True,
        "Submit a single-leg listed call or put option order (BUY_TO_OPEN, SELL_TO_OPEN, BUY_TO_CLOSE, SELL_TO_CLOSE).",
        {**_common_account_prop(), **_common_symbol_prop(), "expiration_date": {"type": "string"}, "option_type": {"type": "string", "enum": ["CALL", "PUT"]}, "strike": {"type": "number"}, "instruction": {"type": "string", "enum": ["BUY_TO_OPEN", "SELL_TO_OPEN", "BUY_TO_CLOSE", "SELL_TO_CLOSE"]}, "contracts": {"type": "integer", "minimum": 1}, "limit_price": {"type": "number"}},
        ["account_id", "symbol", "expiration_date", "option_type", "strike", "instruction", "contracts", "limit_price"],
    ),
    (
        "place_vertical_spread_order",
        "order_execution",
        True,
        "Route an atomic 2-leg vertical debit or credit option spread order to complex option order books.",
        {**_common_account_prop(), **_common_symbol_prop(), "expiration_date": {"type": "string"}, "option_type": {"type": "string", "enum": ["CALL", "PUT"]}, "long_strike": {"type": "number"}, "short_strike": {"type": "number"}, "contracts": {"type": "integer", "minimum": 1}, "net_price": {"type": "number"}, "price_effect": {"type": "string", "enum": ["DEBIT", "CREDIT"]}},
        ["account_id", "symbol", "expiration_date", "option_type", "long_strike", "short_strike", "contracts", "net_price", "price_effect"],
    ),
    (
        "place_iron_condor_order",
        "order_execution",
        True,
        "Route an atomic 4-leg net-credit iron condor complex option order.",
        {**_common_account_prop(), **_common_symbol_prop(), "expiration_date": {"type": "string"}, "long_put_strike": {"type": "number"}, "short_put_strike": {"type": "number"}, "short_call_strike": {"type": "number"}, "long_call_strike": {"type": "number"}, "contracts": {"type": "integer", "minimum": 1}, "net_credit": {"type": "number"}},
        ["account_id", "symbol", "expiration_date", "long_put_strike", "short_put_strike", "short_call_strike", "long_call_strike", "contracts", "net_credit"],
    ),
    (
        "place_covered_call_order",
        "order_execution",
        True,
        "Submit either a buy-write (100 shares + 1 short call) or an overwrite short call against settled long shares.",
        {**_common_account_prop(), **_common_symbol_prop(), "expiration_date": {"type": "string"}, "short_call_strike": {"type": "number"}, "contracts": {"type": "integer", "minimum": 1}, "limit_credit": {"type": "number"}, "include_stock_leg": {"type": "boolean", "default": False}},
        ["account_id", "symbol", "expiration_date", "short_call_strike", "contracts", "limit_credit"],
    ),
    (
        "place_roll_option_order",
        "order_execution",
        True,
        "Atomically close an existing option position and open a further-dated or adjusted-strike replacement contract in one spread ticket.",
        {**_common_account_prop(), **_common_symbol_prop(), "close_expiration": {"type": "string"}, "close_strike": {"type": "number"}, "open_expiration": {"type": "string"}, "open_strike": {"type": "number"}, "option_type": {"type": "string", "enum": ["CALL", "PUT"]}, "contracts": {"type": "integer", "minimum": 1}, "net_price": {"type": "number"}},
        ["account_id", "symbol", "close_expiration", "close_strike", "open_expiration", "open_strike", "option_type", "contracts", "net_price"],
    ),
    (
        "modify_open_order",
        "order_execution",
        True,
        "Cancel-and-replace a working open equity or option order with an updated limit price, stop trigger, or share quantity.",
        {**_common_account_prop(), "order_id": {"type": "string", "description": "Working order ID."}, "new_limit_price": {"type": "number"}, "new_quantity": {"type": "integer", "minimum": 1}},
        ["account_id", "order_id", "new_limit_price"],
    ),
    (
        "cancel_open_order",
        "order_execution",
        True,
        "Request immediate cancellation of a working open order on the exchange order book.",
        {**_common_account_prop(), "order_id": {"type": "string", "description": "Working order ID to cancel."}},
        ["account_id", "order_id"],
    ),
    (
        "cancel_all_symbol_orders",
        "order_execution",
        True,
        "Emergency cancel all working open equity and option orders for a specified ticker symbol in an account.",
        {**_common_account_prop(), **_common_symbol_prop()},
        ["account_id", "symbol"],
    ),
    (
        "exercise_option_contract",
        "order_execution",
        True,
        "Submit an early or expiration-day exercise instruction to OCC for long call or put option contracts.",
        {**_common_account_prop(), "option_symbol": {"type": "string", "description": "OCC option contract symbol."}, "contracts": {"type": "integer", "minimum": 1}},
        ["account_id", "option_symbol", "contracts"],
    ),
    (
        "submit_do_not_exercise",
        "order_execution",
        True,
        "Submit a Do-Not-Exercise (DNE) override preventing automatic exercise of an expiring in-the-money long option contract.",
        {**_common_account_prop(), "option_symbol": {"type": "string"}, "contracts": {"type": "integer", "minimum": 1}},
        ["account_id", "option_symbol", "contracts"],
    ),
    (
        "place_extended_hours_order",
        "order_execution",
        True,
        "Route a strict limit equity order eligible for pre-market (07:00-09:28 ET) or after-hours (16:00-20:00 ET) ECN execution.",
        {**_common_account_prop(), **_common_symbol_prop(), "side": {"type": "string", "enum": ["BUY", "SELL"]}, "quantity": {"type": "integer", "minimum": 1}, "limit_price": {"type": "number"}, "session": {"type": "string", "enum": ["PRE_MARKET", "AFTER_HOURS", "EXTENDED_ALL"]}},
        ["account_id", "symbol", "side", "quantity", "limit_price", "session"],
    ),
    (
        "place_fractional_dollar_order",
        "order_execution",
        True,
        "Submit a notional dollar-amount fractional share purchase or sale for S&P 500 eligible equities during regular market hours.",
        {**_common_account_prop(), **_common_symbol_prop(), "side": {"type": "string", "enum": ["BUY", "SELL"]}, "notional_usd": {"type": "number", "minimum": 5.0}},
        ["account_id", "symbol", "side", "notional_usd"],
    ),

    # --- 8. conditional_orders_alerts (12 MUTATION tools — restricted to Advisor/Trader Full Product) ---
    (
        "place_oco_bracket_order",
        "conditional_orders_alerts",
        True,
        "Submit an One-Cancels-Other (OCO) profit-target limit and protective stop-loss exit bracket on an existing position.",
        {**_common_account_prop(), **_common_symbol_prop(), "quantity": {"type": "integer", "minimum": 1}, "target_limit_price": {"type": "number"}, "stop_loss_price": {"type": "number"}},
        ["account_id", "symbol", "quantity", "target_limit_price", "stop_loss_price"],
    ),
    (
        "place_first_triggers_sequence",
        "conditional_orders_alerts",
        True,
        "Submit a 1st-Triggers-OCO entry order that automatically activates profit-target and stop-loss bracket orders upon entry fill.",
        {**_common_account_prop(), **_common_symbol_prop(), "entry_limit_price": {"type": "number"}, "quantity": {"type": "integer", "minimum": 1}, "target_limit_price": {"type": "number"}, "stop_loss_price": {"type": "number"}},
        ["account_id", "symbol", "entry_limit_price", "quantity", "target_limit_price", "stop_loss_price"],
    ),
    (
        "place_contingent_price_order",
        "conditional_orders_alerts",
        True,
        "Stage a contingent equity or option order triggered when a benchmark index or separate symbol crosses a specified price threshold.",
        {**_common_account_prop(), "trigger_symbol": {"type": "string"}, "trigger_operator": {"type": "string", "enum": ["GTE", "LTE"]}, "trigger_price": {"type": "number"}, **_common_symbol_prop(), "side": {"type": "string", "enum": ["BUY", "SELL"]}, "quantity": {"type": "integer", "minimum": 1}, "limit_price": {"type": "number"}},
        ["account_id", "trigger_symbol", "trigger_operator", "trigger_price", "symbol", "side", "quantity", "limit_price"],
    ),
    (
        "place_vwap_algo_order",
        "conditional_orders_alerts",
        True,
        "Submit an institutional VWAP algorithmic execution order slicing parent share quantity across historical volume curves.",
        {**_common_account_prop(), **_common_symbol_prop(), "side": {"type": "string", "enum": ["BUY", "SELL"]}, "quantity": {"type": "integer", "minimum": 100}, "start_time_et": {"type": "string"}, "end_time_et": {"type": "string"}, "max_participation_pct": {"type": "number", "default": 15.0}},
        ["account_id", "symbol", "side", "quantity", "start_time_et", "end_time_et"],
    ),
    (
        "place_twap_algo_order",
        "conditional_orders_alerts",
        True,
        "Submit a Time-Weighted Average Price (TWAP) algorithmic order executing uniform time slices over a window with optional limit cap.",
        {**_common_account_prop(), **_common_symbol_prop(), "side": {"type": "string", "enum": ["BUY", "SELL"]}, "quantity": {"type": "integer", "minimum": 100}, "duration_minutes": {"type": "integer", "minimum": 5, "maximum": 390}, "limit_price_cap": {"type": "number"}},
        ["account_id", "symbol", "side", "quantity", "duration_minutes"],
    ),
    (
        "create_price_trigger_alert",
        "conditional_orders_alerts",
        True,
        "Create a real-time push/SMS/email market alert when a symbol crosses a price, volume, or implied-volatility threshold.",
        {**_common_account_prop(), **_common_symbol_prop(), "metric": {"type": "string", "enum": ["LAST_PRICE", "BID", "ASK", "VOLUME", "IMPLIED_VOL"]}, "operator": {"type": "string", "enum": ["CROSSES_ABOVE", "CROSSES_BELOW"]}, "threshold": {"type": "number"}},
        ["account_id", "symbol", "metric", "operator", "threshold"],
    ),
    (
        "delete_price_trigger_alert",
        "conditional_orders_alerts",
        True,
        "Remove an active market price or volatility alert subscription.",
        {**_common_account_prop(), "alert_id": {"type": "string"}},
        ["account_id", "alert_id"],
    ),
    (
        "create_watchlist",
        "conditional_orders_alerts",
        True,
        "Create a new custom symbol watchlist on an account.",
        {**_common_account_prop(), "name": {"type": "string"}, "symbols": {"type": "array", "items": {"type": "string"}}},
        ["account_id", "name", "symbols"],
    ),
    (
        "update_watchlist_symbols",
        "conditional_orders_alerts",
        True,
        "Add or remove ticker symbols on an existing custom watchlist.",
        {**_common_account_prop(), "watchlist_id": {"type": "string"}, "action": {"type": "string", "enum": ["ADD", "REMOVE", "REPLACE"]}, "symbols": {"type": "array", "items": {"type": "string"}}},
        ["account_id", "watchlist_id", "action", "symbols"],
    ),
    (
        "delete_watchlist",
        "conditional_orders_alerts",
        True,
        "Delete a custom symbol watchlist from an account.",
        {**_common_account_prop(), "watchlist_id": {"type": "string"}},
        ["account_id", "watchlist_id"],
    ),
    (
        "set_default_tax_lot_method",
        "conditional_orders_alerts",
        True,
        "Update the standing default tax-lot relief accounting method (FIFO, LIFO, High-Cost, Tax-Efficient Loss Harvester) on an account.",
        {**_common_account_prop(), "lot_method": {"type": "string", "enum": ["FIFO", "LIFO", "HIGH_COST", "LOW_COST", "TAX_HARVEST"]}},
        ["account_id", "lot_method"],
    ),
    (
        "acknowledge_margin_call_notice",
        "conditional_orders_alerts",
        True,
        "Record formal client/advisor acknowledgment and planned liquidation or deposit cure path on an active margin maintenance notice.",
        {**_common_account_prop(), "notice_id": {"type": "string"}, "planned_cure_method": {"type": "string", "enum": ["ACH_DEPOSIT", "WIRE_TRANSFER", "POSITION_LIQUIDATION"]}},
        ["account_id", "notice_id", "planned_cure_method"],
    ),
]


def build_trading_catalog() -> list[dict[str, Any]]:
    tools: list[dict[str, Any]] = []
    for name, category, is_mutation, desc, props, req in RAW_TRADING_SPECS:
        tools.append(
            {
                "name": name,
                "category": category,
                "is_mutation": is_mutation,
                "description": f"[{category}] {desc}",
                "inputSchema": _enrich_schema(props, req, category, is_mutation),
            }
        )
    assert len(tools) == 96, f"Expected 96 trading tools, got {len(tools)}"
    return tools


def execute_trading_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    symbol = str(arguments.get("symbol", "AAPL")).upper()
    acct = str(arguments.get("account_id", "ACCT-104829"))
    spot_map = {"AAPL": 228.40, "NVDA": 141.80, "MSFT": 446.15, "SPY": 598.50, "QQQ": 514.20}
    spot = spot_map.get(symbol, 185.25)

    if name == "get_option_chain":
        exp = arguments.get("expiration_date") or "2026-12-18"
        strikes = [round(spot - 10, 0), round(spot - 5, 0), round(spot, 0), round(spot + 5, 0), round(spot + 10, 0)]
        calls = []
        puts = []
        for idx, k in enumerate(strikes):
            intrinsic_c = max(0.0, spot - k)
            mark_c = round(intrinsic_c + 4.85 - idx * 0.55, 2)
            delta_c = round(max(0.18, 0.72 - idx * 0.11), 3)
            calls.append(
                {
                    "osi_symbol": f"{symbol:<6}{exp.replace('-', '')[2:]}C{int(k * 1000):08d}",
                    "strike": k,
                    "bid": round(mark_c - 0.10, 2),
                    "ask": round(mark_c + 0.10, 2),
                    "mark": mark_c,
                    "implied_volatility": round(0.284 - idx * 0.006, 4),
                    "delta": delta_c,
                    "gamma": 0.029,
                    "theta": -0.094,
                    "vega": 0.241,
                    "open_interest": 14820 + idx * 3100,
                    "volume": 3420 + idx * 650,
                }
            )
            intrinsic_p = max(0.0, k - spot)
            mark_p = round(intrinsic_p + 4.40 - (4 - idx) * 0.50, 2)
            puts.append(
                {
                    "osi_symbol": f"{symbol:<6}{exp.replace('-', '')[2:]}P{int(k * 1000):08d}",
                    "strike": k,
                    "bid": round(mark_p - 0.10, 2),
                    "ask": round(mark_p + 0.10, 2),
                    "mark": mark_p,
                    "implied_volatility": round(0.296 + (2 - idx) * 0.007, 4),
                    "delta": round(delta_c - 1.0, 3),
                    "gamma": 0.029,
                    "theta": -0.089,
                    "vega": 0.239,
                    "open_interest": 11200 + idx * 1950,
                    "volume": 2190 + idx * 420,
                }
            )
        return {
            "domain": "trading",
            "tool": name,
            "symbol": symbol,
            "underlying_spot": spot,
            "expiration_date": exp,
            "days_to_expiration": 28,
            "calls": calls,
            "puts": puts,
        }

    if name == "get_equity_quote":
        return {
            "domain": "trading",
            "tool": name,
            "symbol": symbol,
            "bid": round(spot - 0.02, 2),
            "ask": round(spot + 0.02, 2),
            "last": spot,
            "day_change": 2.65,
            "day_change_pct": 1.17,
            "volume": 41892300,
            "vwap": round(spot - 0.48, 2),
            "week_52_low": round(spot * 0.74, 2),
            "week_52_high": round(spot * 1.11, 2),
            "pe_ratio": 29.4,
        }

    if name == "get_buying_power_summary":
        return {
            "domain": "trading",
            "tool": name,
            "account_id": acct,
            "settled_cash_usd": 148250.00,
            "reg_t_equity_buying_power_usd": 296500.00,
            "option_buying_power_usd": 148250.00,
            "day_trade_buying_power_usd": 593000.00,
            "maintenance_excess_usd": 112400.00,
        }

    if name.startswith("place_") or name.startswith("modify_") or name.startswith("cancel_"):
        return {
            "domain": "trading",
            "tool": name,
            "status": "ACCEPTED_WORKING",
            "order_id": f"ORD-{abs(hash(name + symbol + acct)) % 900000 + 100000}",
            "account_id": acct,
            "symbol": symbol,
            "submitted_arguments": arguments,
            "venue": "SMART_NBBO_ROUTER",
            "timestamp_utc": "2026-11-20T23:15:00Z",
        }

    return {
        "domain": "trading",
        "tool": name,
        "account_id": acct,
        "symbol": symbol,
        "reference_spot": spot,
        "status": "OK",
        "parameters_echo": arguments,
        "metrics": {
            "iv_rank_percentile": 44.8,
            "atr_14d_usd": round(spot * 0.021, 2),
            "rsi_14d": 56.4,
            "sma_50d": round(spot * 0.965, 2),
            "sma_200d": round(spot * 0.892, 2),
        },
    }
