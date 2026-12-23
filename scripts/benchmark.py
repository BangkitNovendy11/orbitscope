"""Reproducible live benchmark: labeled assets vs OrbitScope verdicts.

Expected verdicts below were labeled BEFORE the scoring run, based only on
what each asset is (identified stablecoin/RWA/community asset vs look-alike
vs trap). Issuers for the six newer rows are discovered live as the top
issuer by trustlines for that code (impersonation_scan), so no address is
hard-coded from memory. Results are reported as-is, match or not.

Usage: .venv/bin/python scripts/benchmark.py
Writes examples/benchmark.json and prints a markdown table.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from orbitscope.core import KNOWN_ISSUERS, analyze, impersonation_scan  # noqa: E402

# (label, code, issuer or None=top-by-trustlines, network, expected, why)
CASES = [
    ("USDC (Circle)", "USDC",
     "GA5ZSEJYB37JRC5AVCIA5MOP4RHTM335X2KGX3IHOJAPP5RE34K4KZVN",
     "mainnet", "allow", "identified, TOML-verified, deep market"),
    ("EURC (Circle)", "EURC",
     "GDHU6WRG4IEQXM5NZ4BMPKOXHW76MZM4Y2IEMFDVXBSDP6SJY4ITNPP2",
     "mainnet", "allow", "identified, TOML-verified, deep market"),
    ("PYUSD (Paxos)", "PYUSD",
     "GDQE7IXJ4HUHV6RQHIUPRJSEZE4DRS5WY577O2FY6YQ5LVWZ7JZTU2V5",
     "mainnet", "warn", "clawback on an identified issuer, thinner exit"),
    ("USDC look-alike (top non-known issuer)", "USDC", "LOOKALIKE",
     "mainnet", "deny", "same code, wrong issuer, no real exit"),
    ("TRAP (testnet, ours)", "TRAP",
     "GCBTSSXMGUML5GJG6JA4GYWQODLQUYHTYK235ZUHBEBLBEV3Z5GSWSAR",
     "testnet", "deny", "anonymous clawback issuer, no market"),
    # --- added 24 Dec 2026, expected labeled before this run ---
    ("AQUA (community/DeFi)", "AQUA", None,
     "mainnet", "allow", "large community asset, no clawback/revocable flags"),
    ("ARST (peso stablecoin anchor)", "ARST", None,
     "mainnet", "warn", "huge trustline base but XLM exit route uncertain"),
    ("BENJI (RWA money-market style)", "BENJI", None,
     "mainnet", "warn", "auth_required+revocable+clawback, small holder base"),
    ("CETES (RWA T-bill style)", "CETES", None,
     "mainnet", "warn", "revocable+clawback, small holder base"),
    ("SHX (immutable-flag asset)", "SHX", None,
     "mainnet", "allow", "auth_immutable, large trustline base"),
    ("BRZ (real code, tiny on Stellar)", "BRZ", None,
     "mainnet", "warn", "top issuer has only ~100 trustlines; thin exit likely"),
]


def resolve_issuer(code: str, issuer: str | None) -> str:
    if issuer == "LOOKALIKE":
        rows = impersonation_scan(code)
        return next(r["issuer"] for r in rows if not r["known_issuer"])
    if issuer:
        return issuer
    return impersonation_scan(code)[0]["issuer"]


def main() -> int:
    rows = []
    for label, code, issuer, network, expected, why in CASES:
        issuer = resolve_issuer(code, issuer) if network == "mainnet" else issuer
        report = analyze(code, issuer, network=network, sell_amount=1000.0)
        row = {
            "label": label,
            "asset": f"{code}:{issuer}",
            "network": network,
            "expected": expected,
            "expected_why": why,
            "issuer_control_score": report.issuer_control_score,
            "exit_liquidity_score": report.exit_liquidity_score,
            "verdict": report.verdict,
            "match": report.verdict == expected,
            "ledger": report.ledger,
            "reason_codes": [f.code for f in report.findings],
            "facts": report.facts,
            "exit_simulation": report.exit_simulation,
        }
        rows.append(row)
        print(f"{label:42} exp={expected:5} got={report.verdict:5} "
              f"control={report.issuer_control_score:3} "
              f"exit={report.exit_liquidity_score:3} "
              f"trust={report.facts.get('trustlines_authorized')} "
              f"home={report.facts.get('home_domain')} "
              f"toml={report.facts.get('toml_match')} "
              f"sim={report.exit_simulation.get('best_xlm_out')} XLM "
              f"slip={report.exit_simulation.get('slippage_pct_vs_spot')}% "
              f"{'MATCH' if row['match'] else 'MISMATCH'}")
    out = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "sell_amount": 1000,
        "method": "expected labeled before run; newer-row issuers = top by "
                  "trustlines via impersonation_scan at run time",
        "known_issuers_registry": {f"{c}:{i}": d for (c, i), d in KNOWN_ISSUERS.items()},
        "rows": rows,
    }
    path = Path(__file__).resolve().parents[1] / "examples" / "benchmark.json"
    path.write_text(json.dumps(out, indent=2) + "\n")
    print(f"\nwrote {path}  matches: {sum(r['match'] for r in rows)}/{len(rows)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
