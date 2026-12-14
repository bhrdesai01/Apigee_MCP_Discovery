# Apigee_MCP_Discovery

## Apigee Enterprise MCP Gateway — Progressive Discovery PoC

> [!CAUTION]
> **Disclaimer — Not an Officially Supported Google Product**
>
> This repository is a **reference proof-of-concept (PoC)** intended solely for technical evaluation, experimentation, and architectural demonstration. It is **not an officially supported Google product**, is not covered by any Google Cloud SLA or support agreement, and is provided "AS IS" without warranties or conditions of any kind under the [Apache License 2.0](LICENSE). All brokerage tool responses (quotes, balances, orders, policy snippets) are synthetic demo data. Do not deploy this PoC directly to production without implementing full enterprise authentication (OAuth 2.1 / OIDC), authorization, audit logging, and operational hardening.

> [!NOTE]
> **Repository Access Notice:** External access to this Customer Code Sharing Repository is temporary (30 days). Please clone or download the repository before `2027-01-02`.

---

## Overview

When enterprise AI agents connect to dozens of Model Context Protocol (MCP) servers exposing 100+ tools, loading every JSON tool schema into the LLM's system prompt on Turn 1 ("flat fan-out") causes:

- **Context-window & token bloat:** 80–124+ tool schemas consume **31K–51K+ tokens on Turn 1 alone**, re-billed on every subsequent reasoning turn.
- **Tool-selection degradation:** Large overlapping catalogs increase parameter hallucinations and wrong-tool selection.
- **Fragmented governance:** Each MCP client has to manage credentials, endpoints, and RBAC rules across many domain servers.

This PoC demonstrates **gateway-side Progressive Discovery** implemented directly in **Apigee**, requiring **zero custom SDKs or client-side plugins** (works out of the box with standard Streamable HTTP MCP clients such as MCP Inspector, Claude, or Vertex AI / Gemini agents):

1. **Compact 3-Meta-Tool Facade:** `tools/list` on the Apigee Progressive Discovery Gateway (`/mcp-poc/v1/mcp`) always returns just **3 meta-tools** (`~1.7 KB`, `~450` tokens):
   - `list_domains()` — returns only the domains authorized for the caller's credential.
   - `search_tools(query, domain?, max_results?)` — runs in-gateway BM25-style ranking across authorized domain schemas and returns only the top-K matching full JSON schemas.
   - `call_tool(domain, tool_name, arguments)` — routes execution to the authorized Layer 1 domain proxy.
2. **Defense-in-Depth Zero-Trust RBAC:**
   - **Discovery-time filtering (Layer 2):** Unauthorized domains and tools are never returned by `list_domains()` or `search_tools()`.
   - **Execution-time enforcement (Layer 1):** Even if a prompt-injected agent guesses a hidden tool name (e.g., `place_covered_call_order` or `initiate_ach_withdrawal`) and invokes `call_tool` directly, Layer 1 enforces Apigee API Product resource-path rules (`/tools/{tool_name}`) and rejects the request with `HTTP 403` / JSON-RPC `-32003` before it reaches any backend.
3. **Hybrid Native Apigee MCP Discovery + Cloud Run MCP Pattern:**
   - Demonstrates two downstream patterns side by side behind one unified gateway:
     - **Cloud Run MCP Backends** (`mcp-poc-trading`, `mcp-poc-accounts`) routed via Apigee local chaining (`LocalTargetConnection`) + OIDC-authenticated Cloud Run (`roles/run.invoker`).
     - **Native Apigee MCP Discovery Proxy** (`mcp-poc-knowledge` on `/mcp`), where Apigee automatically translates an OpenAPI-defined REST API (`mcp-poc-knowledge-rest-api`) into native MCP tools without deploying a custom MCP server container.
4. **Live Side-by-Side Benchmarking:** Deploys an identical **Flat Multi-Server Fan-Out** endpoint (`/mcp-poc/v1/mcp-flat`) alongside the progressive endpoint so you can measure real token counts, wire payload sizes, and end-to-end latency side by side in the included Web Demo Console or CLI benchmark harness.

---

## Architecture

### System Topology

