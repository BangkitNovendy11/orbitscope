"""Minimal MCP (Model Context Protocol) stdio server.

Exposes one tool, `check_asset`, so an AI agent with a Stellar wallet can
ask "is this asset real, and can I get out?" *before* opening a trustline
or swapping -- a policy gate, not another spending vault.

Implemented with the standard library only (JSON-RPC 2.0 over stdio,
newline-delimited), so `python -m orbitscope mcp` works anywhere.
"""
from __future__ import annotations

import json
import sys

from .core import analyze, impersonation_scan

TOOLS = [
    {
        "name": "check_asset",
        "description": (
            "Due-diligence verdict for a Stellar asset before trusting/swapping it. "
            "Returns verdict allow|warn|deny, Issuer Control and Exit Liquidity "
            "scores, reason codes, and an exit simulation. Read-only."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "asset_code": {"type": "string", "description": "e.g. USDC"},
                "issuer": {"type": "string", "description": "Issuer G... address"},
                "sell_amount": {"type": "number", "default": 1000,
                                "description": "Units to simulate selling for XLM"},
                "network": {"type": "string", "enum": ["mainnet", "testnet"],
                            "default": "mainnet"},
            },
            "required": ["asset_code", "issuer"],
        },
    },
    {
        "name": "scan_impersonators",
        "description": "List every issuer using an asset code, ranked by trustlines, "
                       "flagging look-alikes. Read-only.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "asset_code": {"type": "string"},
                "network": {"type": "string", "enum": ["mainnet", "testnet"],
                            "default": "mainnet"},
            },
            "required": ["asset_code"],
        },
    },
]


def _call_tool(name: str, args: dict) -> dict:
    if name == "check_asset":
        report = analyze(args["asset_code"], args["issuer"],
                         network=args.get("network", "mainnet"),
                         sell_amount=float(args.get("sell_amount", 1000)))
        return report.to_dict()
    if name == "scan_impersonators":
        return {"issuers": impersonation_scan(args["asset_code"],
                                              network=args.get("network", "mainnet"))}
    raise ValueError(f"unknown tool {name!r}")


def handle(request: dict) -> dict | None:
    method = request.get("method", "")
    req_id = request.get("id")
    if method == "initialize":
        result = {
            "protocolVersion": "2024-11-05",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "orbitscope", "version": "0.1.0"},
        }
    elif method == "notifications/initialized":
        return None
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        params = request.get("params", {})
        try:
            payload = _call_tool(params.get("name", ""), params.get("arguments", {}))
            result = {"content": [{"type": "text", "text": json.dumps(payload)}],
                      "isError": False}
        except Exception as exc:  # noqa: BLE001
            result = {"content": [{"type": "text", "text": f"error: {exc}"}],
                      "isError": True}
    elif method == "ping":
        result = {}
    else:
        return {"jsonrpc": "2.0", "id": req_id,
                "error": {"code": -32601, "message": f"method not found: {method}"}}
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def serve(stdin=None, stdout=None) -> None:
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            response = handle(json.loads(line))
        except Exception as exc:  # noqa: BLE001
            response = {"jsonrpc": "2.0", "id": None,
                        "error": {"code": -32700, "message": str(exc)}}
        if response is not None:
            stdout.write(json.dumps(response) + "\n")
            stdout.flush()
