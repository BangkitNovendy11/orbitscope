"""Offline unit tests: scoring, exit simulation, verdicts, MCP handler."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from orbitscope.core import analyze, simulate_exit  # noqa: E402
from orbitscope.mcp_server import handle  # noqa: E402


class FakeHorizon:
    """In-memory Horizon stand-in with labeled scenarios."""

    def __init__(self, record, account=None, bids=None, pools=None):
        self._record = record
        self._account = account or {}
        self._bids = bids or []
        self._pools = pools or []

    def asset_record(self, code, issuer):
        return self._record

    def account(self, account_id):
        return self._account

    def order_book_sell_for_xlm(self, code, issuer, limit=200):
        return {"bids": self._bids, "asks": []}

    def pools_vs_xlm(self, code, issuer, limit=50):
        return self._pools

    def latest_ledger(self):
        return 12345


def record(flags=None, trustlines=100000, supply="1000000"):
    return {
        "flags": flags or {},
        "accounts": {"authorized": trustlines},
        "balances": {"authorized": supply},
        "num_liquidity_pools": 3,
        "num_contracts": 10,
        "contract_id": "CEXAMPLE",
    }


GOOD_BIDS = [{"price": "8.8", "amount": "5000"}]
GOOD_POOL = [{
    "id": "pool1", "total_trustlines": "50",
    "reserves": [{"asset": "USDC:GISSUER", "amount": "100000"},
                 {"asset": "native", "amount": "880000"}],
}]


def test_exit_simulation_walks_bids():
    sim = simulate_exit(1000, [{"price": "2", "amount": "600"},
                               {"price": "1", "amount": "600"}], [],
                        "AAA", "GISSUER")
    assert sim["sdex"]["filled"] == 1000
    assert sim["best_xlm_out"] == 1600
    assert sim["fully_exitable"]


def test_exit_simulation_amm_beats_thin_book():
    sim = simulate_exit(1000, [{"price": "8.8", "amount": "10"}], GOOD_POOL,
                        "USDC", "GISSUER")
    assert sim["best_venue"] == "amm"
    assert sim["best_xlm_out"] > 8000


def test_no_exit_is_deny():
    hz = FakeHorizon(record(trustlines=5), account={}, bids=[], pools=[])
    report = analyze("SCAM", "GISSUER", horizon=hz)
    assert report.verdict == "deny"
    assert "NO_EXIT" in [f.code for f in report.findings]


def test_anonymous_clawback_is_deny():
    hz = FakeHorizon(
        record(flags={"auth_clawback_enabled": True}),
        account={}, bids=GOOD_BIDS, pools=GOOD_POOL)
    report = analyze("USDC", "GISSUER", horizon=hz)
    assert report.verdict == "deny"
    assert "CLAWBACK_ANONYMOUS_ISSUER" in [f.code for f in report.findings]


def test_healthy_asset_allows_and_hashes():
    hz = FakeHorizon(
        record(flags={"auth_revocable": True}),
        account={"home_domain": None, "signers": [{"key": "GISSUER", "weight": 0}],
                 "thresholds": {"med_threshold": 2}},
        bids=GOOD_BIDS, pools=GOOD_POOL)
    report = analyze("USDC", "GISSUER", horizon=hz)
    assert report.exit_liquidity_score >= 50
    assert len(report.memo_hash()) == 64
    assert report.memo()["verdict"] == report.verdict


def test_missing_asset_is_deny():
    hz = FakeHorizon(None)
    report = analyze("NOPE", "GISSUER", horizon=hz)
    assert report.verdict == "deny"


def test_mcp_tools_list_and_ping():
    resp = handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    names = [t["name"] for t in resp["result"]["tools"]]
    assert names == ["check_asset", "scan_impersonators"]
    assert handle({"jsonrpc": "2.0", "id": 2, "method": "ping"})["result"] == {}


def test_memo_hash_is_stable():
    hz = FakeHorizon(record(), account={}, bids=GOOD_BIDS, pools=GOOD_POOL)
    report = analyze("USDC", "GISSUER", horizon=hz)
    assert report.memo_hash() == report.memo_hash()
    assert report.memo() == report.memo()
