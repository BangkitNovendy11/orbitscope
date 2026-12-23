# AGENTS.md - for AI agents and judges running OrbitScope

## Run it (one command)

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m orbitscope demo
```

No API keys or secrets needed. Data: public Horizon API. Anchoring:
Stellar testnet via friendbot (free). Optional env `ORBITSCOPE_SECRET`
(testnet secret only) to anchor from your own testnet account.

## Gate a trustline/swap decision

```bash
.venv/bin/python -m orbitscope check CODE:ISSUER --amount 1000 --json
# exit code 0 = allow/warn, 2 = deny. Parse verdict + reason_codes.
```

## MCP

`.venv/bin/python -m orbitscope mcp` speaks MCP over stdio with tools
`check_asset(asset_code, issuer, sell_amount?, network?)` and
`scan_impersonators(asset_code, network?)`. Both read-only.

## Verify the on-chain proof

```bash
.venv/bin/python -m orbitscope verify ae9abad07830b9167be20f8b1474c0adc38e85dfeaa9f4e21b3a6ac7ca0db124
```

## Tests

`.venv/bin/pip install pytest && .venv/bin/python -m pytest tests -q` (offline)
