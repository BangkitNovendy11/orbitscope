"""Create a deliberately dangerous testnet asset for the benchmark.

Anonymous issuer, clawback + revocable flags, no home domain, no liquidity.
OrbitScope should DENY it. Testnet only; keys are throwaway and the secret
is never printed (only public keys and tx hashes).
"""
import json
import requests

from stellar_sdk import Asset, Keypair, Network, Server, TransactionBuilder

server = Server("https://horizon-testnet.stellar.org")


def fund(public_key: str) -> None:
    requests.get("https://friendbot.stellar.org",
                 params={"addr": public_key}, timeout=30,
                 headers={"User-Agent": "OrbitScope/0.1"}).raise_for_status()


def submit(keypair: Keypair, builder_ops) -> dict:
    account = server.load_account(keypair.public_key)
    tx = TransactionBuilder(
        account, Network.TESTNET_NETWORK_PASSPHRASE, base_fee=100)
    for op in builder_ops:
        tx = op(tx)
    tx = tx.set_timeout(60).build()
    tx.sign(keypair)
    return server.submit_transaction(tx)


def main() -> None:
    issuer = Keypair.random()
    holder = Keypair.random()
    fund(issuer.public_key)
    fund(holder.public_key)
    asset = Asset("TRAP", issuer.public_key)

    # Issuer enables clawback + revocable, sets no home domain.
    # AUTH_REVOCABLE (2) | AUTH_CLAWBACK_ENABLED (8)
    r1 = submit(issuer, [lambda tx: tx.append_set_options_op(set_flags=2 | 8)])
    # Holder opens a trustline, issuer pays 1,000,000 TRAP. No market is made.
    r2 = submit(holder, [lambda tx: tx.append_change_trust_op(asset=asset)])
    r3 = submit(issuer, [lambda tx: tx.append_payment_op(
        destination=holder.public_key, asset=asset, amount="1000000")])

    print(json.dumps({
        "asset": f"TRAP:{issuer.public_key}",
        "issuer": issuer.public_key,
        "holder": holder.public_key,
        "txs": {"set_flags": r1["hash"], "trustline": r2["hash"],
                "payment": r3["hash"]},
        "check_command": f"python -m orbitscope check TRAP:{issuer.public_key} "
                         "--network testnet",
    }, indent=2))


if __name__ == "__main__":
    main()
