import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from qbot import cli, config, hardware, models
from qbot.hardware import GIB, Hardware


def hw(gib, cores=8):
    return Hardware(None if gib is None else int(gib * GIB), None, cores)


class TierTests(unittest.TestCase):
    def test_low_ram_uses_rules(self):
        t = hardware.pick_tier(hw(4))
        self.assertFalse(t.use_model)
        self.assertIn("below", t.reason)

    def test_8gb_uses_model_short_ctx(self):
        t = hardware.pick_tier(hw(7.7))
        self.assertTrue(t.use_model)
        self.assertEqual(t.n_ctx, 4096)

    def test_16gb_uses_long_ctx(self):
        self.assertEqual(hardware.pick_tier(hw(16)).n_ctx, 8192)

    def test_unknown_ram_still_tries(self):
        self.assertTrue(hardware.pick_tier(hw(None)).use_model)

    def test_threshold_configurable(self):
        self.assertFalse(hardware.pick_tier(hw(7.7), min_ram_gib=8).use_model)

    def test_threads(self):
        self.assertEqual(hardware.default_threads(hw(8, 8)), 7)
        self.assertEqual(hardware.default_threads(hw(8, 2)), 2)

    def test_detect_runs(self):
        h = hardware.detect()
        self.assertGreaterEqual(h.logical_cores, 1)


class PlanTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.models = Path(self.tmp.name)
        patcher = mock.patch.object(cli, "models_dir", return_value=self.models)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)

    def test_low_ram_message(self):
        (self.models / "m.gguf").write_bytes(b"GGUF")
        path, _, msg = cli.plan_model(config.Settings(), hw(4))
        self.assertIsNone(path)
        self.assertIn("rule-based PyBot only", msg)

    def test_forced_model_mode_ignores_ram(self):
        (self.models / "m.gguf").write_bytes(b"GGUF")
        s = config.Settings()
        s.model.mode = "model"
        path, _, _ = cli.plan_model(s, hw(4))
        self.assertEqual(path.name, "m.gguf")

    def test_missing_model_message(self):
        path, _, msg = cli.plan_model(config.Settings(), hw(16))
        self.assertIsNone(path)
        self.assertIn("--get-model", msg)

    def test_rules_mode(self):
        s = config.Settings()
        s.model.mode = "rules"
        self.assertIsNone(cli.plan_model(s, hw(64))[0])


class ModelDiscoveryTests(unittest.TestCase):
    def test_largest_wins_and_partials_ignored(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / models.DEFAULT_MODEL.filename).write_bytes(b"x" * 10)
            (d / "big-q8_0.gguf").write_bytes(b"x" * 20)
            (d / "huge.gguf.part").write_bytes(b"x" * 99)
            (d / "split-00002-of-00002.gguf").write_bytes(b"x" * 98)
            (d / ".hidden.gguf").write_bytes(b"x" * 97)
            self.assertEqual(models.find_in_folder(d).name, "big-q8_0.gguf")

    def test_configured_path_missing(self):
        path, note = models.resolve("/nope/model.gguf", Path("/tmp"))
        self.assertIsNone(path)
        self.assertIn("not found", note)

    def test_pinned_default(self):
        m = models.DEFAULT_MODEL
        self.assertEqual(m.filename, "qwen2.5-coder-7b-instruct-q4_k_m.gguf")
        self.assertEqual(m.size, 4_683_073_536)
        self.assertEqual(len(m.sha256), 64)
        self.assertIn("/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF/resolve/13fb94bf", m.url)

    def test_download_verifies_hash(self):
        import hashlib
        import io
        payload = b"hello model"
        good = models.ModelFile("t.gguf", "http://x/t.gguf", hashlib.sha256(payload).hexdigest(),
                                len(payload), "Apache-2.0", "")
        bad = models.ModelFile("t.gguf", "http://x/t.gguf", "0" * 64, len(payload), "", "")

        class Resp(io.BytesIO):
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(RuntimeError):
                models.download_default(Path(d), bad, out=io.StringIO(),
                                        opener=lambda *a, **k: Resp(payload))
            self.assertFalse(any(Path(d).iterdir()))
            p = models.download_default(Path(d), good, out=io.StringIO(),
                                        opener=lambda *a, **k: Resp(payload))
            self.assertEqual(p.read_bytes(), payload)


