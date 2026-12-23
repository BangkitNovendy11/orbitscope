"""OrbitScope core: Horizon data, two-axis scoring, exit simulation.

Two questions, two scores (never one blended number):
  * Issuer Control  -- can the issuer freeze/claw back / change the rules?
  * Exit Liquidity  -- can you actually get out, and is this the real asset?
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import urllib.parse
import urllib.request

import requests
from dataclasses import dataclass, field
from datetime import datetime, timezone

HORIZON = {
    "mainnet": "https://horizon.stellar.org",
    "testnet": "https://horizon-testnet.stellar.org",
}

# Issuers verified against the issuer's own SEP-1 stellar.toml home domain.
KNOWN_ISSUERS = {
    ("USDC", "GA5ZSEJYB37JRC5AVCIA5MOP4RHTM335X2KGX3IHOJAPP5RE34K4KZVN"): "circle.com",
    ("EURC", "GDHU6WRG4IEQXM5NZ4BMPKOXHW76MZM4Y2IEMFDVXBSDP6SJY4ITNPP2"): "circle.com",
    ("PYUSD", "GDQE7IXJ4HUHV6RQHIUPRJSEZE4DRS5WY577O2FY6YQ5LVWZ7JZTU2V5"): "token-metadata.paxos.com",
}


class HorizonError(RuntimeError):
    pass


class Horizon:
    """Thin Horizon REST client (stdlib only). Horizon is approaching
    end-of-life in favour of Stellar RPC + Portfolio APIs, so all data
    access is isolated behind this adapter."""

    def __init__(self, network: str = "mainnet", timeout: float = 20.0):
        if network not in HORIZON:
            raise ValueError(f"unknown network {network!r}")
        self.network = network
        self.base = HORIZON[network]
        self.timeout = timeout

    def get(self, path: str, params: dict | None = None) -> dict:
        url = self.base + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        last_exc: Exception | None = None
        for _ in range(3):  # retry transient network failures
            try:
                resp = requests.get(url, timeout=self.timeout,
                                    headers={"User-Agent": "OrbitScope/0.1"})
                resp.raise_for_status()
                return resp.json()
            except Exception as exc:  # noqa: BLE001 - retried, then surfaced
                last_exc = exc
        raise HorizonError(f"GET {url} failed: {last_exc}") from last_exc

    def asset_record(self, code: str, issuer: str) -> dict | None:
        data = self.get("/assets", {"asset_code": code, "asset_issuer": issuer, "limit": 1})
        records = data.get("_embedded", {}).get("records", [])
        return records[0] if records else None

    def assets_by_code(self, code: str, max_pages: int = 25) -> list[dict]:
        """All issuers using `code`, following Horizon cursor pagination.

        Popular codes (USDC) have thousands of look-alike issuers and the
        first page is ordered by paging token, not by trustlines -- stopping
        at page one would hide the real issuer. Known issuers for the code
        are always fetched directly as a safety net.
        """
        records: list[dict] = []
        seen: set[str] = set()
        path: str | None = "/assets"
        params: dict | None = {"asset_code": code, "limit": 200, "order": "asc"}
        for _ in range(max_pages):
            if path is None:
                break
            if path.startswith("http"):
                resp = requests.get(path, timeout=self.timeout,
                                    headers={"User-Agent": "OrbitScope/0.1"})
                resp.raise_for_status()
                data = resp.json()
            else:
                data = self.get(path, params)
            page = data.get("_embedded", {}).get("records", [])
            if not page:
                break
            for rec in page:
                if rec["asset_issuer"] not in seen:
                    seen.add(rec["asset_issuer"])
                    records.append(rec)
            path = data.get("_links", {}).get("next", {}).get("href")
            params = None
            if len(page) < 200:
                break
        for (known_code, known_issuer) in KNOWN_ISSUERS:
            if known_code == code and known_issuer not in seen:
                rec = self.asset_record(code, known_issuer)
                if rec:
                    records.append(rec)
        return records

    def account(self, account_id: str) -> dict | None:
        try:
            return self.get(f"/accounts/{account_id}")
        except HorizonError:
            return None

    def order_book_sell_for_xlm(self, code: str, issuer: str, limit: int = 50) -> dict:
        """Book where `code:issuer` is sold and native XLM is bought.

        Bids are priced in XLM per unit of the asset; bid amount is the
        quantity of the asset bidders will absorb.
        """
        atype = "credit_alphanum4" if len(code) <= 4 else "credit_alphanum12"
        return self.get("/order_book", {
            "selling_asset_type": atype,
            "selling_asset_code": code,
            "selling_asset_issuer": issuer,
            "buying_asset_type": "native",
            "limit": limit,
        })

    def pools_vs_xlm(self, code: str, issuer: str, limit: int = 20) -> list[dict]:
        data = self.get("/liquidity_pools", {
            "reserves": f"{code}:{issuer},native", "limit": limit,
        })
        return data.get("_embedded", {}).get("records", [])

    def latest_ledger(self) -> int | None:
        try:
            data = self.get("/ledgers", {"limit": 1, "order": "desc"})
            rec = data["_embedded"]["records"][0]
            return int(rec["sequence"])
        except Exception:  # noqa: BLE001
            return None


def fetch_toml_currencies(home_domain: str, timeout: float = 10.0) -> list[dict]:
    """Fetch SEP-1 stellar.toml and extract [[CURRENCIES]] code/issuer pairs."""
    if not re.fullmatch(r"[A-Za-z0-9.-]+", home_domain or ""):
        return []
    url = f"https://{home_domain}/.well-known/stellar.toml"
    req = urllib.request.Request(url, headers={"User-Agent": "OrbitScope/0.1"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            text = resp.read().decode(errors="replace")
    except Exception:  # noqa: BLE001
        return []
    currencies: list[dict] = []
    for block in re.split(r"\[\[CURRENCIES\]\]", text)[1:]:
        block = block.split("[[")[0]
        code = re.search(r'^\s*code\s*=\s*"([^"]+)"', block, re.M)
        issuer = re.search(r'^\s*issuer\s*=\s*"([^"]+)"', block, re.M)
        if code and issuer:
            currencies.append({"code": code.group(1), "issuer": issuer.group(1)})
    return currencies


@dataclass
class Finding:
    code: str
    severity: str  # info | warn | deny
    message: str


@dataclass
class Report:
    asset_code: str
    issuer: str
    network: str
    ledger: int | None
    issuer_control_score: int
    exit_liquidity_score: int
    verdict: str  # allow | warn | deny
    findings: list[Finding] = field(default_factory=list)
    facts: dict = field(default_factory=dict)
    exit_simulation: dict = field(default_factory=dict)

    _memo_cache: dict | None = field(default=None, repr=False, compare=False)

    def memo(self) -> dict:
        """Canonical, hashable decision memo (what gets anchored on-chain).

        Computed once and cached: the hash printed, the hash anchored and
        the hash in the saved memo must be the same hash.
        """
        if self._memo_cache is not None:
            return dict(self._memo_cache)
        memo = {
            "tool": "orbitscope",
            "version": "0.1.0",
            "asset": f"{self.asset_code}:{self.issuer}",
            "network": self.network,
            "ledger": self.ledger,
            "issuer_control_score": self.issuer_control_score,
            "exit_liquidity_score": self.exit_liquidity_score,
            "verdict": self.verdict,
            "reason_codes": [f.code for f in self.findings],
            "exit_simulation": self.exit_simulation,
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }
        self._memo_cache = memo
        return dict(memo)

    def memo_hash(self) -> str:
        canonical = json.dumps(self.memo(), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode()).hexdigest()

    def to_dict(self) -> dict:
        return {
            "asset": f"{self.asset_code}:{self.issuer}",
            "network": self.network,
            "ledger": self.ledger,
            "issuer_control_score": self.issuer_control_score,
            "exit_liquidity_score": self.exit_liquidity_score,
            "verdict": self.verdict,
            "reason_codes": [f.code for f in self.findings],
            "findings": [vars(f) for f in self.findings],
            "facts": self.facts,
            "exit_simulation": self.exit_simulation,
            "memo_hash": self.memo_hash(),
        }


def _f(value, default=0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def simulate_exit(amount: float, bids: list[dict], pools: list[dict],
                  code: str, issuer: str) -> dict:
    """Estimate XLM received selling `amount` of the asset.

    Two venues are simulated independently and the better one is reported:
    walking SDEX bids, and constant-product AMM pools (30 bp fee).
    """
    # --- SDEX: walk bids (price = XLM per asset unit) ---
    remaining, sdex_out, levels = amount, 0.0, 0
    best_bid = _f(bids[0]["price"]) if bids else 0.0
    for bid in bids:
        if remaining <= 0:
            break
        take = min(remaining, _f(bid["amount"]))
        sdex_out += take * _f(bid["price"])
        remaining -= take
        levels += 1
    sdex_filled = amount - remaining

    # --- AMM pools vs XLM ---
    amm_out, amm_pool = 0.0, None
    for pool in pools:
        reserves = {r["asset"]: _f(r["amount"]) for r in pool.get("reserves", [])}
        r_asset = reserves.get(f"{code}:{issuer}", 0.0)
        r_xlm = reserves.get("native", 0.0)
        if r_asset <= 0 or r_xlm <= 0:
            continue
        effective = amount * 0.997  # 30 bp pool fee
        out = r_xlm * effective / (r_asset + effective)
        if out > amm_out:
            amm_out, amm_pool = out, pool.get("id")

    spot = best_bid or (amm_out / amount if amount and amm_out else 0.0)
    best_out = max(sdex_out if sdex_filled >= amount else 0.0, amm_out)
    venue = "amm" if amm_out >= (sdex_out if sdex_filled >= amount else 0.0) else "sdex"
    ideal = spot * amount
    slippage = (1 - best_out / ideal) * 100 if ideal > 0 and best_out > 0 else None
    return {
        "sell_amount": amount,
        "spot_xlm_per_unit": round(spot, 8) if spot else None,
        "sdex": {"filled": round(sdex_filled, 4), "xlm_out": round(sdex_out, 4),
                 "levels_walked": levels, "bid_levels": len(bids)},
        "amm": {"xlm_out": round(amm_out, 4), "pool_id": amm_pool},
        "best_venue": venue if best_out > 0 else None,
        "best_xlm_out": round(best_out, 4),
        "slippage_pct_vs_spot": round(slippage, 3) if slippage is not None else None,
        "fully_exitable": bool(best_out > 0 and (venue == "amm" or sdex_filled >= amount)),
    }


def analyze(code: str, issuer: str, network: str = "mainnet",
            sell_amount: float = 1000.0, horizon: Horizon | None = None) -> Report:
    hz = horizon or Horizon(network)
    findings: list[Finding] = []
    record = hz.asset_record(code, issuer)
    if record is None:
        return Report(code, issuer, network, hz.latest_ledger(), 0, 0, "deny",
                      [Finding("ASSET_NOT_FOUND", "deny",
                               "No such asset on this network; do not open a trustline.")])

    flags = record.get("flags", {})
    accounts = record.get("accounts", {})
    trustlines = int(accounts.get("authorized", 0))
    supply = _f(record.get("balances", {}).get("authorized"))
    issuer_acct = hz.account(issuer) or {}
    home_domain = issuer_acct.get("home_domain")
    signers = issuer_acct.get("signers", [])
    thresholds = issuer_acct.get("thresholds", {})
    master = next((s for s in signers if s.get("key") == issuer), None)
    master_weight = int(master["weight"]) if master else None
    toml = fetch_toml_currencies(home_domain) if home_domain else []
    toml_match = any(c["code"] == code and c["issuer"] == issuer for c in toml)
    known_domain = KNOWN_ISSUERS.get((code, issuer))

    # ---------- Issuer Control score (100 = issuer can do least) ----------
    control = 100
    if flags.get("auth_clawback_enabled"):
        if home_domain and toml_match:
            control -= 15
            findings.append(Finding("CLAWBACK_IDENTIFIED_ISSUER", "warn",
                "Clawback enabled, but issuer is identified via home domain + SEP-1 TOML; "
                "common for regulated stablecoins/RWA, still a seizure capability."))
        else:
            control -= 40
            findings.append(Finding("CLAWBACK_ANONYMOUS_ISSUER", "deny",
                "Clawback enabled and issuer is not identified (no matching home domain/TOML): "
                "the issuer can take tokens back."))
    if flags.get("auth_revocable"):
        control -= 15
        findings.append(Finding("AUTH_REVOCABLE", "warn",
            "Issuer can revoke trustline authorization (freeze your balance)."))
    if flags.get("auth_required"):
        control -= 10
        findings.append(Finding("AUTH_REQUIRED", "warn",
            "Trustlines need issuer approval; exit can be gated."))
    if flags.get("auth_immutable"):
        findings.append(Finding("AUTH_IMMUTABLE", "info",
            "Issuer flags are immutable; control settings cannot be tightened later."))
    if not home_domain:
        control -= 20
        findings.append(Finding("NO_HOME_DOMAIN", "warn",
            "Issuer account has no home_domain; no SEP-1 identity to verify."))
    elif not toml_match:
        control -= 15
        findings.append(Finding("TOML_MISMATCH", "warn",
            f"home_domain {home_domain} set, but its stellar.toml does not list this code+issuer."))
    else:
        findings.append(Finding("TOML_VERIFIED", "info",
            f"SEP-1 stellar.toml at {home_domain} lists this exact code+issuer."))
    if known_domain:
        findings.append(Finding("KNOWN_ISSUER", "info",
            f"Issuer matches the known {code} issuer ({known_domain})."))
    if master_weight == 0:
        findings.append(Finding("ISSUER_LOCKED", "info",
            "Master key weight is 0; issuer account is locked, supply cannot grow."))
    elif len(signers) <= 1 and (thresholds.get("med_threshold", 0) or 0) <= 1:
        control -= 10
        findings.append(Finding("SINGLE_KEY_ISSUER", "warn",
            "Single signer with low thresholds; one compromised key controls the asset."))
    control = max(0, min(100, control))

    # ---------- Exit Liquidity score ----------
    book = hz.order_book_sell_for_xlm(code, issuer)
    bids, asks = book.get("bids", []), book.get("asks", [])
    pools = hz.pools_vs_xlm(code, issuer)
    pool_xlm = sum(_f(r["amount"]) for p in pools for r in p.get("reserves", [])
                   if r["asset"] == "native")
    pool_trustlines = [int(_f(p.get("total_trustlines"))) for p in pools]
    sim = simulate_exit(sell_amount, bids, pools, code, issuer)

    liquidity = 0
    liquidity += min(30, int(10 * math.log10(trustlines + 1))) if trustlines else 0
    liquidity += min(30, int(8 * math.log10(pool_xlm + 1))) if pool_xlm else 0
    liquidity += min(20, len(bids))  # bid depth levels
    slippage = sim["slippage_pct_vs_spot"]
    if sim["fully_exitable"] and slippage is not None and slippage < 2:
        liquidity += 20
    elif sim["fully_exitable"] and slippage is not None and slippage < 10:
        liquidity += 10
    # A fully-fillable exit at >10% slippage earns no bonus: the expanded
    # benchmark (CETES, 24 Dec 2026) showed 40.8% slippage scoring ALLOW.
    liquidity = max(0, min(100, liquidity))

    if trustlines < 100:
        findings.append(Finding("FEW_TRUSTLINES", "warn",
            f"Only {trustlines} authorized trustlines; holder base is tiny."))
    if not bids and pool_xlm == 0:
        findings.append(Finding("NO_EXIT", "deny",
            "No SDEX bids and no XLM liquidity pool: there is currently no way out."))
    elif not sim["fully_exitable"]:
        findings.append(Finding("THIN_EXIT", "warn",
            f"Selling {sell_amount:g} units cannot fully fill on SDEX and AMM output is poor."))
    if slippage is not None and slippage > 10:
        findings.append(Finding("HIGH_SLIPPAGE", "warn",
            f"Exit simulation slippage is {slippage:g}% vs spot at "
            f"{sell_amount:g} units; you can leave, but at a steep discount."))
    if pools and max(pool_trustlines or [0]) <= 2:
        findings.append(Finding("LP_CONCENTRATED", "warn",
            "Largest XLM pool has <=2 LP trustlines; one LP can pull the liquidity."))
    if supply > 0 and trustlines > 0 and supply / max(trustlines, 1) > 1e9:
        findings.append(Finding("SUPPLY_TRUSTLINE_MISMATCH", "warn",
            "Huge issued supply against few trustlines; classic look-alike/spam pattern."))

    # ---------- Verdict ----------
    severities = {f.severity for f in findings}
    if "deny" in severities or control < 35 or liquidity < 15:
        verdict = "deny"
    elif control < 70 or liquidity < 50 or (slippage is not None and slippage > 10):
        # Warn findings on an otherwise strong asset (e.g. a regulated
        # stablecoin's revocable flag) are reported, not gated: the scores
        # already price them in.
        verdict = "warn"
    else:
        verdict = "allow"

    facts = {
        "trustlines_authorized": trustlines,
        "supply_authorized": supply,
        "flags": flags,
        "home_domain": home_domain,
        "toml_match": toml_match,
        "known_issuer": bool(known_domain),
        "signers": len(signers),
        "master_weight": master_weight,
        "num_liquidity_pools": record.get("num_liquidity_pools"),
        "num_contracts": record.get("num_contracts"),
        "contract_id": record.get("contract_id"),
        "pool_xlm_reserve_total": round(pool_xlm, 2),
        "sdex_bid_levels": len(bids),
        "sdex_ask_levels": len(asks),
    }
    return Report(code, issuer, network, hz.latest_ledger(), control, liquidity,
                  verdict, findings, facts, sim)


def impersonation_scan(code: str, network: str = "mainnet",
                       horizon: Horizon | None = None) -> list[dict]:
    """Every issuer using this asset code, ranked by trustlines.

    Same code + different issuer = a different asset. Look-alikes are the
    oldest Stellar trap; this makes them visible in one screen.
    """
    hz = horizon or Horizon(network)
    rows = []
    for rec in hz.assets_by_code(code):
        issuer = rec["asset_issuer"]
        trustlines = int(rec.get("accounts", {}).get("authorized", 0))
        rows.append({
            "code": code,
            "issuer": issuer,
            "trustlines": trustlines,
            "supply": _f(rec.get("balances", {}).get("authorized")),
            "flags": rec.get("flags", {}),
            "known_issuer": (code, issuer) in KNOWN_ISSUERS,
            "verdict_hint": "known" if (code, issuer) in KNOWN_ISSUERS
                            else ("established" if trustlines >= 10000 else "look-alike?"),
        })
    return sorted(rows, key=lambda r: r["trustlines"], reverse=True)
