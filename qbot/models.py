"""Model files: the pinned default, discovery in models/, and download.

The default model is never stored in git. ``download_default`` fetches it
from the official Qwen repository on Hugging Face at a pinned revision and
checks the SHA-256 before the file is put in place.
"""
from __future__ import annotations

import hashlib
import os
import struct
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ModelFile:
    filename: str
    url: str
    sha256: str
    size: int
    license: str
    source_page: str


# Official Qwen GGUF repository, pinned to revision 13fb94bf (Apache-2.0).
DEFAULT_MODEL = ModelFile(
    filename="qwen2.5-coder-7b-instruct-q4_k_m.gguf",
    url=("https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF/resolve/"
         "13fb94bfda8c8cf22497dc57b78f391a9acb426a/qwen2.5-coder-7b-instruct-q4_k_m.gguf"),
    sha256="509287f78cb4d4cf6b3843734733b914b2c158e43e22a7f4bf5e963800894d3c",
    size=4_683_073_536,
    license="Apache-2.0",
    source_page="https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF",
)

# Official Qwen 1.5B Instruct GGUF, pinned to revision 91cad511 (Apache-2.0).
# SHA-256 and size taken from the Hugging Face LFS pointer for this file.
LOWRAM_MODEL = ModelFile(
    filename="qwen2.5-1.5b-instruct-q4_k_m.gguf",
    url=("https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/"
         "91cad51170dc346986eccefdc2dd33a9da36ead9/qwen2.5-1.5b-instruct-q4_k_m.gguf"),
    sha256="6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e",
    size=1_117_320_736,
    license="Apache-2.0",
    source_page="https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF",
)

# Same official Coder 7B repo and revision as the default, Q8_0 quant.
BIGBOX_MODEL = ModelFile(
    filename="qwen2.5-coder-7b-instruct-q8_0.gguf",
    url=("https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF/resolve/"
         "13fb94bfda8c8cf22497dc57b78f391a9acb426a/qwen2.5-coder-7b-instruct-q8_0.gguf"),
    sha256="b36a4e1c3ddf2ba6fd5501b926128e5fc6430881caaff07e9629bd18f06f685f",
    size=8_098_525_184,
    license="Apache-2.0",
    source_page="https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF",
)

# Names used by --get-model and the profiles/ folder.
CATALOG = {
    "default": DEFAULT_MODEL,
    "lowram": LOWRAM_MODEL,
    "bigbox": BIGBOX_MODEL,
}


def lookup_model(name: str) -> ModelFile:
    key = (name or "default").strip().lower()
    if key not in CATALOG:
        raise ValueError("unknown model %r (try: %s)" % (name, ", ".join(CATALOG)))
    return CATALOG[key]


PARTIAL_SUFFIXES = (".part", ".partial", ".tmp", ".crdownload", ".download")


def is_usable_gguf(path: Path) -> bool:
    """A finished, regular .gguf file (not hidden, not a partial download)."""
    name = path.name.lower()
    return (path.is_file() and not name.startswith(".") and name.endswith(".gguf")
            and not any(name.endswith(s) for s in PARTIAL_SUFFIXES))


def find_in_folder(folder: Path) -> Path | None:
    """Pick a GGUF from a folder.

    The largest usable file wins (ties broken by name), so dropping a bigger
    model next to the default upgrades without deleting anything. Split
    GGUFs ("-00001-of-0000N") are matched by their first part only.
    """
    try:
        found = [p for p in folder.iterdir() if is_usable_gguf(p)]
    except OSError:
        return None
    found = [p for p in found if "-of-" not in p.name or "-00001-of-" in p.name]
    if not found:
        return None
    found.sort(key=lambda p: (-p.stat().st_size, p.name.lower()))
    return found[0]


def resolve(configured: str, folder: Path) -> tuple[Path | None, str]:
    """Return (path, note). ``configured`` wins when set; otherwise models/."""
    if configured:
        path = Path(configured).expanduser()
        if path.is_file():
            return path, "from config"
        return None, "the configured model file was not found: %s" % path
    picked = find_in_folder(folder)
    if picked is None:
        return None, "no .gguf model in %s" % folder
    return picked, "found in %s" % folder


