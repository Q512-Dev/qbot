"""The local language model: load a GGUF with llama.cpp and stream replies."""
from __future__ import annotations

import sys
import threading
import time
from pathlib import Path
from typing import Callable

from .models import read_context_length

MIN_CTX = 1024


def log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def gpu_offload_supported() -> bool:
    """True if the installed llama-cpp-python was built with CUDA, Vulkan, Metal, etc."""
    try:
        import llama_cpp
        return bool(llama_cpp.llama_supports_gpu_offload())
    except Exception:  # noqa: BLE001
        return False


class ModelError(RuntimeError):
    pass


class LocalModel:
    def __init__(self, llm, path: Path, n_ctx: int, model_max_ctx: int | None,
                 threads: int, gpu_layers: int):
        self.llm, self.path, self.n_ctx = llm, path, n_ctx
        self.model_max_ctx, self.threads, self.gpu_layers = model_max_ctx, threads, gpu_layers

    @classmethod
    def load(cls, path: Path, n_ctx: int, threads: int, gpu_layers: int = 0,
             verbose: bool = False) -> "LocalModel":
        """Load ``path``. ``n_ctx`` is capped at the model's trained maximum."""
        try:
            from llama_cpp import Llama
        except Exception as exc:  # noqa: BLE001
            raise ModelError("llama-cpp-python is not installed or failed to import: %s" % exc)
        model_max = read_context_length(path)
        if model_max:
            n_ctx = min(n_ctx, model_max)
        n_ctx = max(MIN_CTX, n_ctx)
        if gpu_layers and not gpu_offload_supported():
            log("GPU offload requested, but this llama-cpp-python build is CPU-only; using CPU.")
            gpu_layers = 0

        def make(layers: int):
            return Llama(model_path=str(path), n_ctx=n_ctx, n_threads=threads,
                         n_gpu_layers=layers, n_batch=512, verbose=verbose)
        try:
            llm = make(gpu_layers)
        except Exception as exc:  # noqa: BLE001
            if not gpu_layers:
                raise ModelError("failed to load %s: %s" % (path.name, exc)) from exc
            log("Loading with %d GPU layers failed (%s); retrying on CPU." % (gpu_layers, exc))
            gpu_layers = 0
            try:
                llm = make(0)
            except Exception as exc2:  # noqa: BLE001
                raise ModelError("failed to load %s: %s" % (path.name, exc2)) from exc2
        return cls(llm, path, n_ctx, model_max, threads, gpu_layers)

    def count_tokens(self, text: str) -> int:
        if not text:
            return 0
        try:
            return len(self.llm.tokenize(text.encode("utf-8"), add_bos=False, special=True))
        except Exception:  # noqa: BLE001
            return max(1, len(text) // 3)

    def count_messages(self, messages: list[dict]) -> int:
        return 8 + sum(8 + self.count_tokens(m.get("content") or "") for m in messages)

    def complete(self, messages: list[dict], max_tokens: int, temperature: float,
                 timeout: float, on_text: Callable[[str], None] | None = None) -> tuple[str, str | None]:
        """Stream one completion. Returns (text, finish_reason).

        ``timeout`` limits the wait for the first token and any stall
        between tokens; a reply that keeps streaming is not cut short.
        """
        state = {"text": "", "error": None, "done": False, "started": False,
                 "last": time.perf_counter(), "finish": None}

        def run():
            try:
                for chunk in self.llm.create_chat_completion(
                        messages=messages, max_tokens=max_tokens, temperature=temperature,
                        stream=True):
                    choice = (chunk.get("choices") or [{}])[0]
                    piece = (choice.get("delta") or {}).get("content") or ""
                    if choice.get("finish_reason"):
                        state["finish"] = choice["finish_reason"]
                    if piece:
                        state["started"] = True
                        state["last"] = time.perf_counter()
                        state["text"] += piece
                        if on_text:
                            on_text(piece)
            except Exception as exc:  # noqa: BLE001
                state["error"] = exc
            finally:
                state["done"] = True

        worker = threading.Thread(target=run, daemon=True)
        begin = time.perf_counter()
        worker.start()
        while not state["done"]:
            worker.join(0.1)
            now = time.perf_counter()
            if not state["started"] and now - begin > timeout:
                raise ModelError("no reply after %.0f s" % timeout)
            if state["started"] and now - state["last"] > timeout:
                state["finish"] = "stalled"
                break
        if state["error"] is not None:
            raise ModelError(str(state["error"]))
        if not state["text"].strip():
            raise ModelError("the model returned an empty reply")
        return state["text"], state["finish"]
