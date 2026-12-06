"""Live smoke test against a real q512d you started yourself.

Skipped unless Q512_LIVE_RPC_PORT is set. Use a private node in a temporary
data folder (scripts/live-smoke.sh does this with a devtest build), never a
public seed node. Set Q512_LIVE_WALLET to a wallet whose address received
coins on that chain to also check the balance path.
"""
import os
import subprocess
import sys
import unittest
from pathlib import Path

from qbot.tools import NodeRPC, Q512Tools, ToolRegistry

PORT = os.environ.get("Q512_LIVE_RPC_PORT")
WALLET = os.environ.get("Q512_LIVE_WALLET", "")
ROOT = Path(__file__).resolve().parents[2]


@unittest.skipUnless(PORT, "set Q512_LIVE_RPC_PORT to run against a local q512d")
class LiveNodeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.q512 = Q512Tools(NodeRPC(port=int(PORT)), WALLET)
        cls.reg = ToolRegistry()
        for t in cls.q512.tools():
            cls.reg.register(t)

    def test_read_tools(self):
        for name in ("node_status", "node_version", "peer_list", "mining_status", "block_info"):
            out = self.reg.call(name)
            self.assertTrue(out["ok"], (name, out))
        self.assertIsInstance(self.reg.call("node_status")["result"]["height"], int)

    def test_blocked_method_against_real_node(self):
        self.assertFalse(self.reg.call("submitblock")["ok"])

    @unittest.skipUnless(WALLET, "set Q512_LIVE_WALLET to check the balance")
    def test_wallet(self):
        bal = self.reg.call("wallet_balance")
        self.assertTrue(bal["ok"], bal)
        self.assertTrue(bal["result"]["address"].startswith("q51"))
        self.assertTrue(self.reg.call("wallet_recent_activity", {"blocks": 32})["ok"])

    def test_cli_check(self):
        cmd = [sys.executable, "-m", "qbot", "--check", "--rpc-port", PORT]
        if WALLET:
            cmd += ["--wallet", WALLET]
        r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Node 1.", r.stderr)


if __name__ == "__main__":
    unittest.main()
