"""Local HTML tool server, /save, /prompt, addresses and the Q512 folder."""
import http.client
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from qbot import cli, config, savefile
from qbot.tools import Tool, ToolRegistry
from qbot.tools.base import Access
from qbot.tools.q512 import estimate_hashrate
from qbot.tools.wallet_file import decode_address, encode_address
from qbot.web import ToolServer


def get(port, path, host=None, method="GET"):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    headers = {"Host": host} if host else {}
    conn.request(method, path, headers=headers)
    r = conn.getresponse()
    body = r.read()
    conn.close()
    return r.status, body, dict(r.getheaders())


class WebServerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.tools = root / "tools"
        self.tools.mkdir()
        (self.tools / "page.html").write_text("<p>hi</p>")
        (root / "secret.txt").write_text("nope")
        self.ran = []
        reg = ToolRegistry()
        reg.register(Tool("node_status", "s", lambda: {"height": 7}))
        reg.register(Tool("echo", "e", lambda n=1: {"n": n},
                          {"type": "object", "properties": {"n": {"type": "integer"}}}))
        reg.register(Tool("fake_send", "w", lambda: self.ran.append(1), access=Access.WRITE))
        self.srv = ToolServer(reg, self.tools, 0).start()
        self.addCleanup(self.srv.stop)
        self.addCleanup(self.tmp.cleanup)

    def test_api_read_tool(self):
        code, body, _ = get(self.srv.port, "/api/node_status")
        self.assertEqual((code, json.loads(body)), (200, {"ok": True, "result": {"height": 7}}))
        code, body, _ = get(self.srv.port, "/api/echo?n=5")
        self.assertEqual(json.loads(body)["result"], {"n": 5})

    def test_blocked_and_write_tools(self):
        for name in ("submitblock", "sendrawtransaction", "fake_send", "addnode"):
            code, body, _ = get(self.srv.port, "/api/" + name)
            self.assertEqual(code, 400)
            self.assertFalse(json.loads(body)["ok"])
        self.assertEqual(self.ran, [])

    def test_get_only(self):
        for method in ("POST", "PUT", "DELETE"):
            self.assertEqual(get(self.srv.port, "/api/node_status", method=method)[0], 405)

    def test_dns_rebinding_host_refused(self):
        self.assertEqual(get(self.srv.port, "/api/node_status", host="evil.example:80")[0], 403)
        self.assertEqual(get(self.srv.port, "/api/node_status", host="localhost:1")[0], 200)

    def test_static_and_traversal(self):
        code, body, headers = get(self.srv.port, "/tools/page.html")
        self.assertEqual((code, body), (200, b"<p>hi</p>"))
        self.assertNotIn("Access-Control-Allow-Origin", headers)
        for bad in ("/tools/../secret.txt", "/tools/%2e%2e/secret.txt", "/tools/..%2fsecret.txt",
                    "/secret.txt", "/tools/nope.html"):
            self.assertEqual(get(self.srv.port, bad)[0], 404, bad)

    def test_index_lists_pages(self):
        code, body, _ = get(self.srv.port, "/tools/")
        self.assertEqual(code, 200)
        self.assertIn(b"page.html", body)
        self.assertIn(b"--bg:#0f1419", body)
        self.assertIn(b"QBot tools", body)

    def test_binds_loopback_only(self):
        self.assertEqual(self.srv.httpd.server_address[0], "127.0.0.1")


class ShippedDashboardTests(unittest.TestCase):
    def test_dashboard_uses_only_existing_api(self):
        root = Path(__file__).resolve().parent.parent
        html = (root / "tools" / "Q512.html").read_text()
        import re
        used = set(re.findall(r'api\("([a-z_]+)"\)', html))
        self.assertEqual(used, {"node_status", "mining_status", "peer_list", "wallet_balance"})
        self.assertNotIn("<script src", html)


class SaveTests(unittest.TestCase):
    def test_save_largest_block(self):
        reply = "Here:\n```html\n<!doctype html><p>x</p>\n```\nand ```js\nshort\n```"
        with tempfile.TemporaryDirectory() as d:
            msg = savefile.save(reply, "a.html", Path(d))
            self.assertIn("Saved tools/a.html", msg)
            self.assertEqual((Path(d) / "a.html").read_text(), "<!doctype html><p>x</p>\n")
            self.assertIn("already exists", savefile.save(reply, "a.html", Path(d)))
            self.assertIn("Saved", savefile.save(reply, "a.html", Path(d), overwrite=True))

    def test_save_rejects_bad_names(self):
        with tempfile.TemporaryDirectory() as d:
            for bad in ("../x.html", "x.exe", "", "a/b.html", ".hidden.html", "C:\\x.html"):
                self.assertIn("simple file name", savefile.save("```\nx\n```", bad, Path(d)))
            self.assertIn("no code block", savefile.save("plain words", "ok.html", Path(d)))

    def test_cut_off_block_still_saved(self):
        self.assertEqual(savefile.extract_code("```html\n<html>\n<p>"), "<html>\n<p>\n")


class PromptTests(unittest.TestCase):
    def test_prompts_load(self):
        listing = cli.load_prompt("")[1]
        for name in ("build-q512-dashboard", "build-mining-earnings", "build-node-watcher",
                     "explain-latest-block"):
            self.assertIn(name, listing)
            text, _ = cli.load_prompt(name)
            self.assertNotIn("#", text[:1])
            self.assertNotIn("\n", text)
        self.assertIsNone(cli.load_prompt("../qbot")[0])


class AddressAndHashrateTests(unittest.TestCase):
    def test_round_trip(self):
        commit = bytes(range(32))
        for net in ("mainnet", "testnet", "regtest"):
            self.assertEqual(decode_address(encode_address(commit, net)), (net, commit))

    def test_bad_checksum(self):
        addr = encode_address(bytes(32))
        with self.assertRaises(ValueError):
            decode_address(addr[:-1] + ("q" if addr[-1] != "q" else "p"))

    def test_launch_difficulty_is_125khs(self):
        # LAUNCH_GENESIS_BITS 0x1e011e54: about 15M hashes per 120 s block.
        self.assertEqual(estimate_hashrate(0x1E011E54)["display"], "125.00 kH/s")
        self.assertIsNone(estimate_hashrate(None))


class Q512FolderTests(unittest.TestCase):
    def test_sibling_q512_folder(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "QBot").mkdir()
            q = root / "Q512"
            q.mkdir()
            (q / "q512.conf").write_text("rpcport=52999\n")
            (q / "my.q5w").write_bytes(b"x")
            with mock.patch("qbot.config.resolve", lambda p: (root / "QBot" / p).resolve()), \
                    mock.patch.object(config, "default_config_path", return_value=root / "none"):
                s = config.load()
            self.assertEqual(s.node.rpc_port, 52999)
            self.assertEqual(Path(s.wallet.path), (q / "my.q5w").resolve())

    def test_no_sibling_defaults(self):
        with mock.patch.object(config, "default_config_path", return_value=Path("/none")), \
                mock.patch("qbot.config.resolve", lambda p: Path("/definitely/missing")):
            s = config.load()
        self.assertEqual(s.node.rpc_port, 51213)
        self.assertEqual(s.wallet.path, "")

    def test_address_validation(self):
        s = config.Settings()
        s.wallet.address = "bc1qnotq512"
        s.node.rpc_port = 51213
        with self.assertRaises(config.ConfigError):
            config.validate(s)


if __name__ == "__main__":
    unittest.main()
