"""OrbitScope CLI.

    python -m orbitscope demo
    python -m orbitscope check USDC:GA5Z...KZVN --amount 1000
    python -m orbitscope impersonators USDC
    python -m orbitscope anchor USDC:GA5Z...KZVN
    python -m orbitscope verify <testnet-tx-hash>
    python -m orbitscope watch USDC:GA5Z...KZVN --state state.json
    python -m orbitscope mcp
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .core import analyze, impersonation_scan

USDC_ISSUER = "GA5ZSEJYB37JRC5AVCIA5MOP4RHTM335X2KGX3IHOJAPP5RE34K4KZVN"


def _parse_asset(text: str) -> tuple[str, str]:
    if ":" not in text:
        raise SystemExit(f"asset must be CODE:ISSUER, got {text!r}")
    code, issuer = text.split(":", 1)
    return code.strip(), issuer.strip()


def _print_report(report) -> None:
    print(f"Asset            : {report.asset_code}:{report.issuer}")
    print(f"Network / ledger : {report.network} / {report.ledger}")
    print(f"Issuer Control   : {report.issuer_control_score}/100"
          "   (can the issuer freeze/claw back?)")
    print(f"Exit Liquidity   : {report.exit_liquidity_score}/100"
          "   (can you get out, is it the real asset?)")
    print(f"Verdict          : {report.verdict.upper()}")
    sim = report.exit_simulation
    if sim:
        print(f"Exit simulation  : sell {sim['sell_amount']:g} -> "
              f"{sim['best_xlm_out']:g} XLM via {sim['best_venue']}"
              f" (slippage {sim['slippage_pct_vs_spot']}%)")
    for f in report.findings:
        print(f"  [{f.severity:>4}] {f.code}: {f.message}")
    print(f"Memo hash        : {report.memo_hash()}")


def cmd_check(args) -> int:
    code, issuer = _parse_asset(args.asset)
    report = analyze(code, issuer, network=args.network, sell_amount=args.amount)
    if args.json:
        print(json.dumps(report.to_dict(), indent=2))
    else:
        _print_report(report)
    if args.memo:
        Path(args.memo).write_text(json.dumps(
            {"memo": report.memo(), "memo_hash": report.memo_hash(),
             "report": report.to_dict()}, indent=2))
        print(f"Memo written to {args.memo}")
    return 0 if report.verdict != "deny" else 2


def cmd_impersonators(args) -> int:
    rows = impersonation_scan(args.code, network=args.network)
    print(f"{len(rows)} issuers use code {args.code} on {args.network} "
          "(same code + different issuer = different asset):")
    for r in rows[: args.limit]:
        print(f"  {r['trustlines']:>9,} trustlines  {r['issuer']}  [{r['verdict_hint']}]")
    return 0


def cmd_demo(args) -> int:
    print("== The real USDC (Circle) ==")
    _print_report(analyze("USDC", USDC_ISSUER, sell_amount=args.amount))
    print()
    print("== Who else calls themselves USDC? ==")
    rows = impersonation_scan("USDC")
    for r in rows[:5]:
        print(f"  {r['trustlines']:>9,} trustlines  {r['issuer']}  [{r['verdict_hint']}]")
    spoof = next((r for r in rows if not r["known_issuer"]), None)
    if spoof:
        print()
        print("== A look-alike USDC, same code, different issuer ==")
        _print_report(analyze("USDC", spoof["issuer"], sell_amount=args.amount))
    return 0


def cmd_anchor(args) -> int:
    from .anchor import anchor_memo_hash
    code, issuer = _parse_asset(args.asset)
    report = analyze(code, issuer, network=args.network, sell_amount=args.amount)
    _print_report(report)
    result = anchor_memo_hash(code, report.memo_hash())
    print(json.dumps(result, indent=2))
    if args.memo:
        Path(args.memo).write_text(json.dumps(
            {"memo": report.memo(), "memo_hash": report.memo_hash(),
             "report": report.to_dict(), "anchor": result}, indent=2))
        print(f"Memo + anchor written to {args.memo}")
    return 0


def cmd_verify(args) -> int:
    from .anchor import verify_anchor
    print(json.dumps(verify_anchor(args.tx_hash), indent=2))
    return 0


def cmd_watch(args) -> int:
    """Snapshot an asset's risk facts; diff against the previous snapshot."""
    code, issuer = _parse_asset(args.asset)
    report = analyze(code, issuer, network=args.network, sell_amount=args.amount)
    snapshot = {
        "asset": f"{code}:{issuer}",
        "ledger": report.ledger,
        "verdict": report.verdict,
        "issuer_control_score": report.issuer_control_score,
        "exit_liquidity_score": report.exit_liquidity_score,
        "flags": report.facts.get("flags"),
        "home_domain": report.facts.get("home_domain"),
        "trustlines": report.facts.get("trustlines_authorized"),
        "pool_xlm": report.facts.get("pool_xlm_reserve_total"),
        "memo_hash": report.memo_hash(),
    }
    state_path = Path(args.state)
    previous = json.loads(state_path.read_text()) if state_path.exists() else None
    if previous is None:
        print("First snapshot recorded:")
    else:
        changes = {k: (previous.get(k), v) for k, v in snapshot.items()
                   if previous.get(k) != v and k not in ("ledger", "memo_hash")}
        if changes:
            print("CHANGES since last snapshot:")
            for k, (old, new) in changes.items():
                print(f"  {k}: {old!r} -> {new!r}")
        else:
            print("No risk-relevant changes since last snapshot.")
    print(json.dumps(snapshot, indent=2))
    state_path.write_text(json.dumps(snapshot, indent=2))
    return 0


def cmd_mcp(_args) -> int:
    from .mcp_server import serve
    serve()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="orbitscope",
                                     description="Stellar asset due-diligence agent")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("check", help="analyze one asset CODE:ISSUER")
    p.add_argument("asset")
    p.add_argument("--amount", type=float, default=1000.0)
    p.add_argument("--network", default="mainnet", choices=["mainnet", "testnet"])
    p.add_argument("--json", action="store_true")
    p.add_argument("--memo", help="write decision memo JSON to this path")
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("impersonators", help="list all issuers using a code")
    p.add_argument("code")
    p.add_argument("--network", default="mainnet", choices=["mainnet", "testnet"])
    p.add_argument("--limit", type=int, default=10)
    p.set_defaults(func=cmd_impersonators)

    p = sub.add_parser("demo", help="real USDC vs look-alike USDC, live")
    p.add_argument("--amount", type=float, default=1000.0)
    p.set_defaults(func=cmd_demo)

    p = sub.add_parser("anchor", help="analyze + anchor memo hash to testnet")
    p.add_argument("asset")
    p.add_argument("--amount", type=float, default=1000.0)
    p.add_argument("--network", default="mainnet", choices=["mainnet", "testnet"])
    p.add_argument("--memo", help="write memo + anchor proof JSON to this path")
    p.set_defaults(func=cmd_anchor)

    p = sub.add_parser("verify", help="verify an anchored memo hash tx (testnet)")
    p.add_argument("tx_hash")
    p.set_defaults(func=cmd_verify)

    p = sub.add_parser("watch", help="snapshot + diff risk facts over time")
    p.add_argument("asset")
    p.add_argument("--state", default="orbitscope-state.json")
    p.add_argument("--amount", type=float, default=1000.0)
    p.add_argument("--network", default="mainnet", choices=["mainnet", "testnet"])
    p.set_defaults(func=cmd_watch)

    p = sub.add_parser("mcp", help="run MCP stdio server (check_asset tool)")
    p.set_defaults(func=cmd_mcp)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
