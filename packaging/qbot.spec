# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec: QBot onedir build (CPU llama.cpp + PyBot fallback).

Run from the repository root:  pyinstaller packaging/qbot.spec
The model is not bundled; build scripts copy models/README.md, the Qwen
license and SHA256SUMS next to the executable, plus the get-model scripts.
"""
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = Path(SPECPATH).resolve().parent

hiddenimports = collect_submodules("bot") + collect_submodules("qbot")
datas, binaries = [], []
for pkg in ("llama_cpp", "jinja2", "diskcache", "numpy"):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h

a = Analysis(
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[str(ROOT / "packaging" / "hooks")],
    excludes=["tkinter", "test"],
    # PyBot finds its modules with pkgutil.iter_modules(), which needs real .py files.
    module_collection_mode={"bot": "pyz+py"},
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="QBot",
          console=True, upx=False, strip=False)
coll = COLLECT(exe, a.binaries, a.datas, upx=False, strip=False, name="QBot")
