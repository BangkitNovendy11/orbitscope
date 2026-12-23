"""Offline edge-case tests: scoring boundaries, exit sim, impersonation, MCP, CLI.

All network access is faked (FakeHorizon) or monkeypatched
(fetch_toml_currencies), so the suite runs with no internet.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import orbitscope.cli as cli  # noqa: E402
import orbitscope.core as core  # noqa: E402
import orbitscope.mcp_server as mcp  # noqa: E402
from orbitscope.core import (  # noqa: E402
    Horizon, analyze, fetch_toml_currencies, impersonation_scan, simulate_exit,
)
from test_core import GOOD_BIDS, GOOD_POOL, FakeHorizon, record  # noqa: E402


def codes(report):
    return [f.code for f in report.findings]


def verified_toml(monkeypatch, code="USDC", issuer="GISSUER"):
    monkeypatch.setattr(core, "fetch_toml_currencies",
                        lambda domain, timeout=10.0: [{"code": code, "issuer": issuer}])


# ---------------- exit simulation edge cases ----------------

def test_exit_sim_zero_amount():
    sim = simulate_exit(0, GOOD_BIDS, GOOD_POOL, "USDC", "GISSUER")
    assert sim["best_xlm_out"] == 0
    assert sim["best_venue"] is None
    assert sim["slippage_pct_vs_spot"] is None
    assert not sim["fully_exitable"]


def test_exit_sim_no_venues():
    sim = simulate_exit(1000, [], [], "AAA", "GISSUER")
    assert sim["best_xlm_out"] == 0
    assert sim["spot_xlm_per_unit"] is None
    assert not sim["fully_exitable"]


def test_exit_sim_partial_fill_is_not_exitable():
    sim = simulate_exit(1000, [{"price": "2", "amount": "10"}], [], "AAA", "GISSUER")
    assert sim["sdex"]["filled"] == 10
    assert sim["best_xlm_out"] == 0  # partial SDEX fill does not count as exit
    assert not sim["fully_exitable"]


def test_exit_sim_ignores_empty_and_foreign_pools():
    pools = [
        {"id": "empty", "reserves": [{"asset": "AAA:GISSUER", "amount": "0"},
                                     {"asset": "native", "amount": "1000"}]},
        {"id": "foreign", "reserves": [{"asset": "BBB:GOTHER", "amount": "1000"},
                                       {"asset": "native", "amount": "1000"}]},
        {"id": "no-reserves"},
    ]
    sim = simulate_exit(100, [], pools, "AAA", "GISSUER")
    assert sim["amm"]["xlm_out"] == 0
    assert sim["amm"]["pool_id"] is None


def test_exit_sim_malformed_numbers_do_not_crash():
    sim = simulate_exit(100, [{"price": "oops", "amount": None},
                              {"price": "1", "amount": "200"}], [],
                        "AAA", "GISSUER")
    assert sim["sdex"]["filled"] == 100
    assert sim["best_xlm_out"] == 100


def test_exit_sim_large_trade_slippage():
    pool = [{"id": "p", "total_trustlines": "9",
             "reserves": [{"asset": "AAA:GISSUER", "amount": "1000"},
                          {"asset": "native", "amount": "1000"}]}]
    sim = simulate_exit(1000, [{"price": "1", "amount": "1"}], pool, "AAA", "GISSUER")
    assert sim["fully_exitable"]          # AMM always fills...
    assert sim["slippage_pct_vs_spot"] > 40  # ...at a brutal price


# ---------------- scoring edge cases ----------------

def test_zero_slippage_earns_full_exit_bonus():
    # Regression: slippage 0.0% was treated as missing (`or 99`), so deep
    # assets (live USDC, 24 Dec 2026) lost 10 liquidity points.
    hz = FakeHorizon(record(), account={}, bids=[{"price": "8.8", "amount": "5000"}],
                     pools=GOOD_POOL)
    report = analyze("USDC", "GISSUER", horizon=hz)
    assert report.exit_simulation["slippage_pct_vs_spot"] == 0.0
    # 30 trustlines + 30 pool + 1 bid level + 20 clean-exit bonus
    assert report.exit_liquidity_score == 81


def test_high_slippage_caps_verdict_at_warn(monkeypatch):
    # Regression: CETES live benchmark exited at 40.8% slippage yet ALLOWed.
    verified_toml(monkeypatch, code="AAA")
    pool = [{"id": "p", "total_trustlines": "50",
             "reserves": [{"asset": "AAA:GISSUER", "amount": "1000"},
                          {"asset": "native", "amount": "1000"}]}]
    hz = FakeHorizon(
        record(trustlines=100000),
        account={"home_domain": "example.com",
                 "signers": [{"key": "GISSUER", "weight": 0}],
                 "thresholds": {"med_threshold": 2}},
        bids=[{"price": "1", "amount": "1"}], pools=pool)
    report = analyze("AAA", "GISSUER", horizon=hz)
    assert report.exit_simulation["slippage_pct_vs_spot"] > 10
    assert "HIGH_SLIPPAGE" in codes(report)
    assert report.verdict == "warn"


def test_identified_clawback_warns_not_denies(monkeypatch):
    verified_toml(monkeypatch)
    hz = FakeHorizon(
        record(flags={"auth_clawback_enabled": True, "auth_revocable": True,
                      "auth_required": True}),
        account={"home_domain": "example.com",
                 "signers": [{"key": "GISSUER", "weight": 0}],
                 "thresholds": {"med_threshold": 2}},
        bids=GOOD_BIDS, pools=GOOD_POOL)
    report = analyze("USDC", "GISSUER", horizon=hz)
    assert "CLAWBACK_IDENTIFIED_ISSUER" in codes(report)
    assert "CLAWBACK_ANONYMOUS_ISSUER" not in codes(report)
    assert report.issuer_control_score == 60  # 100 -15 clawback -15 revocable -10 required
    assert report.verdict == "warn"


def test_toml_mismatch_and_single_key_deductions(monkeypatch):
    monkeypatch.setattr(core, "fetch_toml_currencies", lambda domain, timeout=10.0: [])
    hz = FakeHorizon(
        record(),
        account={"home_domain": "example.com",
                 "signers": [{"key": "GISSUER", "weight": 1}],
                 "thresholds": {"med_threshold": 1}},
        bids=GOOD_BIDS, pools=GOOD_POOL)
    report = analyze("USDC", "GISSUER", horizon=hz)
    assert "TOML_MISMATCH" in codes(report)
    assert "SINGLE_KEY_ISSUER" in codes(report)
    assert report.issuer_control_score == 75  # 100 -15 mismatch -10 single key


def test_immutable_flag_is_info_only(monkeypatch):
    verified_toml(monkeypatch)
    hz = FakeHorizon(
        record(flags={"auth_immutable": True}),
        account={"home_domain": "example.com",
                 "signers": [{"key": "GISSUER", "weight": 0}],
                 "thresholds": {"med_threshold": 2}},
        bids=GOOD_BIDS, pools=GOOD_POOL)
    report = analyze("USDC", "GISSUER", horizon=hz)
    assert "AUTH_IMMUTABLE" in codes(report)
    assert report.issuer_control_score == 100
    assert report.verdict == "allow"


def test_no_home_domain_and_locked_issuer():
    hz = FakeHorizon(
        record(),
        account={"signers": [{"key": "GISSUER", "weight": 0}],
                 "thresholds": {"med_threshold": 2}},
        bids=GOOD_BIDS, pools=GOOD_POOL)
    report = analyze("USDC", "GISSUER", horizon=hz)
    assert "NO_HOME_DOMAIN" in codes(report)
    assert "ISSUER_LOCKED" in codes(report)
    assert report.issuer_control_score == 80


def test_lp_concentration_and_supply_mismatch_findings():
    pool = [{"id": "p", "total_trustlines": "1",
             "reserves": [{"asset": "AAA:GISSUER", "amount": "100000"},
                          {"asset": "native", "amount": "880000"}]}]
    hz = FakeHorizon(record(trustlines=50, supply="100000000000000"),
                     account={}, bids=GOOD_BIDS, pools=pool)
    report = analyze("AAA", "GISSUER", horizon=hz)
    assert "LP_CONCENTRATED" in codes(report)
    assert "FEW_TRUSTLINES" in codes(report)
    assert "SUPPLY_TRUSTLINE_MISMATCH" in codes(report)


def test_control_floor_denies_despite_liquidity():
    hz = FakeHorizon(
        record(flags={"auth_clawback_enabled": True, "auth_revocable": True,
                      "auth_required": True}),
        account={"signers": [{"key": "GISSUER", "weight": 1}],
                 "thresholds": {"med_threshold": 1}},
        bids=GOOD_BIDS, pools=GOOD_POOL)
    report = analyze("AAA", "GISSUER", horizon=hz)
    assert report.issuer_control_score < 35
    assert report.verdict == "deny"


def test_memo_hash_changes_with_scores():
    hz = FakeHorizon(record(), account={}, bids=GOOD_BIDS, pools=GOOD_POOL)
    a = analyze("USDC", "GISSUER", horizon=hz)
    hz2 = FakeHorizon(record(trustlines=3), account={}, bids=[], pools=[])
    b = analyze("USDC", "GISSUER", horizon=hz2)
    assert a.memo_hash() != b.memo_hash()
    assert a.to_dict()["memo_hash"] == a.memo_hash()
    assert a.to_dict()["reason_codes"] == codes(a)


def test_fetch_toml_rejects_bad_domains_offline():
    assert fetch_toml_currencies("") == []
    assert fetch_toml_currencies("evil.com/../etc") == []
    assert fetch_toml_currencies("a b.com") == []


def test_horizon_rejects_unknown_network():
    with pytest.raises(ValueError):
        Horizon("devnet")


# ---------------- impersonation scan ----------------

class FakeScanHorizon:
    def assets_by_code(self, code):
        def rec(issuer, trust):
            return {"asset_issuer": issuer, "accounts": {"authorized": trust},
                    "balances": {"authorized": "1000"}, "flags": {}}
        return [rec("GSMALL", 10),
                rec("GA5ZSEJYB37JRC5AVCIA5MOP4RHTM335X2KGX3IHOJAPP5RE34K4KZVN", 2000000),
                rec("GBIGUNKNOWN", 50000)]


def test_impersonation_scan_ranks_and_hints():
    rows = impersonation_scan("USDC", horizon=FakeScanHorizon())
    assert [r["issuer"] for r in rows] == [
        "GA5ZSEJYB37JRC5AVCIA5MOP4RHTM335X2KGX3IHOJAPP5RE34K4KZVN",
        "GBIGUNKNOWN", "GSMALL"]
    assert [r["verdict_hint"] for r in rows] == ["known", "established", "look-alike?"]
    assert rows[0]["known_issuer"] is True


# ---------------- MCP edge cases ----------------

def test_mcp_initialize_and_notification():
    resp = mcp.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert resp["result"]["serverInfo"]["name"] == "orbitscope"
    assert mcp.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None


def test_mcp_unknown_method_is_jsonrpc_error():
    resp = mcp.handle({"jsonrpc": "2.0", "id": 9, "method": "nope"})
    assert resp["error"]["code"] == -32601
    assert resp["id"] == 9


def test_mcp_unknown_tool_and_missing_args_are_tool_errors():
    resp = mcp.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                       "params": {"name": "send_money", "arguments": {}}})
    assert resp["result"]["isError"] is True
    resp = mcp.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                       "params": {"name": "check_asset", "arguments": {}}})
    assert resp["result"]["isError"] is True


def test_mcp_check_asset_roundtrip(monkeypatch):
    hz = FakeHorizon(record(), account={}, bids=GOOD_BIDS, pools=GOOD_POOL)
    monkeypatch.setattr(mcp, "analyze",
                        lambda code, issuer, network="mainnet", sell_amount=1000.0:
                        analyze(code, issuer, network=network,
                                sell_amount=sell_amount, horizon=hz))
    resp = mcp.handle({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                       "params": {"name": "check_asset",
                                  "arguments": {"asset_code": "USDC",
                                                "issuer": "GISSUER"}}})
    assert resp["result"]["isError"] is False
    assert '"verdict"' in resp["result"]["content"][0]["text"]


# ---------------- CLI edge cases ----------------

def test_cli_parse_asset():
    assert cli._parse_asset("USDC:GABC") == ("USDC", "GABC")
    with pytest.raises(SystemExit):
        cli._parse_asset("USDC")


def test_cli_check_exit_code_gates_deny(monkeypatch, capsys):
    hz = FakeHorizon(None)
    monkeypatch.setattr(cli, "analyze",
                        lambda code, issuer, network="mainnet", sell_amount=1000.0:
                        analyze(code, issuer, network=network,
                                sell_amount=sell_amount, horizon=hz))
    rc = cli.main(["check", "NOPE:GISSUER", "--json"])
    assert rc == 2
    assert '"verdict": "deny"' in capsys.readouterr().out
