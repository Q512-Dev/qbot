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