def read_context_length(path: Path) -> int | None:
    """Read ``*.context_length`` from GGUF metadata, or None."""
    try:
        with path.open("rb") as fh:
            if fh.read(4) != b"GGUF":
                return None
            version = struct.unpack("<I", fh.read(4))[0]
            if version not in (2, 3):
                return None
            fh.read(8)  # tensor count
            kv_count = struct.unpack("<Q", fh.read(8))[0]
            if kv_count > 4096:
                return None
            sizes = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}

            def string() -> str:
                n = struct.unpack("<Q", fh.read(8))[0]
                if n > 10_000_000:
                    raise ValueError("string too long")
                return fh.read(n).decode("utf-8", "replace")

            def skip(typ: int) -> None:
                if typ in sizes:
                    fh.read(sizes[typ])
                elif typ == 8:
                    string()
                elif typ == 9:
                    inner = struct.unpack("<I", fh.read(4))[0]
                    count = struct.unpack("<Q", fh.read(8))[0]
                    if inner in sizes:
                        fh.seek(sizes[inner] * count, os.SEEK_CUR)
                    else:
                        for _ in range(count):
                            skip(inner)
                else:
                    raise ValueError("unknown GGUF type %d" % typ)

            ints = {4: "<I", 5: "<i", 10: "<Q", 11: "<q"}
            for _ in range(kv_count):
                key = string()
                typ = struct.unpack("<I", fh.read(4))[0]
                if key.endswith(".context_length") and typ in ints:
                    value = struct.unpack(ints[typ], fh.read(struct.calcsize(ints[typ])))[0]
                    return int(value) if value > 0 else None
                skip(typ)
    except (OSError, struct.error, ValueError):
        return None
    return None


def sha256_file(path: Path, chunk: int = 4 << 20) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            block = fh.read(chunk)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def download_default(folder: Path, model: ModelFile = DEFAULT_MODEL,
                     out=sys.stderr, opener=urllib.request.urlopen) -> Path:
    """Download (resuming a .part file if present), verify, then rename.

    Raises RuntimeError if the size or SHA-256 does not match; the bad
    file is removed so a retry starts clean.
    """
    folder.mkdir(parents=True, exist_ok=True)
    final = folder / model.filename
    if final.is_file() and final.stat().st_size == model.size:
        print("Checking %s ..." % final.name, file=out, flush=True)
        if sha256_file(final) == model.sha256:
            print("Already downloaded and verified.", file=out)
            return final
        final.unlink()
    part = folder / (model.filename + ".part")
    have = part.stat().st_size if part.is_file() else 0
    if have > model.size:
        part.unlink()
        have = 0
    if have < model.size:
        request = urllib.request.Request(model.url, headers={"User-Agent": "QBot"})
        if have:
            request.add_header("Range", "bytes=%d-" % have)
        print("Downloading %s (%.2f GB) from Hugging Face ..." % (model.filename, model.size / 1e9),
              file=out, flush=True)
        with opener(request, timeout=60) as resp:
            if have and getattr(resp, "status", 206) != 206:
                have = 0  # server ignored Range; start over
            with part.open("ab" if have else "wb") as fh:
                done, last = have, -1
                while True:
                    block = resp.read(1 << 20)
                    if not block:
                        break
                    fh.write(block)
                    done += len(block)
                    pct = int(done * 100 / model.size)
                    if pct != last:
                        print("\r  %3d%%  %.2f / %.2f GB" % (pct, done / 1e9, model.size / 1e9),
                              end="", file=out, flush=True)
                        last = pct
        print(file=out)
    if part.stat().st_size != model.size:
        raise RuntimeError("download incomplete (%d of %d bytes); run again to resume"
                           % (part.stat().st_size, model.size))
    print("Verifying SHA-256 ...", file=out, flush=True)
    got = sha256_file(part)
    if got != model.sha256:
        part.unlink()
        raise RuntimeError("SHA-256 mismatch: expected %s, got %s (file removed)"
                           % (model.sha256, got))
    os.replace(part, final)
    print("Saved and verified: %s" % final, file=out)
    return final
