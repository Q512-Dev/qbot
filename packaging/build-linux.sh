#!/bin/sh
# Build the Linux onedir and stage a release archive (top folder: QBot/).
#   packaging/build-linux.sh [OUTDIR]       (default: release/)
# Needs Python 3.11+ with a shared libpython, pyinstaller and the CPU llama-cpp-python wheel:
#   pip install pyinstaller==6.22.3 llama-cpp-python==0.3.34 \
#       --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu
set -eu
ROOT=$(cd "$(dirname "$0")/.." && pwd)
OUT=$(mkdir -p "${1:-$ROOT/release}" && cd "${1:-$ROOT/release}" && pwd)
PY=${PYTHON:-python3}
VERSION=$(cd "$ROOT" && "$PY" -c "import qbot; print(qbot.__version__)")
cd "$ROOT"
"$PY" -m PyInstaller --noconfirm --clean --distpath "$ROOT/dist" --workpath "$ROOT/build" \
    packaging/qbot.spec
"$PY" packaging/stage.py dist/QBot "$OUT" "QBot-$VERSION-linux-x86_64"