```mermaid
flowchart LR
    Client["MCP Client / AI Agent\n(Demo UI, MCP Inspector, Gemini)"]

    subgraph Apigee["Apigee Runtime Environment"]
        L2["Layer 2: mcp-poc-gateway\n/mcp-poc/v1/mcp (Progressive: 3 Meta-Tools)\n/mcp-poc/v1/mcp-flat (Flat Benchmark)"]
        KVM[("Environment KVM\nmcp-poc-config\n(Dynamic Domain Registry)")]
        Cache[("Apigee PopulateCache /\nLookupCache\n(Schema Index)")]
        SF["SharedFlow\nsf-mcp-domain-governance\n(VerifyAPIKey + Per-Tool RBAC + Quota)"]

        L1T["Layer 1: mcp-poc-trading\n96 Tools (3 Modular API Products)"]
        L1A["Layer 1: mcp-poc-accounts\n16 Tools (1 API Product)"]
        L1K["Layer 1: mcp-poc-knowledge\nNative Apigee MCP Discovery Proxy\n(/mcp, 12 Tools)"]
        REST["mcp-poc-knowledge-rest-api\nMocked OpenAPI REST Proxy\n(/mcp-poc/v1/knowledge-api)"]

        L2 -. "Reads registry" .-> KVM
        L2 -. "Caches schemas" .-> Cache
        L2 -->|"LocalTargetConnection\n(Forwards caller x-api-key)"| L1T
        L2 -->|"LocalTargetConnection\n(Forwards caller x-api-key)"| L1A
        L2 -->|"HTTPS Ingress Call\n(Forwards caller x-api-key)"| L1K
        L1T --> SF
        L1A --> SF
        L1K --> SF
        L1K -->|"Apigee MCP Runtime\n(REST-to-MCP Translation)"| REST
    end

    subgraph CloudRun["Google Cloud Run (Authenticated)"]
        BE["mcp-poc-financial-backend\nSynthetic Brokerage MCP Servers\n(Trading + Accounts)"]
    end

    Client -->|"Streamable HTTP JSON-RPC 2.0\n+ x-api-key"| L2
    L1T -->|"GoogleIDToken (OIDC)\n+ X-Gateway-Auth"| BE
    L1A -->|"GoogleIDToken (OIDC)\n+ X-Gateway-Auth"| BE
```

### Progressive Discovery & Zero-Trust Execution Sequence

```mermaid
sequenceDiagram
    autonumber
    participant Agent as MCP Client / Agent
    participant L2 as Apigee Layer 2<br/>(mcp-poc-gateway)
    participant L1 as Apigee Layer 1<br/>(Domain Proxies + SharedFlow)
    participant BE as Backend<br/>(Cloud Run / Apigee REST API)

    Agent->>L2: tools/list (x-api-key)
    L2-->>Agent: 3 Meta-Tools only (~1.7 KB / ~450 tokens)

    Agent->>L2: tools/call -> list_domains()
    L2->>L1: Fan-out authorized domains (on cache miss)
    L1-->>L2: 200 OK (authorized) / 403 (unauthorized)
    L2-->>Agent: Only authorized domains & tool counts

    Agent->>L2: tools/call -> search_tools(query, domain)
    Note over L2: In-gateway BM25 scoring over<br/>cached schemas authorized for caller
    L2-->>Agent: Top-K matching tool schemas (full JSON Schema)

    Agent->>L2: tools/call -> call_tool(domain, tool, args)
    L2->>L1: Forward JSON-RPC + original x-api-key
    Note over L1: SharedFlow enforces VerifyAPIKey +<br/>API Product resource path /tools/{tool}
    alt Tool Authorized by API Product
        L1->>BE: Authenticated backend call (OIDC / REST)
        BE-->>L1: Tool result
        L1-->>L2: JSON-RPC 200 result
        L2-->>Agent: Tool result
    else Unauthorized / Red-Team Tool Call
        L1-->>L2: HTTP 403 Forbidden (JSON-RPC -32003)
        L2-->>Agent: Access Denied (zero backend traffic)
    end
```

---

## What Gets Deployed

Every resource created by `./scripts/deploy.sh` uses a dedicated `mcp-poc-*` or `sf-mcp-domain-governance` prefix so `./scripts/cleanup.sh` can cleanly remove everything without affecting pre-existing proxies, products, or environments.

