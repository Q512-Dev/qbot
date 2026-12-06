#!/usr/bin/env python3
"""Copy the non-code files next to a built onedir and write the release archive.

    python packaging/stage.py dist/QBot OUTDIR NAME   (NAME without extension)

Writes OUTDIR/NAME.tar.gz on Linux/macOS or OUTDIR/NAME.zip on Windows-target
builds (pass --zip), and appends to OUTDIR/SHA256SUMS.
"""
import argparse
import hashlib
import shutil
import tarfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILES = ["README.md", "LICENSE", "NOTICE", "CHANGELOG.md", "CONTRIBUTING.md",
         "qbot.toml", "get-model.sh", "get-model.ps1", "get-model.bat"]
MODEL_FILES = ["README.md", "LICENSE-Qwen2.5-Coder", "SHA256SUMS"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("onedir")
    ap.add_argument("outdir")
    ap.add_argument("name")
    ap.add_argument("--zip", action="store_true")
    a = ap.parse_args()
    src, out = Path(a.onedir), Path(a.outdir)
    out.mkdir(parents=True, exist_ok=True)
    for f in FILES:
        shutil.copy2(ROOT / f, src / f)
    # Only the shipped pages and prompts, never pages a developer generated locally.
    shipped = {"tools": ["Q512.html"],
               "prompts": sorted(p.name for p in (ROOT / "prompts").glob("*.txt")),
               "profiles": sorted(p.name for p in (ROOT / "profiles").glob("*.toml"))}
    for folder, names in shipped.items():
        if (src / folder).exists():
            shutil.rmtree(src / folder)
        (src / folder).mkdir()
        for n in names:
            shutil.copy2(ROOT / folder / n, src / folder / n)
    # Community docs and the starter example, if present.
    comm = ROOT / "community"
    if comm.is_dir():
        dest = src / "community"
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(comm, dest, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    # Fresh logs/ and models/ folders: no local logs, and never a model file.
    for folder in ("logs", "models"):
        if (src / folder).exists():
            shutil.rmtree(src / folder)
        (src / folder).mkdir()
    for f in MODEL_FILES:
        shutil.copy2(ROOT / "models" / f, src / "models" / f)
    if a.zip:
        archive = out / (a.name + ".zip")
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
            for p in sorted(src.rglob("*")):
                z.write(p, Path("QBot") / p.relative_to(src))
    else:
        archive = out / (a.name + ".tar.gz")
        with tarfile.open(archive, "w:gz") as t:
            t.add(src, arcname="QBot")
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    sums = out / "SHA256SUMS"
    lines = [l for l in (sums.read_text().splitlines() if sums.exists() else [])
             if not l.endswith("  " + archive.name)]
    lines.append("%s  %s" % (digest, archive.name))
    sums.write_text("\n".join(sorted(lines, key=lambda l: l.split()[1])) + "\n")
    print("%s  %s" % (digest, archive))


if __name__ == "__main__":
    main()
