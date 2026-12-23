# OrbitScope

**Can you get out, and is this asset the real one?**

OrbitScope is a due-diligence agent for Stellar assets. Before a wallet,
treasury, listing team, or AI agent opens a trustline or swaps into an
asset, OrbitScope answers two separate questions with two separate scores:

- **Issuer Control (0-100)** - can the issuer freeze, claw back, or change
  the rules on you? Reads issuer flags (`auth_required`, `auth_revocable`,
  `auth_clawback_enabled`, `auth_immutable`), signer setup and thresholds,
  `home_domain`, and verifies the issuer against its own SEP-1
  `stellar.toml`. Clawback is scored with context: on an identified,
  TOML-verified issuer it is a compliance feature with a warning; on an
  anonymous issuer it is a deny.
- **Exit Liquidity (0-100)** - can you actually leave? Trustline count,
  SDEX bid depth, XLM liquidity-pool reserves and LP concentration, plus a
  concrete **exit simulation**: sell N units, walk the SDEX bids and the
  constant-product AMM pools, report XLM out, best venue, and slippage.

The output is a machine-readable verdict - `allow | warn | deny` with
reason codes - designed to be called by agents *before* they act, via CLI
or the built-in MCP server (`check_asset` tool). Every analysis produces a
canonical decision memo whose SHA-256 hash can be **anchored on Stellar
testnet** (`ManageData`), so a decision can later be proven to have existed
in exactly that form at that ledger.

Built for **Stellar Hacks: Full Orbit** (DoraHacks), December 2026.
Stellar shipped agent wallets, new stablecoins, and $5B+ of real-world
assets in 2026 - and 598 different issuers currently call themselves
"USDC" on mainnet. Trap scanners ask whether an issuer can take your
tokens. OrbitScope asks the other half: whether you can exit, and whether
the asset in front of you is the genuine one.

## Proof it runs on Stellar

Testnet transactions created by this code (verify them yourself):