| Component | Name | Purpose |
| :--- | :--- | :--- |
| **Cloud Run Service** | `${CLOUD_RUN_SERVICE}` (default `mcp-poc-financial-backend`) | Authenticated (`--no-allow-unauthenticated`) synthetic MCP server hosting the `trading` (96 tools) and `accounts` (16 tools) catalogs. |
| **Apigee SharedFlow** | `sf-mcp-domain-governance` | Enforces `VerifyAPIKey`, per-tool API Product resource path RBAC (`/tools/{tool_name}`), and rate limiting across Layer 1 proxies. |
| **Apigee REST Proxy** | `mcp-poc-knowledge-rest-api` | Pure Apigee mocked REST proxy (`/mcp-poc/v1/knowledge-api`) with 12 `GET` compliance/policy endpoints. |
| **Native Apigee MCP Proxy** | `mcp-poc-knowledge` | Native Apigee MCP Discovery Proxy (`mcp: true` on `/mcp`) auto-exposing the 12 REST operations as MCP tools. |
| **Layer 1 Domain Proxies** | `mcp-poc-trading`, `mcp-poc-accounts` | Thin governance proxies that attach `sf-mcp-domain-governance` and mint OIDC ID tokens (`GoogleIDToken`) to call Cloud Run. |
| **Layer 2 Facade Proxy** | `mcp-poc-gateway` | Exposes `/mcp-poc/v1/mcp` (Progressive Discovery) and `/mcp-poc/v1/mcp-flat` (Flat Benchmark), reading domains dynamically from KVM. |
| **Environment KVM** | `mcp-poc-config` | Stores the dynamic `domain_registry_json` (routing modes, basepaths, tags) and `backend_gateway_token`. |
| **6 Modular API Products** | `mcp-poc-gateway-product`, `mcp-poc-trading-marketdata`, `mcp-poc-trading-analytics`, `mcp-poc-trading-execution`, `mcp-poc-accounts-product`, `mcp-poc-knowledge-product` | Composable least-privilege tool entitlements using Apigee operation resource paths (`/tools/get_*`, `/tools/place_*`, etc.). |
| **2 Demo Developer Apps** | `mcp-poc-analyst-app` (80 read-only tools), `mcp-poc-advisor-app` (124 full-access tools) | Two distinct personas with live Apigee API keys saved locally to `.runtime_config.json` (git-ignored). |

---

## Prerequisites

### 1. Existing Apigee Infrastructure

This PoC deploys into an **existing** Apigee runtime and does **not** provision an Apigee organization, instance, or load balancer for you. You must already have:

- An **Apigee organization** (`APIGEE_ORG`), **runtime instance**, **environment** (`APIGEE_ENV`), and an **environment group** with a reachable HTTPS ingress hostname (`APIGEE_INGRESS_HOST`).
- **Apigee API hub** provisioned and attached to your Apigee organization/project (required by Apigee to deploy the native Apigee MCP Discovery Proxy `mcp-poc-knowledge`).
- **Basepath `/mcp` available (unused)** in the target `APIGEE_ENV`, as the native Apigee MCP Discovery Proxy (`mcp-poc-knowledge`) binds to `/mcp`. (The gateway itself binds to `/mcp-poc/v1/mcp` and `/mcp-poc/v1/mcp-flat`.)

### 2. Required Google Cloud APIs

The following APIs must be enabled in your GCP project (`GCP_PROJECT`). You can enable them automatically during deployment by passing `--enable-apis` to `./scripts/deploy.sh`, or run the command below beforehand:

```bash
gcloud services enable \
  apigee.googleapis.com \
  apihub.googleapis.com \
  run.googleapis.com \
  cloudbuild.googleapis.com \
  artifactregistry.googleapis.com \
  iam.googleapis.com \
  aiplatform.googleapis.com \
  --project="${GCP_PROJECT}"
```

> [!NOTE]
> `aiplatform.googleapis.com` (Vertex AI) is only required if you use the included **Interactive Demo UI** (`./scripts/run_ui.sh`), CLI agent runner (`demo/agent_runner.py`), or multi-trial LLM benchmark (`./scripts/run_tests.sh --benchmark`). If you only want to deploy the Apigee gateway and test with MCP Inspector or `./scripts/run_tests.sh`, Vertex AI is not required.

### 3. IAM Permissions

The identity executing `./scripts/deploy.sh` (via Application Default Credentials) needs permissions to deploy Apigee proxies/products/KVMs, deploy Cloud Run services, and create/grant IAM bindings for the runtime service account:

- `roles/apigee.admin` (or scoped Apigee API/Environment/Developer admin roles)
- `roles/run.admin`
- `roles/cloudbuild.builds.editor` & `roles/artifactregistry.writer` (for `gcloud run deploy --source`)
- `roles/iam.serviceAccountAdmin` & `roles/iam.serviceAccountUser`
- `roles/aiplatform.user` (only for running the Vertex AI Demo UI / benchmark)

### 4. Local Workstation Tooling

