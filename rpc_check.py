#!/usr/bin/env python3
"""Check Ethereum and Polygon JSON-RPC endpoints.

Calls eth_chainId and eth_blockNumber. Reads ETH_RPC_URL and POLYGON_RPC_URL
from the environment. Pass --rpc to test a single URL. Polygon falls back to
the public endpoint https://polygon-bor-rpc.publicnode.com when POLYGON_RPC_URL
is unset.

Standard library only. No API keys or tokens are stored in this file.

Examples:
  python3 rpc_check.py
  ETH_RPC_URL=https://ethereum.example POLYGON_RPC_URL=https://polygon.example python3 rpc_check.py
  python3 rpc_check.py --rpc https://polygon-bor-rpc.publicnode.com
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from typing import Any
from urllib.parse import urlsplit, urlunsplit

UA = "polymarket-observer-rpc-check/1.0"
POLYGON_PUBLIC_RPC = "https://polygon-bor-rpc.publicnode.com"
EXPECTED_CHAIN_IDS = {
    "ethereum": 1,
    "polygon": 137,
}


def redact_url(url: str) -> str:
    """Return a display-safe URL with credentials and query strings removed."""
    parts = urlsplit(url)
    host = parts.hostname or ""
    if parts.port:
        host = f"{host}:{parts.port}"
    netloc = host
    if parts.username:
        netloc = f"***@{host}" if host else "***"
    path = parts.path or ""
    segments = []
    for segment in path.split("/"):
        if len(segment) >= 16 and segment.isalnum():
            segments.append("***")
        else:
            segments.append(segment)
    safe_path = "/".join(segments)
    query = "***" if parts.query else ""
    return urlunsplit((parts.scheme, netloc, safe_path, query, ""))


def rpc_call(url: str, method: str, timeout: float) -> Any:
    payload = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": []}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={
            "User-Agent": UA,
            "Accept": "application/json",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = json.loads(resp.read().decode("utf-8", errors="replace"))
    if not isinstance(body, dict):
        raise RuntimeError(f"{method} returned a non-object payload")
    if body.get("error"):
        raise RuntimeError(f"{method} error: {body['error']}")
    if "result" not in body:
        raise RuntimeError(f"{method} response missing result")
    return body["result"]


def parse_hex_int(value: Any, method: str) -> int:
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        return int(value, 16) if value.startswith(("0x", "0X")) else int(value)
    raise RuntimeError(f"{method} returned unexpected value: {value!r}")


def check_endpoint(label: str, url: str, timeout: float, expected_chain_id: int | None) -> bool:
    display = redact_url(url)
    print(f"[{label}] {display}")
    started = time.time()
    try:
        chain_id = parse_hex_int(rpc_call(url, "eth_chainId", timeout), "eth_chainId")
        block_number = parse_hex_int(rpc_call(url, "eth_blockNumber", timeout), "eth_blockNumber")
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, RuntimeError, ValueError, OSError) as exc:
        print(f"  FAIL {type(exc).__name__}: {exc}")
        return False
    elapsed_ms = (time.time() - started) * 1000.0
    print(f"  chain_id={chain_id} block_number={block_number} elapsed_ms={elapsed_ms:.0f}")
    if expected_chain_id is not None and chain_id != expected_chain_id:
        print(f"  WARN expected chain_id={expected_chain_id}")
        return False
    print("  OK")
    return True


def env_url(name: str) -> str:
    return (os.environ.get(name) or "").strip()


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Test Ethereum and Polygon JSON-RPC endpoints with eth_chainId and eth_blockNumber"
    )
    ap.add_argument(
        "--rpc",
        default="",
        help="test this JSON-RPC URL only (overrides ETH_RPC_URL / POLYGON_RPC_URL)",
    )
    ap.add_argument("--timeout", type=float, default=15.0, help="HTTP timeout in seconds (default: 15)")
    args = ap.parse_args()

    if args.rpc.strip():
        ok = check_endpoint("custom", args.rpc.strip(), args.timeout, expected_chain_id=None)
        return 0 if ok else 1

    checks: list[tuple[str, str, int | None]] = []
    eth_url = env_url("ETH_RPC_URL")
    polygon_url = env_url("POLYGON_RPC_URL") or POLYGON_PUBLIC_RPC

    if eth_url:
        checks.append(("ethereum", eth_url, EXPECTED_CHAIN_IDS["ethereum"]))
    else:
        print("[ethereum] SKIP ETH_RPC_URL is not set")

    source = "POLYGON_RPC_URL" if env_url("POLYGON_RPC_URL") else "public fallback"
    print(f"[polygon] using {source}")
    checks.append(("polygon", polygon_url, EXPECTED_CHAIN_IDS["polygon"]))

    results = [check_endpoint(label, url, args.timeout, expected) for label, url, expected in checks]
    if not eth_url:
        # Polygon still has to succeed; Ethereum is optional until ETH_RPC_URL is provided.
        return 0 if results and all(results) else 1
    return 0 if results and all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
