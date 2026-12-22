"""Import-time configuration gate tests for escrow_signer.

Owner/credit: Cory Miller, QuickPrompt Solutions.
"""
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))


def run_import(env_extra):
    env = {k: v for k, v in os.environ.items()
           if k not in ("DRY_RUN", "I_ACKNOWLEDGE_MAINNET",
                        "RELEASE_ALL_BALANCE")}
    env.update(env_extra)
    return subprocess.run(
        [sys.executable, "-c",
         "import escrow_signer; "
         "cfg = escrow_signer.load_config({}); "
         "print(cfg.dry_run, cfg.acknowledge_mainnet, "
         "cfg.release_all_balance)"],
        cwd=HERE, env=env, capture_output=True, text=True, timeout=30)


class SafeImportConfigurationTests(unittest.TestCase):
    def test_import_uses_safe_defaults_without_calling_main(self):
        result = run_import({})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("True False False", result.stdout)

    def test_invalid_boolean_configuration_fails_during_import(self):
        for name in ("DRY_RUN", "I_ACKNOWLEDGE_MAINNET",
                     "RELEASE_ALL_BALANCE"):
            result = run_import({name: "flase"})
            self.assertNotEqual(result.returncode, 0, name)
            self.assertIn("Invalid Boolean", result.stderr)


if __name__ == "__main__":
    unittest.main()