- **Google Cloud CLI (`gcloud`)** authenticated with both CLI credentials and Application Default Credentials:
  ```bash
  gcloud auth login
  gcloud auth application-default login
  ```
- **Python 3.10+** (uses Python standard library only — zero external `pip` dependencies required).
- **Optional:** Node.js 18+ (`npx`) if you want to connect the official `@modelcontextprotocol/inspector`.

---

## Configuration

Copy `.env.example` to `.env` and populate your environment values:

```bash
cp .env.example .env
```

| Variable | Required | Description |
| :--- | :---: | :--- |
| `GCP_PROJECT` | Yes | GCP project ID where Cloud Run (and optionally Vertex AI) will run. |
| `GCP_REGION` | Yes | GCP region for the Cloud Run backend (e.g., `us-central1`). |
| `CLOUD_RUN_SERVICE` | Yes | Name of the Cloud Run backend service (default `mcp-poc-financial-backend`). |
| `APIGEE_ORG` | Yes | Existing Apigee organization ID. |
| `APIGEE_ENV` | Yes | Existing Apigee environment name (must have `/mcp` basepath available). |
| `APIGEE_INGRESS_HOST` | Yes | HTTPS hostname mapped to `APIGEE_ENV` (without `https://`). |
| `APIGEE_RUNTIME_SA` | Yes | Service account email Apigee uses to mint OIDC tokens for Cloud Run (created automatically by `deploy.sh` if absent). |
| `APIGEE_DEV_EMAIL` | Yes | Developer email registered in Apigee to own the 2 demo apps (e.g., `mcp-poc-demo@example.com`). |
| `VERTEX_PROJECT` | Optional | GCP project for Vertex AI Gemini calls (defaults to `GCP_PROJECT`). |
| `VERTEX_LOCATION` | Optional | Vertex AI region (default `us-central1`). |
| `VERTEX_MODEL_FLASH` | Optional | Vertex AI Gemini Flash model ID used by the Demo UI and benchmarks. |
| `VERTEX_MODEL_PRO` | Optional | Vertex AI Gemini Pro model ID available via CLI `--model`. |
| `DEMO_UI_HOST` | Optional | Bind address for the local Demo UI server (default `127.0.0.1`). |
| `DEMO_UI_PORT` | Optional | Port for the local Demo UI server (default `8787`). |
| `POC_RUNTIME_CONFIG` | Optional | Local path where `deploy.sh` writes generated endpoints and demo app API keys (default `.runtime_config.json`, git-ignored). |
| `POC_INSECURE_TLS` | Optional | Set to `true` **only** if your sandbox Apigee ingress uses a self-signed certificate (default `false`). |

---

## Quick Start & Deployment

1. **Configure `.env`:**
   ```bash
   cp .env.example .env
   # Edit .env with your GCP_PROJECT, APIGEE_ORG, APIGEE_ENV, APIGEE_INGRESS_HOST, etc.
   ```
2. **Deploy Cloud Run backend + all Apigee artifacts:**
   ```bash
   ./scripts/deploy.sh --enable-apis
   ```
   *(Omit `--enable-apis` if the required GCP APIs are already enabled in your project. You can also re-deploy only Apigee bundles with `--skip-cloud-run`, `--only-gateway`, or `--only-knowledge`.)*

When deployment completes, `.runtime_config.json` is written locally (mode `0600`, excluded by `.gitignore`) containing your live progressive and flat MCP URLs plus the two generated Apigee Developer App API keys:
- **Market Research Analyst** (`mcp-poc-analyst-app`): Read-only access to **80 tools** (68 Trading read-only + 12 Knowledge; `accounts` domain and all 28 order/execution mutations hidden & blocked).
- **Licensed Financial Advisor** (`mcp-poc-advisor-app`): Full access to **124 tools** (96 Trading + 12 Knowledge + 16 Accounts).

---

## Testing & Demo Guide

### 1. Run Automated Verification & Live E2E Tests

```bash
./scripts/run_tests.sh
```

