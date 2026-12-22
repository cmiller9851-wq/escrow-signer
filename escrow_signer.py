#!/usr/bin/env python3
"""Escrow fund releaser — fail-closed.

Safety defaults (2026-12-20 wire fix):
- DRY_RUN defaults to TRUE; a broadcast requires DRY_RUN=false explicitly.
- Mainnet (chain 1) broadcast additionally requires I_ACKNOWLEDGE_MAINNET=true.
- The RPC-reported chain id must equal CHAIN_ID or nothing is sent.
- Release amount is explicit: RELEASE_AMOUNT_WEI, or RELEASE_ALL_BALANCE=true.
  The whole contract balance is never released implicitly.
- `--check` validates configuration only: no key use, no network.
- The private key is read from env at broadcast time only, never logged and
  never carried in the config object.
Owner/credit: Cory Miller, QuickPrompt Solutions.
"""
import argparse
import os
import re
import sys
from dataclasses import dataclass, field

ABI = [{"inputs": [{"name": "_recipient", "type": "address"},
                   {"name": "_amount", "type": "uint256"}],
        "name": "releaseFunds", "outputs": [],
        "stateMutability": "nonpayable", "type": "function"}]
_ADDRESS_RE = re.compile(r"^0x[0-9a-fA-F]{40}$")
REQUIRED = ("RPC_URL", "PRIVATE_KEY", "ESCROW_CONTRACT", "RECIPIENT")


_NO_DEFAULT = object()
_TRUTHY = ("1", "true", "yes")
_FALSY = ("0", "false", "no")


def parse_bool(value, default=_NO_DEFAULT):
    """Strict Boolean parsing, fail-closed.

    Only 1/true/yes and 0/false/no (case-insensitive) are accepted.
    A typo (e.g. DRY_RUN=flase), empty string, numeric 1/0, or any
    other value raises ValueError instead of silently becoming False
    and disabling a safeguard. The offending value is never echoed.
    A missing value (None) returns ``default`` if one was supplied,
    otherwise it raises.
    """
    if isinstance(value, bool):
        return value
    if value is None:
        if default is _NO_DEFAULT:
            raise ValueError("Invalid Boolean environment value")
        return default
    if not isinstance(value, str):
        raise ValueError("Invalid Boolean environment value")
    normalized = value.strip().lower()
    if normalized in _TRUTHY:
        return True
    if normalized in _FALSY:
        return False
    raise ValueError("Invalid Boolean environment value")


def _flag(env, name, default, errors):
    """Parse one env flag strictly; on error keep the safe default."""
    try:
        return parse_bool(env.get(name), default=default)
    except ValueError:
        errors.append(f"{name} must be a boolean (1/true/yes/0/false/no)")
        return default


@dataclass
class Config:
    rpc_url: str = ""
    escrow_contract: str = ""
    recipient: str = ""
    chain_id: int = 1
    gas_limit: int = 200000
    gas_price_gwei: int = 7
    dry_run: bool = True
    acknowledge_mainnet: bool = False
    release_amount_wei: int = None
    release_all_balance: bool = False
    missing: list = field(default_factory=list)
    errors: list = field(default_factory=list)

    @property
    def ok(self):
        return not self.missing and not self.errors


def load_config(env=None):
    env = os.environ if env is None else env
    flag_errors = []
    cfg = Config(
        rpc_url=env.get("RPC_URL", ""),
        escrow_contract=env.get("ESCROW_CONTRACT", ""),
        recipient=env.get("RECIPIENT", ""),
        dry_run=_flag(env, "DRY_RUN", True, flag_errors),
        acknowledge_mainnet=_flag(env, "I_ACKNOWLEDGE_MAINNET", False,
                                  flag_errors),
        release_all_balance=_flag(env, "RELEASE_ALL_BALANCE", False,
                                  flag_errors),
    )
    cfg.errors.extend(flag_errors)
    cfg.missing = [name for name in REQUIRED if not env.get(name)]
    for name, attr in (("CHAIN_ID", "chain_id"), ("GAS_LIMIT", "gas_limit"),
                       ("GAS_PRICE_GWEI", "gas_price_gwei")):
        raw = env.get(name)
        if raw:
            try:
                setattr(cfg, attr, int(raw))
            except ValueError:
                cfg.errors.append(f"{name} must be an integer")
    raw_amount = env.get("RELEASE_AMOUNT_WEI")
    if raw_amount:
        try:
            cfg.release_amount_wei = int(raw_amount)
            if cfg.release_amount_wei <= 0:
                cfg.errors.append("RELEASE_AMOUNT_WEI must be > 0")
        except ValueError:
            cfg.errors.append("RELEASE_AMOUNT_WEI must be an integer (wei)")
    for name, value in (("ESCROW_CONTRACT", cfg.escrow_contract),
                        ("RECIPIENT", cfg.recipient)):
        if value and not _ADDRESS_RE.match(value):
            cfg.errors.append(f"{name} is not a 0x-prefixed 20-byte address")
    if cfg.release_amount_wei is None and not cfg.release_all_balance:
        cfg.errors.append("release amount not explicit: set "
                          "RELEASE_AMOUNT_WEI or RELEASE_ALL_BALANCE=true")
    if not cfg.dry_run and cfg.chain_id == 1 and not cfg.acknowledge_mainnet:
        cfg.errors.append("mainnet broadcast blocked: set "
                          "I_ACKNOWLEDGE_MAINNET=true")
    return cfg


