"""Tool layer: what the model is allowed to do.

``build_registry`` wires the read-only Q512 tools into a ``ToolRegistry``.
Later slices plug in here: send / cargo tools register with
``Access.WRITE`` (gated by a ``Confirmer`` and ``SecretPrompt``), and an
MCP server can expose ``registry.schemas()`` / ``registry.call()`` as is.
"""
from __future__ import annotations

from .base import Access, Confirmer, DenyAll, SecretPrompt, Tool, ToolError, ToolRegistry
from .q512 import Q512Tools
from .rpc import NodeRPC
from ..emission import supply_tool

__all__ = ["Access", "Confirmer", "DenyAll", "SecretPrompt", "Tool", "ToolError",
           "ToolRegistry", "Q512Tools", "NodeRPC", "build_registry"]


def build_registry(settings) -> tuple[ToolRegistry, Q512Tools]:
    rpc = NodeRPC(settings.node.rpc_host, settings.node.rpc_port, settings.node.timeout,
                  allow_remote=settings.node.allow_remote)
    q512 = Q512Tools(rpc, settings.wallet.path, settings.wallet.network, settings.wallet.address)
    registry = ToolRegistry(readonly=True)
    # Local consensus math: no node, always available.
    registry.register(supply_tool())
    if settings.tools.enabled:
        for tool in q512.tools():
            registry.register(tool)
    return registry, q512