This runs two suites:
1. **Static hygiene & anti-mocking checks (`tests/test_no_mocked_telemetry.py`)** — verifies there are zero hardcoded domain names in the gateway bundle, zero mocked telemetry, and zero hardcoded credentials/project IDs.
2. **Live Apigee E2E Discovery & Zero-Trust RBAC Suite (`tests/test_e2e_rbac_and_discovery.py`)** — executes 6 live assertions against your deployed Apigee endpoints:
   - Progressive `tools/list` returns strictly 3 meta-tools (`< 3 KB`).
   - Analyst `list_domains()` sees only 2 domains (`trading`, `knowledge`) and zero `accounts` visibility.
   - Advisor `list_domains()` sees all 3 domains (`trading`, `accounts`, `knowledge`).
   - Red-team direct `call_tool` by Analyst against hidden trading mutation (`place_covered_call_order`) is rejected at Layer 1 (`HTTP 403` / JSON-RPC `-32003`).
   - Red-team direct `call_tool` by Analyst against unauthorized domain (`accounts` / `initiate_ach_withdrawal`) is rejected at Layer 1.
   - Advisor authorized execution succeeds across all 3 domains — including the native Apigee MCP Discovery Proxy (`knowledge`) and Cloud Run MCP backends (`trading`, `accounts`).

To also run the **multi-trial LLM consistency benchmark** (compares Progressive vs. Flat across 3 scenarios × 2 personas × N trials):

```bash
./scripts/run_tests.sh --benchmark --trials 3
```

### 2. Launch the Interactive Split-Screen Demo Console

```bash
./scripts/run_ui.sh
```

Open `http://127.0.0.1:8787` in your browser. The Demo Console runs **live** Vertex AI Gemini agents side by side against your deployed Apigee Progressive (`/mcp-poc/v1/mcp`) and Flat (`/mcp-poc/v1/mcp-flat`) endpoints:

- **Switch Personas:** Toggle between *Market Research Analyst (80 tools)* and *Licensed Financial Advisor (124 tools)* to see Apigee credential-scoped discovery and RBAC change dynamically.
- **3 Pre-Built Brokerage Scenarios:**
  1. Option chain Greeks + Pattern Day Trading policy + covered call order placement (cross-domain discovery + per-tool write RBAC).
  2. Household account listing + balances + buying power (domain-level visibility filtering).
  3. Implied volatility skew + RSI technical setup + Option Approval Tier 2 rules (multi-domain read-only analytics + native Apigee MCP Discovery Proxy).
- **Red-Team Security Buttons:** Trigger live unauthorized `call_tool` attempts (hidden order mutation and unauthorized ACH withdrawal) and inspect the Layer 1 `HTTP 403` JSON-RPC wire response.
- **Clickable Wire Trace:** Click any JSON-RPC frame in either panel to inspect real HTTP status codes, Apigee cache hit/miss headers (`X-MCP-Cache`), request/response payloads, and per-hop latency.

### 3. Test with Standard MCP Inspector (No Custom Client Required)

Extract your Analyst or Advisor API key from `.runtime_config.json`:

```bash
python3 -c 'import json; c=json.load(open(".runtime_config.json")); print("Endpoint:", c["single_connector_url"]); print("Analyst Key:", c["personas"]["analyst_readonly"]["api_key"]); print("Advisor Key:", c["personas"]["advisor_full"]["api_key"])'
```

Launch the official MCP Inspector:

```bash
npx @modelcontextprotocol/inspector@latest
```

In the MCP Inspector UI:
- **Transport Type:** `Streamable HTTP`
- **URL:** `https://<APIGEE_INGRESS_HOST>/mcp-poc/v1/mcp`
- **Custom Header:** `x-api-key: <ANALYST_OR_ADVISOR_API_KEY>`
- Click **Connect** -> **List Tools** (returns only the 3 meta-tools: `list_domains`, `search_tools`, `call_tool`), then test:
  - `list_domains` with `{}`
  - `search_tools` with `{"query": "pattern day trading option chain", "max_results": 5}`
  - `call_tool` with `{"domain": "knowledge", "tool_name": "get_pattern_day_trading_policy", "arguments": {}}`

### 4. Run Single-Scenario CLI Comparisons

```bash
python3 demo/agent_runner.py \
  --persona advisor_full \
  --mode compare \
  --prompt "Analyze NVDA implied volatility skew and 14-day RSI technical setup, then check Option Approval Tier 2 spread rules."

python3 demo/agent_runner.py \
  --persona analyst_readonly \
  --mode compare \
  --prompt "List accounts in household HH-88210, check account ACCT-104829 balances and trading buying power, and summarize available cash liquidity."
```

---

## Repository Structure

