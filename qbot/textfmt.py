"""Turn model markdown into plain text for the console, including while it streams."""
from __future__ import annotations

import re
from typing import Callable

_FENCE = re.compile(r"```[^\n]*\n?(.*?)```", re.S)
_LINK = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
_BOLD = re.compile(r"\*\*(.+?)\*\*|__(.+?)__")
_ITAL = re.compile(r"(?<!\w)\*(?!\s)(.+?)(?<!\s)\*(?!\w)|(?<!\w)_(?!\s)(.+?)(?<!\s)_(?!\w)")
_CODE = re.compile(r"`([^`]+)`")
_HEADING = re.compile(r"(?m)^#{1,6}\s+")


def strip_markdown(text: str) -> str:
    """Remove common markdown markers so a reply is readable in a console window."""
    text = _FENCE.sub(lambda m: m.group(1).rstrip("\n"), text)
    text = _LINK.sub(lambda m: "%s (%s)" % (m.group(1), m.group(2)), text)
    text = _BOLD.sub(lambda m: m.group(1) or m.group(2), text)
    text = _ITAL.sub(lambda m: m.group(1) or m.group(2), text)
    text = _CODE.sub(r"\1", text)
    return _HEADING.sub("", text)


def _unclosed_start(buf: str) -> int | None:
    """Index of an incomplete markdown span, or None if ``buf`` can be flushed."""
    i = 0
    while i < len(buf):
        if buf.startswith("```", i):
            end = buf.find("```", i + 3)
            if end < 0:
                return i
            i = end + 3
            continue
        if buf.startswith("**", i) or buf.startswith("__", i):
            marker = buf[i:i + 2]
            end = buf.find(marker, i + 2)
            if end < 0:
                return i
            i = end + 2
            continue
        ch = buf[i]
        if ch in "*_`":
            end = buf.find(ch, i + 1)
            if end < 0:
                return i
            i = end + 1
            continue
        if ch == "[":
            done = re.match(r"\[[^\]]+\]\([^)]+\)", buf[i:])
            if done:
                i += done.end()
                continue
            if re.match(r"\[[^\]]*$", buf[i:]) or re.match(r"\[[^\]]+\]\([^)]*$", buf[i:]):
                return i
            i += 1
            continue
        if ch == "#" and (i == 0 or buf[i - 1] == "\n"):
            nl = buf.find("\n", i)
            if nl < 0:
                return i
            i = nl + 1
            continue
        i += 1
    return None


class StreamMarkdown:
    """Feed token pieces; emit plain text as soon as a span is complete."""

    def __init__(self, emit: Callable[[str], None]):
        self.emit = emit
        self.buf = ""

    def feed(self, piece: str) -> None:
        if not piece:
            return
        self.buf += piece
        start = _unclosed_start(self.buf)
        if start is None:
            ready, self.buf = self.buf, ""
        else:
            ready, self.buf = self.buf[:start], self.buf[start:]
        if ready:
            self.emit(strip_markdown(ready))

    def finish(self) -> None:
        if self.buf:
            self.emit(strip_markdown(self.buf))
            self.buf = ""
