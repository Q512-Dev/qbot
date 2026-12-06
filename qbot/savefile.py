"""/save: write the code from the last reply into the tools/ folder.

The user types /save, the model doesn't. Only simple file names are
accepted, only into tools/, and an existing file is kept unless the user
types /save! to overwrite it.
"""
from __future__ import annotations

import re
from pathlib import Path

NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}\.(html|htm|js|css|txt|json|md)$")
FENCE_RE = re.compile(r"```[A-Za-z0-9_-]*[ \t]*\n(.*?)(?:```|\Z)", re.S)


def extract_code(reply: str) -> str | None:
    """The largest fenced code block, or the reply itself if it looks like a full HTML page."""
    blocks = FENCE_RE.findall(reply or "")
    if blocks:
        return max(blocks, key=len).strip() + "\n"
    text = (reply or "").strip()
    if text.lower().startswith(("<!doctype html", "<html")):
        return text + "\n"
    return None


def save(reply: str, name: str, folder: Path, overwrite: bool = False) -> str:
    """Save and return a message for the user."""
    name = name.strip()
    if not NAME_RE.match(name):
        return ("Use a simple file name ending in .html, .js, .css, .txt, .json or .md, "
                "for example: /save my-dashboard.html")
    code = extract_code(reply)
    if code is None:
        return "The last reply has no code block to save."
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / name
    if target.exists() and not overwrite:
        return "tools/%s already exists. Use /save! %s to replace it." % (name, name)
    target.write_text(code, encoding="utf-8")
    return "Saved tools/%s (%d lines)." % (name, code.count("\n"))