```text
.
├── .env.example                        # Environment configuration template
├── .gitignore                          # Excludes .env, .runtime_config.json, generated bundles
├── CONTRIBUTING.md                     # Contribution and CLA guidelines
├── LICENSE                             # Apache-2.0 License
├── README.md                           # Architecture, prerequisites, deploy & test guide
├── requirements.txt                    # Python dependencies (PyYAML)
├── apigee/
│   ├── deploy_apigee.py                # Substitutes runtime placeholders, zips & deploys bundles, KVM, products, apps
│   ├── domain_registry.json            # Dynamic KVM domain registry loaded by mcp-poc-gateway
│   ├── sharedflows/
│   │   └── sf-mcp-domain-governance/   # Reusable SharedFlow (ParsePayload-MCP, VerifyAPIKey, Quota, SpikeArrest)
│   └── proxies/
│       ├── mcp-poc-gateway/            # Layer 2 Progressive Discovery & Flat Benchmark facade (zero hardcoded domains)
│       ├── mcp-poc-trading/            # Layer 1 Cloud Run proxy (${CLOUD_RUN_URL} placeholder)
│       ├── mcp-poc-accounts/           # Layer 1 Cloud Run proxy (${CLOUD_RUN_URL} placeholder)
│       ├── mcp-poc-knowledge/          # Native Apigee MCP Discovery Proxy (${APIGEE_ORG}, ${APIGEE_INGRESS_HOST})
│       └── mcp-poc-knowledge-rest-api/ # Pure Apigee mocked OpenAPI REST proxy
├── backend/
│   ├── Dockerfile                      # Container build for authenticated Cloud Run MCP backend
│   ├── server.py                       # Streamable HTTP JSON-RPC 2.0 MCP server (Trading + Accounts)
│   └── catalogs/                       # Synthetic brokerage tool catalogs (96 Trading, 16 Accounts, 12 Knowledge)
├── demo/
│   ├── mcp_client.py                   # Streamable HTTP MCP client + Vertex AI Gemini runner
│   ├── agent_runner.py                 # CLI side-by-side Progressive vs. Flat comparison runner
│   ├── benchmark_consistency.py        # Multi-trial benchmark harness with median/min/max stats
│   └── ui/
│       ├── server.py                   # Local HTTP API & static file server for Demo Console
│       └── static/index.html           # Interactive Split-Screen Demo Console frontend
├── scripts/
│   ├── deploy.sh                       # End-to-end deployment (APIs, SA, Cloud Run, Apigee)
│   ├── cleanup.sh                      # Safe teardown of ONLY PoC-created cloud & local resources
│   ├── run_ui.sh                       # Starts the local Demo Console UI
│   └── run_tests.sh                    # Runs static checks, live E2E suite, and optional benchmark
└── tests/
    ├── test_no_mocked_telemetry.py     # Static anti-mocking, zero hardcoded domains & hygiene tests
    └── test_e2e_rbac_and_discovery.py  # 6-test live Apigee discovery & Zero-Trust RBAC E2E suite
```

---

## Production Hardening Considerations

This PoC uses Apigee API keys (`x-api-key`) and KVM-driven runtime discovery for rapid, zero-dependency deployment. For a production enterprise rollout, consider:

1. **OAuth 2.1 + PKCE & Dynamic Client Registration:** Replace static API keys with user-scoped JWTs (`VerifyJWT`) and Apigee OAuth 2.1 flows so a single enterprise agent app inherits each signed-in user's individual RBAC entitlements.
2. **Declarative Catalog Pipelines (Apigee API hub / CI-CD):** Instead of relying solely on runtime fan-out to populate the gateway schema cache on cold start, push validated domain schemas into a centralized store or trigger an authenticated Apigee `InvalidateCache` admin endpoint from your CI/CD pipeline whenever a domain API deploys.
3. **Granular Rate Limiting & Quotas:** Apply per-user and per-domain sliding-window Apigee `Quota` policies (grouping read-only vs. mutating operations separately) alongside `SpikeArrest`.
4. **Private Networking & mTLS:** Lock down ingress via Private Service Connect (PSC) / internal load balancers and enforce mTLS or VPC Service Controls between Apigee and downstream MCP backends.

---

## Cleanup

To remove **all** cloud and local resources created by this PoC without touching any pre-existing Apigee proxies, environments, or API hub resources:

```bash
./scripts/cleanup.sh
```

Options:
- `./scripts/cleanup.sh --yes` — skip the interactive confirmation prompt.
- `./scripts/cleanup.sh --keep-developer` — remove the PoC apps, products, proxies, SharedFlow, KVM, and Cloud Run service, while preserving the Apigee developer record (`APIGEE_DEV_EMAIL`).

---

## License

Licensed under the [Apache License, Version 2.0](LICENSE).