| What | Tx hash |
|---|---|
| Anchored USDC decision memo (hash `d7010f20...527d8`) | [`ae9abad07830b9167be20f8b1474c0adc38e85dfeaa9f4e21b3a6ac7ca0db124`](https://stellar.expert/explorer/testnet/tx/ae9abad07830b9167be20f8b1474c0adc38e85dfeaa9f4e21b3a6ac7ca0db124) |
| Testnet trap asset: issuer set clawback+revocable | `25651103d5eda480fe00943aa29f850a190f288190f4baae86e952867b111407` |
| Testnet trap asset: holder trustline | `12d0d78b484604764ceb80138585d24e2bb2365426073e4878ff8c3c813b8549` |
| Testnet trap asset: issued 1,000,000 TRAP | `6575c8b1e8d9773a16661e84558c32e56c4f8d96055c52ea66ac68de0b1f1ac8` |

Trap asset: `TRAP:GCBTSSXMGUML5GJG6JA4GYWQODLQUYHTYK235ZUHBEBLBEV3Z5GSWSAR`
(anonymous issuer, clawback on, no home domain, no market - OrbitScope
denies it, see benchmark below). The anchored memo itself is in
[`examples/usdc-memo.json`](examples/usdc-memo.json); read it back with
`python -m orbitscope verify ae9abad07830b9167be20f8b1474c0adc38e85dfeaa9f4e21b3a6ac7ca0db124`.

## How to run

Requires Python 3.10+. No API keys, no secrets, no mainnet funds - data
comes from the public Horizon API, anchoring uses testnet friendbot.

```bash
git clone <this-repo>
cd orbitscope
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt

# One-command demo: real USDC vs look-alike USDC, live mainnet data
.venv/bin/python -m orbitscope demo
```

More commands:

```bash
# Analyze any asset (exit code 2 on DENY, so agents/CI can gate on it)
.venv/bin/python -m orbitscope check USDC:GA5ZSEJYB37JRC5AVCIA5MOP4RHTM335X2KGX3IHOJAPP5RE34K4KZVN --amount 1000
.venv/bin/python -m orbitscope check TRAP:GCBTSSXMGUML5GJG6JA4GYWQODLQUYHTYK235ZUHBEBLBEV3Z5GSWSAR --network testnet --json

# Who else uses this code? (impersonation scan, ranked by trustlines)
.venv/bin/python -m orbitscope impersonators USDC

# Analyze + anchor the memo hash to testnet (friendbot-funded, free)
.venv/bin/python -m orbitscope anchor USDC:GA5ZSEJYB37JRC5AVCIA5MOP4RHTM335X2KGX3IHOJAPP5RE34K4KZVN --memo memo.json
.venv/bin/python -m orbitscope verify <testnet-tx-hash>

# Watch an asset: snapshot risk facts, diff on the next run
.venv/bin/python -m orbitscope watch USDC:GA5ZSEJYB37JRC5AVCIA5MOP4RHTM335X2KGX3IHOJAPP5RE34K4KZVN --state state.json

# MCP server for AI agents (stdio, tools: check_asset, scan_impersonators)
.venv/bin/python -m orbitscope mcp

# Tests (offline)
.venv/bin/pip install pytest && .venv/bin/python -m pytest tests -q
```

Optional env var: `ORBITSCOPE_SECRET` - a **testnet** secret key to anchor
from your own account instead of a throwaway friendbot account. Never put
a mainnet secret in it; anchoring is testnet-only by design.

## Benchmark (live, 23 Dec 2026, mainnet ledger ~66,150,660)

Expected verdicts were labeled before running; the tool matched all five.
Full demo output: [`examples/demo-output.txt`](examples/demo-output.txt).

| Asset | Expected | Issuer Control | Exit Liquidity | Verdict | Why |
|---|---|---|---|---|---|
| USDC (Circle) | allow | 85 | 100 | **ALLOW** | TOML-verified, issuer locked, sell 1,000 -> ~8,792 XLM, 0.1% slippage |
| EURC (Circle) | allow | 85 | 98 | **ALLOW** | TOML-verified, deep exit |
| PYUSD (Paxos) | warn | 60 | 85 | **WARN** | Clawback on an identified issuer + 7.1% exit slippage at 1,000 units |
| USDC look-alike (3,564 trustlines) | deny | 75 | 30 | **DENY** | TOML mismatch, no SDEX bids, no XLM pool - no way out |
| TRAP (testnet, ours) | deny | 15 | 3 | **DENY** | Anonymous clawback issuer, no home domain, no market |

Note the PYUSD row: a single blended score would hide *why* it is risky.
The two-axis split keeps issuer power and exit quality visible separately.

## Who it is for

- **AI agents with wallets** (the 2026 "agents got wallets" track): call
  `check_asset` over MCP before opening a trustline or accepting an asset
  as payment; gate on the verdict and reason codes.
- **Wallet / exchange listing teams**: one screen for impersonators of a
  code, issuer-control flags with identity context, and exit depth.
- **Treasuries and anchors**: watch mode diffs flags, home domain,
  trustlines and pool reserves over time; anchored memos give an audit
  trail for listing/holding decisions.

## How it works

```
Horizon API (assets, accounts, order_book, liquidity_pools)
SEP-1 stellar.toml from issuer home_domain
        |
        v
orbitscope/core.py    two-axis scoring, exit simulation, impersonation scan
orbitscope/cli.py     check / impersonators / demo / anchor / verify / watch / mcp
orbitscope/anchor.py  ManageData memo-hash anchoring on testnet + verify
orbitscope/mcp_server.py  MCP stdio server (check_asset, scan_impersonators)
scripts/create_testnet_trap.py  reproducible dangerous-asset fixture
tests/                offline unit tests (scoring, simulation, MCP)
```

Horizon is approaching end-of-life in favour of Stellar RPC + Portfolio
APIs, so all data access sits behind one `Horizon` adapter class that can
be swapped without touching scoring.

## Honest limitations

- Scores are heuristics over public ledger data, not a guarantee: an
  identified issuer can still freeze funds where the law requires it, and
  liquidity can vanish between the scan and your trade.
- Exit simulation covers SDEX bids and XLM AMM pools; it does not route
  through path payments or non-XLM pools, so true best exit can be better
  than reported, never worse by construction of the venues checked.
- The known-issuer registry is small (USDC/EURC/PYUSD, each verified
  against the issuer's home domain). TOML verification generalises beyond
  it, but a first-seen legitimate issuer still needs human review.
- Anchoring uses `ManageData` on testnet: good proof-of-existence for a
  memo, not a public registry other contracts can query. A Soroban
  registry contract (`attest` / `get_memo`) is the natural next step.
- Watch mode is a local snapshot diff, not a hosted alerting service.

## License

MIT - see [LICENSE](LICENSE).