def resolve_amount(cfg, balance_wei):
    """Explicit amount, bounded by the actual contract balance."""
    amount = balance_wei if cfg.release_all_balance else cfg.release_amount_wei
    if amount is None or amount <= 0:
        raise ValueError("release amount must be > 0 wei")
    if amount > balance_wei:
        raise ValueError(f"release amount {amount} wei exceeds contract "
                         f"balance {balance_wei} wei")
    return amount


def notify(env, msg):
    """Best-effort Slack/Telegram alert; failures are reported, not hidden."""
    import requests  # lazy: --check / tests need no network stack
    sent = []
    webhook = env.get("SLACK_WEBHOOK_URL")
    if webhook:
        try:
            requests.post(webhook, json={"text": msg}, timeout=10)
            sent.append("slack")
        except Exception as exc:  # noqa: BLE001
            print(f"notify slack failed: {type(exc).__name__}", file=sys.stderr)
    token, chat = env.get("TELEGRAM_BOT_TOKEN"), env.get("TELEGRAM_CHAT_ID")
    if token and chat:
        try:
            requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                          data={"chat_id": chat, "text": msg,
                                "disable_web_page_preview": True}, timeout=10)
            sent.append("telegram")
        except Exception as exc:  # noqa: BLE001
            print(f"notify telegram failed: {type(exc).__name__}",
                  file=sys.stderr)
    return sent


def main(argv=None, env=None):
    env = os.environ if env is None else env
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true",
                        help="validate config only (no key use, no network)")
    args = parser.parse_args(argv)
    cfg = load_config(env)
    if args.check:
        print(f"dry_run={cfg.dry_run} chain_id={cfg.chain_id} "
              f"release_all_balance={cfg.release_all_balance} "
              f"release_amount_wei={cfg.release_amount_wei}")
        if cfg.missing:
            print("missing env names:", ", ".join(cfg.missing))
        for err in cfg.errors:
            print("config error:", err)
        print("CHECK OK" if cfg.ok else "CHECK FAILED")
        return 0 if cfg.ok else 1
    if not cfg.ok:
        if cfg.missing:
            print("Missing required env vars:", cfg.missing)
        for err in cfg.errors:
            print("config error:", err)
        return 1
    from web3 import Web3  # lazy: config/tests run without web3
    w3 = Web3(Web3.HTTPProvider(cfg.rpc_url, request_kwargs={"timeout": 60}))
    if not w3.is_connected():
        notify(env, "Escrow signer: failed to connect to RPC")
        print("Failed to connect to RPC")
        return 1
    rpc_chain_id = w3.eth.chain_id
    if rpc_chain_id != cfg.chain_id:
        print(f"CHAIN ID MISMATCH: RPC reports {rpc_chain_id}, "
              f"CHAIN_ID={cfg.chain_id}; nothing sent")
        notify(env, "Escrow signer blocked: chain id mismatch")
        return 1
    contract_addr = Web3.to_checksum_address(cfg.escrow_contract)
    recipient = Web3.to_checksum_address(cfg.recipient)
    balance = w3.eth.get_balance(contract_addr)
    try:
        amount = resolve_amount(cfg, balance)
    except ValueError as exc:
        print(str(exc))
        return 1
    print(f"Release plan: {amount} wei ({w3.from_wei(amount, 'ether')} ETH) "
          f"from {contract_addr} to {recipient} on chain {cfg.chain_id}")
    if cfg.dry_run:
        notify(env, f"DRY RUN: would release {amount} wei to {recipient}")
        print("DRY RUN — no transaction sent")
        return 0
    from eth_account import Account
    from tenacity import retry, stop_after_attempt, wait_exponential
    pk = env["PRIVATE_KEY"]
    pk = pk if pk.startswith("0x") else "0x" + pk
    account = Account.from_key(pk)
    contract = w3.eth.contract(address=contract_addr, abi=ABI)
    tx = contract.functions.releaseFunds(recipient, amount).build_transaction({
        "chainId": cfg.chain_id,
        "nonce": w3.eth.get_transaction_count(account.address),
        "gas": cfg.gas_limit,
        "gasPrice": w3.to_wei(cfg.gas_price_gwei, "gwei"),
    })
    signed = w3.eth.account.sign_transaction(tx, pk)
    raw = getattr(signed, "raw_transaction", None) or signed.rawTransaction

    @retry(stop=stop_after_attempt(5),
           wait=wait_exponential(multiplier=2, max=60))
    def send():
        tx_hash = w3.eth.send_raw_transaction(raw)
        return w3.eth.wait_for_transaction_receipt(tx_hash, timeout=300)

    receipt = send()
    tx_hash = receipt.transactionHash.hex()
    url = (f"https://etherscan.io/tx/{tx_hash}" if cfg.chain_id == 1
           else f"tx {tx_hash} (chain {cfg.chain_id})")
    if receipt.status == 1:
        notify(env, f"ESCROW RELEASED\n{amount} wei -> {recipient}\n{url}")
        print("SUCCESS")
    else:
        notify(env, f"ESCROW RELEASE REVERTED\n{url}")
        print("REVERTED")
    print(url)
    return 0 if receipt.status == 1 else 1


# Fail closed at import: an invalid Boolean env value stops execution
# before main() or any transaction build. Missing flags use safe defaults
# (DRY_RUN=True, I_ACKNOWLEDGE_MAINNET=False, RELEASE_ALL_BALANCE=False).
for _name, _default in (("DRY_RUN", True), ("I_ACKNOWLEDGE_MAINNET", False),
                        ("RELEASE_ALL_BALANCE", False)):
    parse_bool(os.environ.get(_name), default=_default)
del _name, _default


if __name__ == "__main__":
    sys.exit(main())
