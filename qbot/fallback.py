"""Rule-based fallback: huggingface/pybot, loaded only when it is needed."""
from __future__ import annotations

import sys

from .paths import app_dir


class RuleBot:
    def __init__(self):
        self._pybot = None
        self._runtime = None
        self.memory: dict = {}

    def _load(self):
        if self._runtime is None:
            try:
                import pybot  # type: ignore
            except ModuleNotFoundError:
                sys.path.insert(0, str(app_dir()))
                import pybot  # type: ignore
            self._pybot = pybot
            self._runtime = pybot.load_bot()
        return self._pybot, self._runtime

    def warm_up(self) -> None:
        self._load()

    def reply(self, text: str) -> str:
        pybot, runtime = self._load()
        answer, _module, _secs = pybot.answer(runtime, text, self.memory)
        return answer

    def reset(self) -> None:
        self.memory = {}
