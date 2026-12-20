import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
import pytest
from escrow_signer import load_config, main, resolve_amount

ADDR = "0x" + "11" * 20
BASE = {"RPC_URL": "http://127.0.0.1:8545", "PRIVATE_KEY": "test-only",
        "ESCROW_CONTRACT": ADDR, "RECIPIENT": ADDR,
        "RELEASE_AMOUNT_WEI": "1000"}

def test_dry_run_is_default():
    assert load_config({}).dry_run is True
    assert load_config(BASE).dry_run is True

def test_check_no_env_lists_missing_names_only(capsys):
    assert main(["--check"], env={}) == 1
    out = capsys.readouterr().out
    assert "dry_run=True" in out and "PRIVATE_KEY" in out

def test_mainnet_broadcast_needs_acknowledgement():
    env = dict(BASE, DRY_RUN="false", CHAIN_ID="1")
    assert not load_config(env).ok
    env["I_ACKNOWLEDGE_MAINNET"] = "true"
    assert load_config(env).ok

def test_amount_must_be_explicit_and_bounded():
    env = {k: v for k, v in BASE.items() if k != "RELEASE_AMOUNT_WEI"}
    assert not load_config(env).ok
    cfg = load_config(BASE)
    assert resolve_amount(cfg, 5000) == 1000
    with pytest.raises(ValueError):
        resolve_amount(cfg, 500)
    all_cfg = load_config(dict(env, RELEASE_ALL_BALANCE="true"))
    assert resolve_amount(all_cfg, 5000) == 5000

def test_key_not_carried_in_config_and_bad_address_rejected():
    cfg = load_config(BASE)
    assert "test-only" not in repr(cfg)
    bad = load_config(dict(BASE, RECIPIENT="not-an-address"))
    assert not bad.ok
