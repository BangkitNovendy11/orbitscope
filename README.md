<p align="center"><img src="assets/logo.png" alt="OrbitScope logo" width="160"></p>

# OrbitScope

[![tests](https://github.com/BangkitNovendy11/orbitscope/actions/workflows/tests.yml/badge.svg)](https://github.com/BangkitNovendy11/orbitscope/actions/workflows/tests.yml)

**Can you get out, and is this asset the real one?**

**Live demo (browser, no install): https://bangkitnovendy11.github.io/orbitscope/**

![OrbitScope demo](assets/demo.gif)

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
"USDC" on mainnet (re-verified live 24 Dec 2026:
`python -m orbitscope impersonators USDC`). Trap scanners ask whether an
issuer can take your tokens. OrbitScope asks the other half: whether
you can exit, and whether the asset in front of you is the genuine one.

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

# Reproduce the live benchmark table (writes examples/benchmark.json)
.venv/bin/python scripts/benchmark.py

# Tests (32, offline, also run in GitHub Actions CI)
.venv/bin/pip install pytest && .venv/bin/python -m pytest tests -q
```

Optional env var: `ORBITSCOPE_SECRET` - a **testnet** secret key to anchor
from your own account instead of a throwaway friendbot account. Never put
a mainnet secret in it; anchoring is testnet-only by design.

## Benchmark (live, 24 Dec 2026 WIB / 23 Dec UTC, mainnet ledger ~66,150,860)

Expected verdicts were labeled **before** running, based only on what each
asset is. Issuers for the six newer rows were discovered live as the top
issuer by trustlines for that code (no address hard-coded from memory).
Sell amount is 1,000 units for every row. Full machine-readable results:
[`examples/benchmark.json`](examples/benchmark.json); reproduce with
`.venv/bin/python scripts/benchmark.py`. Demo output:
[`examples/demo-output.txt`](examples/demo-output.txt).

| Asset | Expected | Issuer Control | Exit Liquidity | Verdict | Why (live facts) |
|---|---|---|---|---|---|
| USDC (Circle) | allow | 85 | 100 | **ALLOW** | TOML-verified (circle.com), issuer locked, 2,647,394 trustlines, sell 1,000 -> 8,780 XLM, 0.006% slippage |
| EURC (Circle) | allow | 85 | 98 | **ALLOW** | TOML-verified, 63,119 trustlines, sell 1,000 -> 9,298 XLM, 0.35% slippage |
| PYUSD (Paxos) | warn | 60 | 95 | **WARN** | Clawback+revocable on a TOML-verified issuer (token-metadata.paxos.com); exit itself is deep (8,152 XLM, 0% slippage) - the risk is issuer power, not liquidity |
| USDC look-alike (top non-known issuer) | deny | 75 | 30 | **DENY** | 3,564 trustlines, home_domain lobstr.co but TOML mismatch, no SDEX bids, no XLM pool - no way out |
| TRAP (testnet, ours) | deny | 15 | 3 | **DENY** | Anonymous clawback issuer, no home domain, no market |
| AQUA (community/DeFi) | allow | 100 | 100 | **ALLOW** | TOML-verified (aqua.network), issuer locked, 192,135 trustlines, sell 1,000 -> 1.64 XLM via AMM, 0.07% slippage |
| ARST (peso stablecoin anchor) | warn | 100 | 93 | **ALLOW** ⚠️ | **Mismatch, tool more permissive:** expected a thin XLM exit, but 328,667 trustlines, TOML-verified (pubnet-sep.latamex.com), AMM exit 3.01 XLM at 0.16% slippage |
| BENJI (RWA, Franklin Templeton) | warn | 60 | 30 | **DENY** ⚠️ | **Mismatch, tool stricter:** TOML-verified (www.franklintempleton.com), issuer locked, but auth_required+revocable+clawback and *zero* SDEX bids / XLM pools - identified and real, yet no XLM exit exists, so for "can you get out?" the answer is no |
| CETES (RWA T-bill, Etherfuse) | warn | 70 | 70 | **WARN** | Clawback+revocable on TOML-verified issuer (etherfuse.com); exit fills but at **40.8% slippage** (218.7 XLM) - `HIGH_SLIPPAGE` caps the verdict at warn |
| SHX (Stronghold) | allow | 100 | 100 | **ALLOW** | `auth_immutable`, TOML-verified (stronghold.co), issuer locked, 95,399 trustlines, sell 1,000 -> 24.06 XLM |
| BRZ (real code, tiny on Stellar) | warn | 75 | 26 | **WARN** | Top issuer has only 102 trustlines; home_domain stellar.brztoken.io set but its TOML does not list this code+issuer; SDEX fills only 58 of 1,000 units |

**9/11 matched the pre-labeled expectation.** The two mismatches are kept
in the table, not cherry-picked away: ARST's exit was deeper than
expected, and BENJI shows the two-axis split working as intended - a
genuine, identified RWA can still be a deny *for exit purposes*.

Honest footnote: the first expanded run also exposed two scoring bugs -
0.0% slippage was treated as missing data (live USDC scored Exit 90
instead of 100), and CETES's 40.8%-slippage exit scored ALLOW. Both are
fixed, covered by regression tests in `tests/test_edge.py`, and the table
above is the re-run after the fix. Note the PYUSD row too: a single
blended score would hide *why* it is risky; the two-axis split keeps
issuer power and exit quality visible separately.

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

```mermaid
flowchart TD
    A["Wallet / treasury / AI agent<br/>about to trust or swap an asset"] --> B{"Entry point"}
    B --> C["CLI<br/>check / demo / impersonators / watch"]
    B --> D["MCP server (stdio)<br/>check_asset / scan_impersonators"]
    B --> E["Browser demo<br/>bangkitnovendy11.github.io/orbitscope"]
    C --> F["orbitscope/core.py<br/>two-axis scoring + exit simulation"]
    D --> F
    F --> G["Horizon adapter<br/>assets / accounts / order_book / liquidity_pools"]
    F --> H["SEP-1 stellar.toml<br/>from issuer home_domain"]
    G --> I["Issuer Control 0-100<br/>flags, signers, TOML identity"]
    G --> J["Exit Liquidity 0-100<br/>trustlines, SDEX bids, AMM pools"]
    H --> I
    J --> K["Exit simulation<br/>sell N: walk bids + constant-product pools"]
    I --> L["Verdict allow | warn | deny<br/>+ reason codes (JSON)"]
    K --> L
    L --> M["Canonical decision memo<br/>SHA-256 hash"]
    M --> N["Anchored on Stellar testnet<br/>ManageData, verifiable by tx hash"]
```

```
orbitscope/core.py    Horizon adapter, two-axis scoring, exit simulation,
                      impersonation scan (all data access isolated here)
orbitscope/cli.py     check / impersonators / demo / anchor / verify / watch / mcp
orbitscope/anchor.py  ManageData memo-hash anchoring on testnet + verify
orbitscope/mcp_server.py  MCP stdio server (check_asset, scan_impersonators)
scripts/benchmark.py  reproducible live benchmark -> examples/benchmark.json
scripts/create_testnet_trap.py  reproducible dangerous-asset fixture
tests/                32 offline tests (scoring, simulation, MCP, CLI gating)
docs/index.html       live browser demo (GitHub Pages)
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
  it - AQUA, ARST, BENJI, CETES and SHX all verified live in the
  benchmark above without registry entries - but a first-seen legitimate
  issuer still needs human review.
- Anchoring uses `ManageData` on testnet: good proof-of-existence for a
  memo, not a public registry other contracts can query. A Soroban
  registry contract (`attest` / `get_memo`) is the natural next step.
- Watch mode is a local snapshot diff, not a hosted alerting service.

## License

MIT - see [LICENSE](LICENSE).
