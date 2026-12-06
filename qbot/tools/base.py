"""The tool layer the model talks to.

A ``Tool`` is a named function with a JSON-schema argument list. The
``ToolRegistry`` is the only thing the model can call: it checks the name,
validates the arguments, enforces access rules and turns every failure into
a short error the model can read.

Access levels
-------------
``READ``  runs straight away.
``WRITE`` (for the later send / cargo slice) is refused unless the registry
          was built with ``readonly=False`` *and* a ``Confirmer`` approves the
          exact action on screen. No write tools ship in this version.

Secrets
-------
Passwords and seeds never travel through model arguments. A tool that needs
one asks the user directly through a ``SecretPrompt`` (terminal or GUI), and
the registry refuses to register any tool whose parameters look like a
secret. Results are plain JSON and are size-capped before the model sees
them.
"""
from __future__ import annotations

import enum
import json
from dataclasses import dataclass, field
from typing import Any, Callable, Protocol

MAX_RESULT_CHARS = 6000
SECRET_WORDS = ("password", "passphrase", "secret", "seed", "mnemonic", "private", "privkey")


class Access(enum.Enum):
    READ = "read"
    WRITE = "write"


class ToolError(Exception):
    """A failure to report to the model and user as a one-line message."""


class Confirmer(Protocol):
    def confirm(self, summary: str) -> bool:
        """Show ``summary`` to the human and return True only on an explicit yes."""


class SecretPrompt(Protocol):
    def ask(self, label: str) -> str:
        """Ask the human for a secret (never echoed, never logged, never sent to the model)."""


class DenyAll:
    """Default confirmer: nothing that writes is ever approved."""

    def confirm(self, summary: str) -> bool:  # noqa: ARG002
        return False


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    handler: Callable[..., Any]
    parameters: dict = field(default_factory=lambda: {"type": "object", "properties": {}})
    access: Access = Access.READ
    uses_node: bool = False

    def schema(self) -> dict:
        """OpenAI / Qwen style function description."""
        return {"type": "function", "function": {
            "name": self.name, "description": self.description, "parameters": self.parameters}}


def _check_type(value: Any, spec: dict) -> bool:
    kind = spec.get("type")
    if kind == "string":
        return isinstance(value, str)
    if kind == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if kind == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if kind == "boolean":
        return isinstance(value, bool)
    return True


class ToolRegistry:
    def __init__(self, readonly: bool = True, confirmer: Confirmer | None = None):
        self.readonly = readonly
        self.confirmer: Confirmer = confirmer or DenyAll()
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        if tool.name in self._tools:
            raise ValueError("duplicate tool %s" % tool.name)
        for pname in tool.parameters.get("properties", {}):
            if any(word in pname.lower() for word in SECRET_WORDS):
                raise ValueError("tool %s: parameter %r looks like a secret; secrets must come "
                                 "from a SecretPrompt, not the model" % (tool.name, pname))
        self._tools[tool.name] = tool

    def available(self) -> list[Tool]:
        """Tools the model may see. Write tools are hidden while read-only."""
        return [t for t in self._tools.values()
                if t.access is Access.READ or not self.readonly]

    def names(self) -> list[str]:
        return [t.name for t in self.available()]

    def uses_node(self, name: str) -> bool:
        tool = self._tools.get(name)
        return bool(tool and tool.uses_node)

    def schemas(self) -> list[dict]:
        return [t.schema() for t in self.available()]

    def _validate(self, tool: Tool, args: dict) -> dict:
        if not isinstance(args, dict):
            raise ToolError("arguments must be a JSON object")
        props = tool.parameters.get("properties", {})
        extra = set(args) - set(props)
        if extra:
            raise ToolError("unknown argument(s): %s" % ", ".join(sorted(extra)))
        for req in tool.parameters.get("required", []):
            if req not in args:
                raise ToolError("missing argument: %s" % req)
        for key, value in args.items():
            if not _check_type(value, props[key]):
                raise ToolError("argument %s must be %s" % (key, props[key].get("type")))
        return args

    def call(self, name: str, args: dict | None = None) -> dict:
        """Run a tool; always returns {"ok": bool, "result"|"error": ...}."""
        tool = self._tools.get(name)
        if tool is None or tool not in self.available():
            return {"ok": False, "error": "no such tool: %s. Available: %s"
                    % (name, ", ".join(self.names()) or "none")}
        try:
            clean = self._validate(tool, args or {})
            if tool.access is Access.WRITE:
                if self.readonly:
                    raise ToolError("read-only mode: %s is disabled" % name)
                summary = "%s %s" % (name, json.dumps(clean, sort_keys=True))
                if not self.confirmer.confirm(summary):
                    raise ToolError("the user did not confirm %s" % name)
            result = tool.handler(**clean)
        except ToolError as exc:
            return {"ok": False, "error": str(exc)}
        except Exception as exc:  # noqa: BLE001 - a tool bug must not crash the chat
            return {"ok": False, "error": "%s failed: %s" % (name, exc.__class__.__name__)}
        return {"ok": True, "result": result}

    @staticmethod
    def render(outcome: dict) -> str:
        """JSON text for the model, capped in size."""
        text = json.dumps(outcome, separators=(",", ":"), sort_keys=True)
        if len(text) > MAX_RESULT_CHARS:
            text = text[:MAX_RESULT_CHARS] + '..."(truncated)"'
        return text
