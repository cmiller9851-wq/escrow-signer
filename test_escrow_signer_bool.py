"""Strict Boolean parsing tests for escrow_signer (fail-closed).

Owner/credit: Cory Miller, QuickPrompt Solutions.
"""
import unittest

import escrow_signer
from escrow_signer import load_config, main, parse_bool

BASE_ENV = {
    "RPC_URL": "https://example.invalid",
    "PRIVATE_KEY": "not-a-real-key",
    "ESCROW_CONTRACT": "0x" + "1" * 40,
    "RECIPIENT": "0x" + "2" * 40,
    "RELEASE_AMOUNT_WEI": "1",
}


class ParseBoolTests(unittest.TestCase):
    def test_boolean_values_pass_through(self):
        self.assertIs(parse_bool(True), True)
        self.assertIs(parse_bool(False), False)

    def test_truthy_strings_are_explicit_and_case_insensitive(self):
        for value in ("1", "true", "TRUE", " True ", "yes", "YES"):
            self.assertIs(parse_bool(value), True, value)

    def test_falsy_strings_are_explicit_and_case_insensitive(self):
        for value in ("0", "false", "FALSE", " False ", "no", "NO"):
            self.assertIs(parse_bool(value), False, value)

    def test_none_and_non_string_values_raise(self):
        for value in (None, 1, 0, 1.0, [], {}):
            with self.assertRaises(ValueError, msg=repr(value)):
                parse_bool(value)

    def test_typos_empty_and_whitespace_raise_without_echoing_value(self):
        for value in ("flase", "treu", "", "   ", "on", "off", "2", "-1"):
            with self.assertRaises(ValueError, msg=repr(value)) as ctx:
                parse_bool(value)
            if len(value.strip()) > 3:
                self.assertNotIn(value.strip(), str(ctx.exception))


class EnvironmentGateTests(unittest.TestCase):
    def test_all_three_flags_use_strict_parser_with_safe_defaults(self):
        cfg = load_config(dict(BASE_ENV))
        self.assertIs(cfg.dry_run, True)
        self.assertIs(cfg.acknowledge_mainnet, False)
        self.assertIs(cfg.release_all_balance, False)
        self.assertTrue(cfg.ok, cfg.errors)
        for name in ("DRY_RUN", "I_ACKNOWLEDGE_MAINNET",
                     "RELEASE_ALL_BALANCE"):
            env = dict(BASE_ENV, **{name: "flase"})
            cfg = load_config(env)
            self.assertFalse(cfg.ok, name)
            self.assertTrue(any(name in e for e in cfg.errors), cfg.errors)
            # Safe defaults retained: never silently live/all-balance.
            self.assertIs(cfg.dry_run, True)
            self.assertIs(cfg.acknowledge_mainnet, False)
            self.assertIs(cfg.release_all_balance, False)

    def test_live_disabled_guard_returns_before_transaction_build(self):
        # Invalid DRY_RUN must stop main() with an error before any
        # network/key/transaction path (web3 is never imported here).
        env = dict(BASE_ENV, DRY_RUN="flase")
        self.assertEqual(main([], env=env), 1)
        self.assertNotIn("web3", dir(escrow_signer))


if __name__ == "__main__":
    unittest.main()