class ConfigTests(unittest.TestCase):
    def write(self, text):
        fh = tempfile.NamedTemporaryFile("w", suffix=".toml", delete=False)
        fh.write(text)
        fh.close()
        self.addCleanup(os.unlink, fh.name)
        return fh.name

    def test_defaults(self):
        with mock.patch.object(config, "default_config_path", return_value=Path("/nonexistent")), \
                mock.patch("qbot.config.resolve", lambda p: Path("/definitely/missing")):
            s = config.load()
        self.assertEqual((s.node.rpc_host, s.node.rpc_port), ("127.0.0.1", 51213))
        self.assertEqual(s.model.gpu_layers, 0)
        self.assertTrue(s.tools.readonly)

    def test_stock_file_loads(self):
        root = Path(__file__).resolve().parent.parent
        s = config.load(str(root / "qbot.toml"))
        self.assertEqual((s.model.mode, s.web.port, s.model.gpu_layers), ("auto", 51280, 0))

    def test_values_and_errors(self):
        s = config.load(self.write('[model]\nthreads = 4\ngpu_layers = -1\n[wallet]\npath = "w.q5w"\n'))
        self.assertEqual((s.model.threads, s.model.gpu_layers), (4, -1))
        self.assertTrue(Path(s.wallet.path).is_absolute() and s.wallet.path.endswith("w.q5w"))
        for bad in ('[model]\nthreads = "x"\n', '[nope]\na = 1\n', '[node]\nfoo = 1\n',
                    '[node]\nrpc_host = "192.168.1.5"\n', '[tools]\nreadonly = false\n',
                    '[model]\nmode = "turbo"\n'):
            with self.assertRaises(config.ConfigError, msg=bad):
                config.load(self.write(bad))

    def test_rpcport_from_q512_conf(self):
        conf = self.write("# c\nport=51212\nrpcport=52000\n")
        s = config.load(self.write('[node]\nconf = "%s"\n' % conf.replace("\\", "/")))
        self.assertEqual(s.node.rpc_port, 52000)
        s = config.load(self.write('[node]\nrpc_port = 51999\nconf = "%s"\n' % conf.replace("\\", "/")))
        self.assertEqual(s.node.rpc_port, 51999)
        s = config.load(self.write('[node]\nconf = "%s"\n' % conf.replace("\\", "/")))
        self.assertEqual(s.node.rpc_port, 52000)


if __name__ == "__main__":
    unittest.main()


