"""Anchor a decision-memo hash to Stellar testnet and verify it back.

The memo itself stays off-chain (it is large); its SHA-256 hash is written
with a ManageData operation so anyone can later prove the memo existed in
exactly this form at that ledger. Testnet only by design: anchoring a
due-diligence memo must never cost mainnet funds.
"""
from __future__ import annotations

import os
import requests

from stellar_sdk import Keypair, Network, Server, TransactionBuilder

TESTNET_HORIZON = "https://horizon-testnet.stellar.org"
FRIENDBOT = "https://friendbot.stellar.org"


def _fund_with_friendbot(public_key: str) -> None:
    requests.get(FRIENDBOT, params={"addr": public_key}, timeout=30,
                 headers={"User-Agent": "OrbitScope/0.1"}).raise_for_status()


def anchor_memo_hash(asset_code: str, memo_hash: str,
                     secret: str | None = None) -> dict:
    """Write `orbitscope:<CODE>` -> memo_hash (64 hex chars) on testnet.

    Uses ORBITSCOPE_SECRET if set; otherwise generates a throwaway keypair
    and funds it with friendbot. The secret is never printed or stored.
    """
    secret = secret or os.environ.get("ORBITSCOPE_SECRET")
    keypair = Keypair.from_secret(secret) if secret else Keypair.random()
    server = Server(TESTNET_HORIZON)
    try:
        account = server.load_account(keypair.public_key)
    except Exception:  # noqa: BLE001 - unfunded account
        _fund_with_friendbot(keypair.public_key)
        account = server.load_account(keypair.public_key)

    name = f"orbitscope:{asset_code}"[:64]
    tx = (
        TransactionBuilder(account, Network.TESTNET_NETWORK_PASSPHRASE, base_fee=100)
        .append_manage_data_op(data_name=name, data_value=memo_hash.encode())
        .set_timeout(60)
        .build()
    )
    tx.sign(keypair)
    result = server.submit_transaction(tx)
    return {
        "network": "testnet",
        "account": keypair.public_key,
        "data_name": name,
        "memo_hash": memo_hash,
        "tx_hash": result["hash"],
        "ledger": result.get("ledger"),
        "explorer": f"https://stellar.expert/explorer/testnet/tx/{result['hash']}",
    }


def verify_anchor(tx_hash: str) -> dict:
    """Read a testnet tx back and extract the anchored memo hash."""
    server = Server(TESTNET_HORIZON)
    tx = server.transactions().transaction(tx_hash).call()
    ops = server.operations().for_transaction(tx_hash).call()
    anchored = []
    for op in ops["_embedded"]["records"]:
        if op.get("type") == "manage_data":
            value = op.get("value")
            # Horizon returns base64-encoded data values.
            import base64
            decoded = base64.b64decode(value).decode() if value else None
            anchored.append({"name": op.get("name"), "memo_hash": decoded})
    return {
        "tx_hash": tx_hash,
        "ledger": tx.get("ledger"),
        "successful": tx.get("successful"),
        "source_account": tx.get("source_account"),
        "anchored": anchored,
        "explorer": f"https://stellar.expert/explorer/testnet/tx/{tx_hash}",
    }
