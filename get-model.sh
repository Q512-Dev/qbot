#!/bin/sh
# Download a model into models/ and check its SHA-256.
#   ./get-model.sh            default 7B Q4_K_M (about 4.7 GB)
#   ./get-model.sh lowram     1.5B Q4_K_M (about 1.1 GB)
#   ./get-model.sh bigbox     7B Q8_0 (about 8.1 GB)
# Safe to run again: a finished, verified file is left alone; a partial one resumes.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$HERE/models"
cd "$HERE/models"
NAME=${1:-default}
case "$NAME" in
  default)
    FILE=qwen2.5-coder-7b-instruct-q4_k_m.gguf
    URL=https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF/resolve/13fb94bfda8c8cf22497dc57b78f391a9acb426a/$FILE
    SHA=509287f78cb4d4cf6b3843734733b914b2c158e43e22a7f4bf5e963800894d3c
    SIZE_NOTE="4.7 GB"
    ;;
  lowram)
    FILE=qwen2.5-1.5b-instruct-q4_k_m.gguf
    URL=https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/91cad51170dc346986eccefdc2dd33a9da36ead9/$FILE
    SHA=6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e
    SIZE_NOTE="1.1 GB"
    ;;
  bigbox)
    FILE=qwen2.5-coder-7b-instruct-q8_0.gguf
    URL=https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF/resolve/13fb94bfda8c8cf22497dc57b78f391a9acb426a/$FILE
    SHA=b36a4e1c3ddf2ba6fd5501b926128e5fc6430881caaff07e9629bd18f06f685f
    SIZE_NOTE="8.1 GB"
    ;;
  *)
    echo "Unknown model '$NAME'. Use: default, lowram, or bigbox." >&2
    exit 2
    ;;
esac
sum256() { if command -v sha256sum >/dev/null; then sha256sum "$1" | cut -d' ' -f1; else shasum -a 256 "$1" | cut -d' ' -f1; fi; }
if [ -f "$FILE" ] && [ "$(sum256 "$FILE")" = "$SHA" ]; then echo "$FILE is already here and verified."; exit 0; fi
echo "Downloading $FILE ($SIZE_NOTE) from Hugging Face..."
curl -L --fail -C - -o "$FILE.part" "$URL"
echo "Checking SHA-256..."
if [ "$(sum256 "$FILE.part")" != "$SHA" ]; then rm -f "$FILE.part"; echo "SHA-256 mismatch; the download was removed. Run again." >&2; exit 1; fi
mv "$FILE.part" "$FILE"
echo "Done: models/$FILE"
