"""The real rule-based PyBot answers when no model is loaded (slow: loads ~640k lines)."""
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class RuleFallbackTests(unittest.TestCase):
    def test_rules_only_cli(self):
        r = subprocess.run([sys.executable, "-m", "qbot", "--rules-only", "-v",
                            "--rpc-port", "1", "-p", "what is the capital of france"],
                           cwd=ROOT, capture_output=True, text=True, timeout=300)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Paris", r.stdout)
        self.assertIn("[rules |", r.stderr)

    def test_missing_model_falls_back(self):
        r = subprocess.run([sys.executable, "-m", "qbot", "--model", "/nope.gguf",
                            "--rpc-port", "1", "-p", "hello"],
                           cwd=ROOT, capture_output=True, text=True, timeout=300)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("rule-based PyBot", r.stderr)
        self.assertTrue(r.stdout.strip())


if __name__ == "__main__":
    unittest.main()