class PathAndErrorTests(unittest.TestCase):
    def write(self, text):
        fh = tempfile.NamedTemporaryFile("w", suffix=".toml", delete=False)
        fh.write(text)
        fh.close()
        self.addCleanup(os.unlink, fh.name)
        return fh.name

    def test_backslash_path_is_accepted(self):
        # As Notepad would save it: backslashes inside double quotes.
        path = self.write('[wallet]\npath = "C:\\Users\\Owner\\Downloads\\my.q5w"\nnetwork = "mainnet"\n')
        s = config.load(path)
        self.assertIn("my.q5w", s.wallet.path.replace("\\", "/"))
        self.assertEqual(s.wallet.network, "mainnet")

    def test_single_quoted_backslash_path(self):
        path = self.write("[wallet]\npath = 'C:\\Users\\Owner\\my.q5w'\n")
        s = config.load(path)
        self.assertTrue(s.wallet.path.replace("\\", "/").endswith("my.q5w"))

    def test_missing_closing_quote_explains_the_line(self):
        path = self.write(
            '[wallet]\n'
            'path = "C:/Users/Owner/Downloads/q512-win64-9d14d23/q512-win64-9d14d23/my.q5w\n'
            'network = "mainnet"\n')
        with self.assertRaises(config.ConfigError) as cm:
            config.load(path)
        msg = str(cm.exception)
        self.assertIn("closing quote", msg.lower())
        self.assertIn(path, msg)
        self.assertIn("network = \"mainnet\"", msg)
        self.assertIn("C:/Users/Owner", msg)

    def test_stray_quote_explains_expected_equals(self):
        path = self.write(
            '[wallet]\npath = "C:/tmp/my.q5w"\n"network = "mainnet"\n')
        with self.assertRaises(config.ConfigError) as cm:
            config.load(path)
        msg = str(cm.exception).lower()
        self.assertIn("leftover quote", msg)
        self.assertIn("own line", msg)

    def test_cli_config_error_path_returns_2(self):
        path = self.write('[wallet]\npath = "C:/tmp/my.q5w\nnetwork = "mainnet"\n')
        rc = cli.main(["--config", path, "--check"])
        self.assertEqual(rc, 2)

    def test_profile_overlays_without_dropping_wallet(self):
        root = Path(__file__).resolve().parent.parent
        path = self.write('[wallet]\naddress = "q51abc"\n')
        s = config.load(path)
        config.apply_profile(s, "lowram")
        self.assertEqual(s.wallet.address, "q51abc")
        self.assertTrue(s.model.path.endswith("qwen2.5-1.5b-instruct-q4_k_m.gguf"))
        self.assertEqual(s.model.min_ram_gb, 3.0)
        # default q512 folder path shouldn't be required for this
        self.assertTrue(any("profile" in n for n in s.notes) or "profile" in s.source)

    def test_lookup_extra_models(self):
        low = models.lookup_model("lowram")
        big = models.lookup_model("bigbox")
        self.assertEqual(low.size, 1_117_320_736)
        self.assertEqual(low.sha256, "6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e")
        self.assertEqual(big.size, 8_098_525_184)
        self.assertEqual(big.sha256, "b36a4e1c3ddf2ba6fd5501b926128e5fc6430881caaff07e9629bd18f06f685f")
        with self.assertRaises(ValueError):
            models.lookup_model("nope")


class WalletDiscoverTests(unittest.TestCase):
    def test_nested_win64_layout(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            qbot = d / "QBot-0.1.1-windows-x86_64" / "QBot"
            node = d / "q512-win64-9d14d23" / "q512-win64-9d14d23"
            qbot.mkdir(parents=True)
            node.mkdir(parents=True)
            wallet = node / "my.q5w"
            wallet.write_bytes(b"x")
            (node / "q512.conf").write_text("rpcport=51213\n")
            found = config.discover_wallet(qbot)
            self.assertEqual(found, wallet.resolve())
            folders = config.discover_q512_dirs(qbot)
            self.assertIn(node.resolve(), folders)

    def test_sibling_win64_and_q512_folder(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            qbot = d / "QBot"
            sib = d / "q512-win64-9d14d23"
            classic = d / "Q512"
            qbot.mkdir()
            sib.mkdir()
            classic.mkdir()
            (sib / "my.q5w").write_bytes(b"x")
            (classic / "my.q5w").write_bytes(b"x")
            (classic / "q512.conf").write_text("rpcport=52000\n")
            # Classic ../Q512 is a match; so is the win64 sibling.
            folders = config.discover_q512_dirs(qbot)
            self.assertIn((classic).resolve(), folders)
            self.assertIn((sib).resolve(), folders)
            # Prefer the folder that also has q512.conf when picking a wallet.
            found = config.discover_wallet(qbot, classic)
            self.assertEqual(found, (classic / "my.q5w").resolve())

    def test_linux64_sibling(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            qbot = d / "QBot"
            node = d / "q512-linux64-9d14d23"
            qbot.mkdir()
            node.mkdir()
            (node / "my.q5w").write_bytes(b"x")
            self.assertEqual(config.discover_wallet(qbot), (node / "my.q5w").resolve())
