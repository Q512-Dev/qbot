import tempfile
import unittest
from pathlib import Path

from qbot.tools import NodeRPC, Q512Tools, Tool, ToolRegistry
from qbot.tools.base import Access
from qbot.tools.rpc import BLOCKED_METHODS, MethodNotAllowed, NodeUnavailable
from qbot.tools.wallet_file import (WalletFileError, encode_address,
                                              read_public_info)
from tests.helpers import CHAIN, FakeNode, free_port, make_wallet

COIN = 100_000_000


def registry_for(port, wallet=""):
    q = Q512Tools(NodeRPC(port=port, timeout=3), wallet)
    reg = ToolRegistry()
    for t in q.tools():
        reg.register(t)
    return reg, q


class RpcClientTests(unittest.TestCase):
    def test_blocked_methods_never_sent(self):
        with FakeNode({}) as node:
            rpc = NodeRPC(port=node.port)
            for method in sorted(BLOCKED_METHODS) + ["stop", "dumpprivkey"]:
                with self.assertRaises(MethodNotAllowed):
                    rpc.call(method)
            self.assertEqual(node.requests, [])

    def test_refuses_remote_host(self):
        with self.assertRaises(ValueError):
            NodeRPC(host="10.0.0.5")
        NodeRPC(host="10.0.0.5", allow_remote=True)  # explicit override only

    def test_node_not_running_message(self):
        rpc = NodeRPC(port=free_port(), timeout=2)
        with self.assertRaises(NodeUnavailable) as ctx:
            rpc.call("version")
        self.assertIn("not running", str(ctx.exception))

    def test_node_error_passed_through(self):
        with FakeNode({"getblock": {"error": "invalid-hash"}}) as node:
            reg, _ = registry_for(node.port)
            out = reg.call("block_info", {"hash": "cd" * 32})
            self.assertFalse(out["ok"])
            self.assertIn("invalid-hash", out["error"])


class ToolTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.wallet = Path(self.tmp.name) / "my.q5w"
        self.pub = make_wallet(self.wallet)

    def tearDown(self):
        self.tmp.cleanup()

    def test_read_tools_only(self):
        reg, _ = registry_for(1)
        self.assertTrue(all(t.access is Access.READ for t in reg.available()))
        for name in ("send", "submitblock", "addnode", "getblocktemplate"):
            self.assertFalse(reg.call(name)["ok"])

    def test_status_and_mining(self):
        mining = {"result": {"blocks": 250, "nextheight": 251, "difficulty_bits": 1,
                             "mempooltransactions": 2, "chainwork": "ff"}}
        with FakeNode({"getblockchaininfo": CHAIN, "getmininginfo": mining}) as node:
            reg, _ = registry_for(node.port)
            st = reg.call("node_status")["result"]
            self.assertEqual(st["height"], 250)
            self.assertTrue(st["synced"])
            m = reg.call("mining_status")["result"]
            self.assertEqual(m["mempool_transactions"], 2)
            self.assertTrue(m["mining_ready"])

    def test_balance_math(self):
        commit = read_public_info(self.wallet).commitment_hex

        def unspent(req):
            self.assertEqual(req["ownershipcommitment"], commit)
            return {"result": {"height": 300, "outputs": [
                {"txid": "a" * 64, "vout": 0, "value": 25 * COIN, "confirmed": True, "spendable": True},
                {"txid": "b" * 64, "vout": 0, "value": 25 * COIN, "confirmed": True, "spendable": False},
                {"txid": "c" * 64, "vout": 1, "value": 150_000_000, "confirmed": False, "spendable": False},
            ]}}
        with FakeNode({"listwalletunspent": unspent}) as node:
            reg, _ = registry_for(node.port, str(self.wallet))
            r = reg.call("wallet_balance")["result"]
            self.assertEqual(r["spendable"], "25.00000000 Q512")
            self.assertEqual(r["immature_or_locked"], "25.00000000 Q512")
            self.assertEqual(r["unconfirmed"], "1.50000000 Q512")
            self.assertEqual(r["unspent_outputs"], 3)

    def test_recent_activity_batches_16(self):
        def scan(req):
            start = req["startheight"]
            self.assertEqual(req["maxblocks"], 16)
            return {"result": {"nextheight": start + 16, "transactions": [
                {"txid": "%064x" % start, "height": start, "coinbase": True, "hex": "00"}]}}
        with FakeNode({"getblockchaininfo": CHAIN, "scanwallettransactions": scan}) as node:
            reg, _ = registry_for(node.port, str(self.wallet))
            r = reg.call("wallet_recent_activity", {"blocks": 48})["result"]
            self.assertEqual((r["scanned_from"], r["scanned_to"]), (203, 250))
            self.assertEqual(r["transactions_found"], 3)
            self.assertNotIn("hex", r["latest"][0])

    def test_no_wallet_configured(self):
        reg, _ = registry_for(1)
        out = reg.call("wallet_balance")
        self.assertFalse(out["ok"])
        self.assertIn("[wallet] address", out["error"])

    def test_argument_validation(self):
        reg, _ = registry_for(1)
        self.assertIn("unknown argument", reg.call("node_status", {"x": 1})["error"])
        self.assertIn("must be integer",
                      reg.call("wallet_recent_activity", {"blocks": "ten"})["error"])
        self.assertIn("64 hex", reg.call("block_info", {"hash": "zz"})["error"])

    def test_secret_parameters_rejected(self):
        reg = ToolRegistry()
        with self.assertRaises(ValueError):
            reg.register(Tool("bad", "x", lambda password: 1, {"type": "object", "properties": {
                "password": {"type": "string"}}}))

    def test_write_tools_hidden_and_gated(self):
        ran = []
        reg = ToolRegistry(readonly=True)
        reg.register(Tool("fake_send", "x", lambda: ran.append(1), access=Access.WRITE))
        self.assertNotIn("fake_send", reg.names())
        self.assertFalse(reg.call("fake_send")["ok"])
        reg.readonly = False  # even when writable, the default confirmer says no
        self.assertIn("did not confirm", reg.call("fake_send")["error"])
        self.assertEqual(ran, [])

    def test_tool_crash_is_contained(self):
        reg = ToolRegistry()
        reg.register(Tool("boom", "x", lambda: 1 / 0))
        self.assertEqual(reg.call("boom"), {"ok": False, "error": "boom failed: ZeroDivisionError"})

    def test_result_size_cap(self):
        text = ToolRegistry.render({"ok": True, "result": "x" * 50_000})
        self.assertLess(len(text), 6100)


class WalletFileTests(unittest.TestCase):
    def test_known_address_vector(self):
        # From q512-wallet address on a v1.0.1 devtest wallet.
        commit = bytes.fromhex("8ebfc8034e64834cb03f80f8095d4f50699de46b6b77217688b63aae77775e8a")
        self.assertEqual(encode_address(commit),
                         "q51qyqsrr4leqp5ueyrfjcrlq8cp9w575rfnhjxk6mhy9mg3d364emhwh52ythakv")

    def test_rejects_non_wallet(self):
        with tempfile.NamedTemporaryFile(delete=False) as fh:
            fh.write(b"not a wallet")
        with self.assertRaises(WalletFileError):
            read_public_info(fh.name)
        Path(fh.name).unlink()
        with self.assertRaises(WalletFileError):
            read_public_info(fh.name)


if __name__ == "__main__":
    unittest.main()
