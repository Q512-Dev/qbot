#!/bin/sh
# Download the default model into models/ and check its SHA-256.
# Safe to run again: a finished, verified file is left alone; a partial one resumes.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$HERE/models"
cd "$HERE/models"
FILE=qwen2.5-coder-7b-instruct-q4_k_m.gguf
URL=https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF/resolve/13fb94bfda8c8cf22497dc57b78f391a9acb426a/$FILE
SHA=509287f78cb4d4cf6b3843734733b914b2c158e43e22a7f4bf5e963800894d3c
sum256() { if command -v sha256sum >/dev/null; then sha256sum "$1" | cut -d' ' -f1; else shasum -a 256 "$1" | cut -d' ' -f1; fi; }
if [ -f "$FILE" ] && [ "$(sum256 "$FILE")" = "$SHA" ]; then echo "$FILE is already here and verified."; exit 0; fi
echo "Downloading $FILE (4.7 GB) from Hugging Face..."
curl -L --fail -C - -o "$FILE.part" "$URL"
echo "Checking SHA-256..."
if [ "$(sum256 "$FILE.part")" != "$SHA" ]; then rm -f "$FILE.part"; echo "SHA-256 mismatch; the download was removed. Run again." >&2; exit 1; fi
mv "$FILE.part" "$FILE"
echo "Done: models/$FILE"
