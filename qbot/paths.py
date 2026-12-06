"""Where QBot keeps things. Everything lives inside the QBot folder.

Layout (the folder holding the QBot executable, or the repo root from source):

    QBot/
      QBot(.exe)       the launcher
      qbot.toml        settings
      models/          GGUF models (get-model saves here)
      tools/           HTML tools served at http://127.0.0.1:<port>/tools/
      prompts/         starter prompts
      logs/            qbot.log

Nothing is written to AppData, the home folder or the registry. Relative
paths in qbot.toml are relative to this folder.
"""
from __future__ import annotations

import sys
from pathlib import Path


def app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def resolve(path: str) -> Path:
    """Resolve a config path: absolute stays, relative is relative to the QBot folder."""
    p = Path(path).expanduser()
    return p if p.is_absolute() else (app_dir() / p).resolve()


def models_dir() -> Path:
    return app_dir() / "models"


def tools_dir() -> Path:
    return app_dir() / "tools"


def prompts_dir() -> Path:
    return app_dir() / "prompts"


def logs_dir() -> Path:
    return app_dir() / "logs"


def profiles_dir() -> Path:
    return app_dir() / "profiles"


def default_config_path() -> Path:
    return app_dir() / "qbot.toml"
