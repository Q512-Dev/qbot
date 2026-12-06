"""GPU option: passed through to llama.cpp, with a clean CPU fallback."""
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from qbot import engine


def fake_llama_module(gpu_supported, fail_with_gpu):
    calls = []

    class Llama:
        def __init__(self, **kw):
            calls.append(kw["n_gpu_layers"])
            if kw["n_gpu_layers"] and fail_with_gpu:
                raise RuntimeError("no CUDA device")

    mod = types.SimpleNamespace(Llama=Llama, llama_supports_gpu_offload=lambda: gpu_supported)
    return mod, calls


class GpuTests(unittest.TestCase):
    def setUp(self):
        fh = tempfile.NamedTemporaryFile(suffix=".gguf", delete=False)
        fh.write(b"not really gguf")
        fh.close()
        self.path = Path(fh.name)
        self.addCleanup(self.path.unlink)

    def load(self, mod, layers):
        with mock.patch.dict(sys.modules, {"llama_cpp": mod}):
            return engine.LocalModel.load(self.path, 4096, 4, layers)

    def test_cpu_default(self):
        mod, calls = fake_llama_module(True, False)
        self.assertEqual(self.load(mod, 0).gpu_layers, 0)
        self.assertEqual(calls, [0])

    def test_gpu_layers_passed_through(self):
        mod, calls = fake_llama_module(True, False)
        self.assertEqual(self.load(mod, -1).gpu_layers, -1)
        self.assertEqual(calls, [-1])

    def test_cpu_only_build_ignores_gpu_flag(self):
        mod, calls = fake_llama_module(False, False)
        self.assertEqual(self.load(mod, 20).gpu_layers, 0)
        self.assertEqual(calls, [0])

    def test_gpu_load_failure_retries_on_cpu(self):
        mod, calls = fake_llama_module(True, True)
        self.assertEqual(self.load(mod, -1).gpu_layers, 0)
        self.assertEqual(calls, [-1, 0])

    def test_missing_llama_cpp(self):
        with mock.patch.dict(sys.modules, {"llama_cpp": None}):
            with self.assertRaises(engine.ModelError):
                engine.LocalModel.load(self.path, 4096, 4, 0)


if __name__ == "__main__":
    unittest.main()
