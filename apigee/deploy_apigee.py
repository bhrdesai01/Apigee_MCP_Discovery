#!/usr/bin/env python3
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

"""Packages and deploys the Apigee SharedFlow, Layer 1 Domain Proxies, and Layer 2 Gateway.

All Apigee proxy and SharedFlow XML, JavaScript, and OpenAPI definitions live as
standalone bundles under `apigee/proxies/` and `apigee/sharedflows/`. At deploy time,
this script copies each bundle into a temporary build directory, substitutes runtime
placeholders (`${APIGEE_ORG}`, `${APIGEE_INGRESS_HOST}`, `${CLOUD_RUN_URL}`), zips the
staged bundles, and deploys them along with the KVM domain registry, 6 modular API
Products, and 2 demo Developer Apps.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import pathlib
import re
import secrets
import shutil
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from typing import Any

POC_ROOT = pathlib.Path(__file__).resolve().parent.parent
APIGEE_DIR = POC_ROOT / "apigee"
PROXIES_DIR = APIGEE_DIR / "proxies"
SHAREDFLOWS_DIR = APIGEE_DIR / "sharedflows"
DOMAIN_REGISTRY_PATH = APIGEE_DIR / "domain_registry.json"

sys.path.insert(0, str(POC_ROOT / "backend"))

from catalogs import (  # noqa: E402
    build_accounts_catalog,
    build_knowledge_catalog,
    build_trading_catalog,
)

SHAREDFLOW_NAME = "sf-mcp-domain-governance"
PROXY_NAMES = [
    "mcp-poc-knowledge-rest-api",
    "mcp-poc-trading",
    "mcp-poc-accounts",
    "mcp-poc-knowledge",
    "mcp-poc-gateway",
]
TEMPLATE_SUFFIXES = {".xml", ".yaml", ".yml", ".json"}
UNRESOLVED_TOKEN_RE = re.compile(r"\$\{[A-Z0-9_]+\}")


def get_adc_token() -> str:
    return subprocess.check_output(
        ["gcloud", "auth", "application-default", "print-access-token"],
        text=True,
    ).strip()


def apigee_req(
    token: str,
    org: str,
    method: str,
    path: str,
    body: dict[str, Any] | bytes | None = None,
    content_type: str = "application/json",
) -> tuple[int, Any]:
    url = f"https://apigee.googleapis.com/v1/organizations/{org}{path}"
    headers = {
        "Authorization": f"Bearer {token}",
        "x-goog-user-project": org,
    }
    raw: bytes | None = None
    if isinstance(body, bytes):
        raw = body
        headers["Content-Type"] = content_type
    elif body is not None:
        raw = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = content_type

    req = urllib.request.Request(url, data=raw, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            txt = resp.read().decode("utf-8")
            return resp.status, json.loads(txt) if txt else {}
    except urllib.error.HTTPError as e:
        err_txt = e.read().decode("utf-8")
        try:
            return e.code, json.loads(err_txt)
        except Exception:
            return e.code, {"raw_error": err_txt}


# ---------------------------------------------------------------------------
# 1. Bundle Staging, Runtime Token Substitution & Zipping
# ---------------------------------------------------------------------------

def stage_bundle(
    src_dir: pathlib.Path,
    staging_root: pathlib.Path,
    substitutions: dict[str, str],
) -> pathlib.Path:
    """Copy a checked-in Apigee bundle into staging_root and substitute runtime tokens."""
    if not src_dir.is_dir():
        raise FileNotFoundError(f"Expected Apigee bundle directory at: {src_dir}")
    dest_dir = staging_root / src_dir.name
    if dest_dir.exists():
        shutil.rmtree(dest_dir)
    shutil.copytree(src_dir, dest_dir)

    for fpath in sorted(dest_dir.rglob("*")):
        if not fpath.is_file() or fpath.suffix.lower() not in TEMPLATE_SUFFIXES:
            continue
        original = fpath.read_text(encoding="utf-8")
        rendered = original
        for token_key, token_val in substitutions.items():
            rendered = rendered.replace(f"${{{token_key}}}", token_val)
        unresolved = UNRESOLVED_TOKEN_RE.findall(rendered)
        if unresolved:
            raise ValueError(
                f"Unresolved runtime placeholder(s) {sorted(set(unresolved))} in {fpath.relative_to(staging_root)}"
            )
        if rendered != original:
            fpath.write_text(rendered, encoding="utf-8")
    return dest_dir


def zip_bundle(bundle_dir: pathlib.Path, root_folder: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for fpath in sorted((bundle_dir / root_folder).rglob("*")):
            if fpath.is_file():
                zf.write(fpath, str(fpath.relative_to(bundle_dir)))
    return buf.getvalue()


# ---------------------------------------------------------------------------
# 2. Modular API Product Builders (<= 36 Operations Each)
# ---------------------------------------------------------------------------

def build_modular_product_definitions(env: str) -> tuple[list[dict[str, Any]], list[str], list[str]]:
    trading = build_trading_catalog()
    accounts = build_accounts_catalog()
    knowledge = build_knowledge_catalog()

    def expand_configs(api_source: str, ops: list[dict[str, str]], limit: str) -> list[dict[str, Any]]:
        return [
            {
                "apiSource": api_source,
                "operations": [op],
                "quota": {"limit": limit, "interval": "1", "timeUnit": "minute"},
            }
            for op in ops
        ]

    base_mcp_ops = [{"operation": "server/discover"}, {"operation": "tools/list"}]
    gateway_ops = base_mcp_ops + [
        {"operation": "tools/call/list_domains"},
        {"operation": "tools/call/search_tools"},
        {"operation": "tools/call/call_tool"},
    ]

    ro_trading = [t for t in trading if not t["is_mutation"]]
    mut_trading = [t for t in trading if t["is_mutation"]]

    ro_part1 = base_mcp_ops + [{"operation": f"tools/call/{t['name']}"} for t in ro_trading[:34]]
    ro_part2 = base_mcp_ops + [{"operation": f"tools/call/{t['name']}"} for t in ro_trading[34:]]
    mut_ops = base_mcp_ops + [{"operation": f"tools/call/{t['name']}"} for t in mut_trading]
    acct_ops = base_mcp_ops + [{"operation": f"tools/call/{t['name']}"} for t in accounts]
    know_ops = base_mcp_ops + [{"operation": f"tools/call/{t['name']}"} for t in knowledge]

    products = [
        {
            "name": "mcp-poc-gateway-product",
            "displayName": "MCP PoC - Gateway Discovery Meta-Tools",
            "description": "Authorizes single-connector progressive discovery meta-tools (list_domains, search_tools, call_tool) on mcp-poc-gateway.",
            "approvalType": "auto",
            "environments": [env],
            "payloadOperationGroup": {"operationConfigs": expand_configs("mcp-poc-gateway", gateway_ops, "1200")},
        },
        {
            "name": "mcp-poc-trading-marketdata",
            "displayName": "MCP PoC - Trading Market Data & Options (Read-Only)",
            "description": "First 34 read-only trading tools (NBBO quotes, option chains, Greeks, positions, tax lots).",
            "approvalType": "auto",
            "environments": [env],
            "payloadOperationGroup": {"operationConfigs": expand_configs("mcp-poc-trading", ro_part1, "600")},
        },
        {
            "name": "mcp-poc-trading-analytics",
            "displayName": "MCP PoC - Trading Charting, Screeners & Margin (Read-Only)",
            "description": "Remaining 34 read-only trading tools (technical indicators, screeners, watchlists, margin calculators).",
            "approvalType": "auto",
            "environments": [env],
            "payloadOperationGroup": {"operationConfigs": expand_configs("mcp-poc-trading", ro_part2, "600")},
        },
        {
            "name": "mcp-poc-trading-execution",
            "displayName": "MCP PoC - Trading Order Execution & Conditional Orders (Mutation)",
            "description": "All 28 equity, complex option, bracket, and algorithmic order execution tools on mcp-poc-trading.",
            "approvalType": "auto",
            "environments": [env],
            "payloadOperationGroup": {"operationConfigs": expand_configs("mcp-poc-trading", mut_ops, "300")},
        },
        {
            "name": "mcp-poc-accounts-product",
            "displayName": "MCP PoC - Account Servicing & Money Movement",
            "description": "All 16 household account balances, statements, tax docs, ACH, wire, and journal tools on mcp-poc-accounts.",
            "approvalType": "auto",
            "environments": [env],
            "payloadOperationGroup": {"operationConfigs": expand_configs("mcp-poc-accounts", acct_ops, "600")},
        },
        {
            "name": "mcp-poc-knowledge-product",
            "displayName": "MCP PoC - Policy, Margin & Settlement Knowledge Base",
            "description": "All 12 margin, option approval tier, settlement, and fee schedule knowledge tools on mcp-poc-knowledge.",
            "approvalType": "auto",
            "environments": [env],
            "payloadOperationGroup": {"operationConfigs": expand_configs("mcp-poc-knowledge", know_ops, "600")},
        },
    ]

    for p in products:
        p["quota"] = "1200"
        p["quotaInterval"] = "1"
        p["quotaTimeUnit"] = "minute"

    analyst_bundle = [
        "mcp-poc-gateway-product",
        "mcp-poc-trading-marketdata",
        "mcp-poc-trading-analytics",
        "mcp-poc-knowledge-product",
    ]
    advisor_bundle = [
        "mcp-poc-gateway-product",
        "mcp-poc-trading-marketdata",
        "mcp-poc-trading-analytics",
        "mcp-poc-trading-execution",
        "mcp-poc-accounts-product",
        "mcp-poc-knowledge-product",
    ]
    return products, analyst_bundle, advisor_bundle


# ---------------------------------------------------------------------------
# 3. Apigee Management API Deployment Helpers
# ---------------------------------------------------------------------------

def deploy_shared_flow(token: str, org: str, env: str, service_account: str, sf_dir: pathlib.Path) -> str:
    sf_name = sf_dir.name
    zip_bytes = zip_bundle(sf_dir, "sharedflowbundle")
    st, imported = apigee_req(
        token,
        org,
        "POST",
        f"/sharedflows?action=import&name={urllib.parse.quote(sf_name)}",
        body=zip_bytes,
        content_type="application/octet-stream",
    )
    if st not in (200, 201):
        raise RuntimeError(f"Failed importing SharedFlow {sf_name} ({st}): {imported}")
    rev = str(imported["revision"])
    print(f"  [IMPORTED SHAREDFLOW] {sf_name} revision {rev}", flush=True)

    dep_path = (
        f"/environments/{env}/sharedflows/{sf_name}/revisions/{rev}/deployments"
        f"?override=true&serviceAccount={urllib.parse.quote(service_account)}"
    )
    st_d, dep = apigee_req(token, org, "POST", dep_path, body=b"", content_type="application/json")
    if st_d not in (200, 201):
        raise RuntimeError(f"Failed deploying SharedFlow {sf_name} rev {rev} ({st_d}): {dep}")

    deadline = time.time() + 180
    while time.time() < deadline:
        st_s, info = apigee_req(token, org, "GET", f"/environments/{env}/sharedflows/{sf_name}/revisions/{rev}/deployments")
        state = info.get("state", "UNKNOWN") if st_s == 200 else f"HTTP_{st_s}"
        if state == "ERROR":
            raise RuntimeError(f"SharedFlow {sf_name} rev {rev} ERROR: {info}")
        if state == "READY":
            print(f"  [READY SHAREDFLOW] {sf_name} rev {rev} is READY in {env}", flush=True)
            return rev
        time.sleep(3)
    raise TimeoutError(f"Timed out waiting for SharedFlow {sf_name} rev {rev}")


def deploy_proxy(token: str, org: str, env: str, service_account: str, proxy_dir: pathlib.Path) -> str:
    proxy_name = proxy_dir.name
    zip_bytes = zip_bundle(proxy_dir, "apiproxy")
    status, imported = apigee_req(
        token,
        org,
        "POST",
        f"/apis?action=import&name={urllib.parse.quote(proxy_name)}",
        body=zip_bytes,
        content_type="application/octet-stream",
    )
    if status not in (200, 201):
        raise RuntimeError(f"Failed importing {proxy_name} ({status}): {imported}")
    rev = str(imported["revision"])
    print(f"  [IMPORTED PROXY] {proxy_name} revision {rev}", flush=True)

    dep_path = (
        f"/environments/{env}/apis/{proxy_name}/revisions/{rev}/deployments"
        f"?override=true&serviceAccount={urllib.parse.quote(service_account)}"
    )
    status, dep = apigee_req(token, org, "POST", dep_path, body=b"", content_type="application/json")
    if status not in (200, 201):
        raise RuntimeError(f"Failed deploying {proxy_name} rev {rev} ({status}): {dep}")
    return rev


def wait_for_deployments_ready(token: str, org: str, env: str, expected: dict[str, str]) -> None:
    deadline = time.time() + 360
    last_states: dict[str, str] = {}
    while time.time() < deadline:
        all_ready = True
        cur_states: dict[str, str] = {}
        for proxy_name, rev in expected.items():
            st, info = apigee_req(token, org, "GET", f"/environments/{env}/apis/{proxy_name}/revisions/{rev}/deployments")
            state = info.get("state", "UNKNOWN") if st == 200 else f"HTTP_{st}"
            cur_states[f"{proxy_name}:r{rev}"] = state
            if state == "ERROR":
                raise RuntimeError(f"Deployment ERROR on {proxy_name} rev {rev}: {info}")
            if state != "READY":
                all_ready = False
        if cur_states != last_states:
            print(f"  [DEPLOY STATUS] {cur_states}", flush=True)
            last_states = cur_states
        if all_ready:
            print(f"  [READY PROXIES] All {len(expected)} proxies are READY in {env}", flush=True)
            return
        time.sleep(5)
    raise TimeoutError(f"Timed out waiting for proxies {expected} to reach READY in {env} (last={last_states})")


def upsert_kvm_entry(token: str, org: str, env: str, kvm_name: str, key: str, value: str) -> None:
    st, _ = apigee_req(token, org, "POST", f"/environments/{env}/keyvaluemaps", body={"name": kvm_name, "encrypted": True})
    if st not in (200, 201, 409):
        raise RuntimeError(f"Failed creating KVM {kvm_name}: {st}")

    st_get, _ = apigee_req(token, org, "GET", f"/environments/{env}/keyvaluemaps/{kvm_name}/entries/{key}")
    if st_get == 200:
        st_up, resp = apigee_req(
            token, org, "PUT", f"/environments/{env}/keyvaluemaps/{kvm_name}/entries/{key}", body={"name": key, "value": value}
        )
        if st_up not in (200, 201):
            raise RuntimeError(f"Failed updating KVM entry {key}: {st_up} {resp}")
    else:
        st_cr, resp = apigee_req(
            token, org, "POST", f"/environments/{env}/keyvaluemaps/{kvm_name}/entries", body={"name": key, "value": value}
        )
        if st_cr not in (200, 201):
            raise RuntimeError(f"Failed creating KVM entry {key}: {st_cr} {resp}")
    print(f"  [KVM] Configured '{kvm_name}' entry '{key}' in {env}", flush=True)


def upsert_product(token: str, org: str, product: dict[str, Any]) -> None:
    name = product["name"]
    st, _ = apigee_req(token, org, "GET", f"/apiproducts/{name}")
    if st == 200:
        st2, resp = apigee_req(token, org, "PUT", f"/apiproducts/{name}", body=product)
    else:
        st2, resp = apigee_req(token, org, "POST", "/apiproducts", body=product)
    if st2 not in (200, 201):
        raise RuntimeError(f"Failed upserting API product {name} ({st2}): {resp}")
    print(f"  [PRODUCT] Upserted API Product '{name}'", flush=True)


def ensure_developer_and_app(token: str, org: str, dev_email: str, app_name: str, product_names: list[str]) -> str:
    st, _ = apigee_req(token, org, "GET", f"/developers/{urllib.parse.quote(dev_email)}")
    if st != 200:
        st_c, resp_c = apigee_req(
            token,
            org,
            "POST",
            "/developers",
            body={
                "email": dev_email,
                "firstName": "MCP",
                "lastName": "PoCDemo",
                "userName": "mcp-poc-demo",
            },
        )
        if st_c not in (200, 201):
            raise RuntimeError(f"Failed creating developer {dev_email}: {st_c} {resp_c}")

    app_path = f"/developers/{urllib.parse.quote(dev_email)}/apps/{urllib.parse.quote(app_name)}"
    st_a, app_obj = apigee_req(token, org, "GET", app_path)
    if st_a != 200:
        st_ca, app_obj = apigee_req(
            token,
            org,
            "POST",
            f"/developers/{urllib.parse.quote(dev_email)}/apps",
            body={
                "name": app_name,
                "apiProducts": product_names,
                "keyExpiresIn": "-1",
            },
        )
        if st_ca not in (200, 201):
            raise RuntimeError(f"Failed creating app {app_name}: {st_ca} {app_obj}")

    creds = app_obj.get("credentials") or []
    if not creds:
        raise RuntimeError(f"No credentials returned on app {app_name}")
    cred = creds[0]
    consumer_key = cred["consumerKey"]
    existing_prods = {p.get("apiproduct") for p in (cred.get("apiProducts") or [])}
    missing = [pn for pn in product_names if pn not in existing_prods]
    if missing:
        apigee_req(
            token,
            org,
            "POST",
            f"{app_path}/keys/{urllib.parse.quote(consumer_key)}",
            body={"apiProducts": product_names},
        )
    print(f"  [APP] Verified Developer App '{app_name}' -> {product_names}", flush=True)
    return consumer_key


def wait_for_mcp_discovery_proxy_ready(ingress_host: str, api_key: str, timeout_s: int = 150) -> None:
    """Wait for Apigee's native MCP Discovery Proxy (/mcp) transcoder runtime to respond HTTP 200."""
    url = f"https://{ingress_host}/mcp"
    payload = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "x-api-key": api_key,
    }
    ssl_ctx = None
    if os.environ.get("POC_INSECURE_TLS", "false").lower() in {"1", "true", "yes"}:
        ssl_ctx = ssl._create_unverified_context()

    deadline = time.time() + timeout_s
    last_status = "unreachable"
    attempt = 0
    while time.time() < deadline:
        attempt += 1
        req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=15, context=ssl_ctx) as resp:
                raw = resp.read().decode("utf-8", errors="ignore")
                if resp.status == 200 and '"tools"' in raw:
                    print(f"  [READY MCP] Native Apigee MCP Discovery Proxy ({url}) responded HTTP 200.", flush=True)
                    return
                last_status = f"HTTP {resp.status}"
        except urllib.error.HTTPError as e:
            last_status = f"HTTP {e.code}"
        except Exception as e:
            last_status = str(e)
        if attempt == 1:
            print(
                f"  [WAIT MCP] Waiting for native Apigee MCP Discovery Proxy ({url}) runtime warmup (last={last_status})...",
                flush=True,
            )
        time.sleep(5)
    print(
        f"  [WARN MCP] Native Apigee MCP Discovery Proxy ({url}) did not return HTTP 200 within {timeout_s}s (last={last_status}); continuing.",
        flush=True,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Package and deploy Apigee MCP Progressive Discovery PoC bundles")
    parser.add_argument("--org", default=os.environ.get("APIGEE_ORG", ""))
    parser.add_argument("--env", default=os.environ.get("APIGEE_ENV", ""))
    parser.add_argument("--ingress-host", default=os.environ.get("APIGEE_INGRESS_HOST", ""))
    parser.add_argument("--cloud-run-url", default=os.environ.get("CLOUD_RUN_URL", ""))
    parser.add_argument("--service-account", default=os.environ.get("APIGEE_RUNTIME_SA", ""))
    parser.add_argument("--developer-email", default=os.environ.get("APIGEE_DEV_EMAIL", "mcp-poc-demo@example.com"))
    parser.add_argument("--runtime-config", default=os.environ.get("POC_RUNTIME_CONFIG", str(POC_ROOT / ".runtime_config.json")))
    parser.add_argument("--render-only", action="store_true", help="Stage substituted bundles into apigee/.build without deploying")
    parser.add_argument("--only-gateway", action="store_true", help="Deploy only mcp-poc-gateway")
    parser.add_argument("--only-knowledge", action="store_true", help="Deploy only mcp-poc-knowledge-rest-api and mcp-poc-knowledge")
    args = parser.parse_args()

    if not args.render_only:
        missing = [
            name
            for name, val in [
                ("APIGEE_ORG / --org", args.org),
                ("APIGEE_ENV / --env", args.env),
                ("APIGEE_INGRESS_HOST / --ingress-host", args.ingress_host),
                ("CLOUD_RUN_URL / --cloud-run-url", args.cloud_run_url),
                ("APIGEE_RUNTIME_SA / --service-account", args.service_account),
            ]
            if not val or val.startswith("<") or "your-" in val
        ]
        if missing:
            raise SystemExit(f"Missing required configuration values: {', '.join(missing)}")
    else:
        args.org = args.org or "example-org"
        args.env = args.env or "dev"
        args.ingress_host = args.ingress_host or "apigee.example.com"
        args.cloud_run_url = args.cloud_run_url or "https://mcp-backend.example.run.app"

    substitutions = {
        "APIGEE_ORG": args.org,
        "APIGEE_ENV": args.env,
        "APIGEE_INGRESS_HOST": args.ingress_host,
        "CLOUD_RUN_URL": args.cloud_run_url.rstrip("/"),
    }

    domain_registry = json.loads(DOMAIN_REGISTRY_PATH.read_text(encoding="utf-8"))
    all_products, analyst_bundle, advisor_bundle = build_modular_product_definitions(args.env)

    if args.render_only:
        build_dir = APIGEE_DIR / ".build"
        if build_dir.exists():
            shutil.rmtree(build_dir)
        build_dir.mkdir(parents=True, exist_ok=True)
        print(f"1. Staging substituted bundles into {build_dir}...", flush=True)
        stage_bundle(SHAREDFLOWS_DIR / SHAREDFLOW_NAME, build_dir / "sharedflows", substitutions)
        for name in PROXY_NAMES:
            stage_bundle(PROXIES_DIR / name, build_dir / "proxies", substitutions)
        prod_dir = build_dir / "products"
        prod_dir.mkdir(parents=True, exist_ok=True)
        for p in all_products:
            (prod_dir / f"{p['name']}.json").write_text(json.dumps(p, indent=2) + "\n", encoding="utf-8")
        print("Render-only complete.", flush=True)
        return

    rt_path = pathlib.Path(args.runtime_config)
    rt_cfg = json.loads(rt_path.read_text(encoding="utf-8")) if rt_path.exists() else {}
    if not rt_cfg.get("backend_gateway_token"):
        rt_cfg["backend_gateway_token"] = os.environ.get("BACKEND_GATEWAY_TOKEN") or secrets.token_urlsafe(24)

    tok = get_adc_token()

    with tempfile.TemporaryDirectory(prefix="apigee-mcp-poc-") as tmp:
        staging_root = pathlib.Path(tmp)
        print("1. Staging Apigee SharedFlow and proxy bundles with runtime configuration...", flush=True)
        staged_sf = stage_bundle(SHAREDFLOWS_DIR / SHAREDFLOW_NAME, staging_root / "sharedflows", substitutions)
        staged_proxies = {
            name: stage_bundle(PROXIES_DIR / name, staging_root / "proxies", substitutions)
            for name in PROXY_NAMES
        }

        if not args.only_knowledge:
            print("2. Configuring Environment KVM (backend token + dynamic domain_registry_json)...", flush=True)
            upsert_kvm_entry(tok, args.org, args.env, "mcp-poc-config", "backend_gateway_token", rt_cfg["backend_gateway_token"])
            upsert_kvm_entry(
                tok,
                args.org,
                args.env,
                "mcp-poc-config",
                "domain_registry_json",
                json.dumps(domain_registry, separators=(",", ":")),
            )

        deployed_revs: dict[str, str] = rt_cfg.get("deployed_revisions", {})
        if not args.only_gateway and not args.only_knowledge:
            print(f"3a. Deploying SharedFlow {SHAREDFLOW_NAME}...", flush=True)
            deployed_revs[SHAREDFLOW_NAME] = deploy_shared_flow(tok, args.org, args.env, args.service_account, staged_sf)

        print("3b. Deploying Apigee proxies...", flush=True)
        if args.only_knowledge:
            target_names = ["mcp-poc-knowledge-rest-api", "mcp-poc-knowledge"]
        elif args.only_gateway:
            target_names = ["mcp-poc-gateway"]
        else:
            target_names = PROXY_NAMES

        proxy_revs_to_wait: dict[str, str] = {}
        for name in target_names:
            rev = deploy_proxy(tok, args.org, args.env, args.service_account, staged_proxies[name])
            deployed_revs[name] = rev
            proxy_revs_to_wait[name] = rev

        wait_for_deployments_ready(tok, args.org, args.env, proxy_revs_to_wait)

    if args.only_knowledge:
        rt_cfg["deployed_revisions"] = deployed_revs
        rt_path.write_text(json.dumps(rt_cfg, indent=2) + "\n", encoding="utf-8")
        print("Knowledge REST API + MCP Discovery Proxy deployment complete.", flush=True)
        return

    print("4. Upserting 6 modular API Products & Developer Apps...", flush=True)
    for p in all_products:
        upsert_product(tok, args.org, p)

    dev_email = args.developer_email
    analyst_key = ensure_developer_and_app(tok, args.org, dev_email, "mcp-poc-analyst-app", analyst_bundle)
    advisor_key = ensure_developer_and_app(tok, args.org, dev_email, "mcp-poc-advisor-app", advisor_bundle)

    rt_cfg.update(
        {
            "org": args.org,
            "env": args.env,
            "gcp_project": os.environ.get("GCP_PROJECT", args.org),
            "vertex_project": os.environ.get("VERTEX_PROJECT", os.environ.get("GCP_PROJECT", args.org)),
            "ingress_base_url": f"https://{args.ingress_host}",
            "single_connector_url": f"https://{args.ingress_host}/mcp-poc/v1/mcp",
            "flat_connector_url": f"https://{args.ingress_host}/mcp-poc/v1/mcp-flat",
            "cloud_run_url": args.cloud_run_url,
            "deployed_revisions": deployed_revs,
            "personas": {
                "analyst_readonly": {
                    "label": "Market Research Analyst (Read-Only)",
                    "app": "mcp-poc-analyst-app",
                    "product": " + ".join(analyst_bundle),
                    "products": analyst_bundle,
                    "api_key": analyst_key,
                },
                "advisor_full": {
                    "label": "Licensed Financial Advisor (Full Access)",
                    "app": "mcp-poc-advisor-app",
                    "product": " + ".join(advisor_bundle),
                    "products": advisor_bundle,
                    "api_key": advisor_key,
                },
            },
        }
    )
    rt_path.write_text(json.dumps(rt_cfg, indent=2) + "\n", encoding="utf-8")

    print("5. Verifying native Apigee MCP Discovery Proxy (/mcp) runtime readiness...", flush=True)
    wait_for_mcp_discovery_proxy_ready(args.ingress_host, analyst_key)
    print("6. Deployment complete & runtime config updated.", flush=True)


if __name__ == "__main__":
    main()
