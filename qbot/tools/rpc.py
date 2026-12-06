"""Minimal JSON-RPC client for a local q512d.

q512d listens on 127.0.0.1 only and has no RPC password, so this client:
  * refuses non-loopback hosts unless explicitly allowed;
  * can only call the read methods in ``ALLOWED_METHODS``; mining, broadcast
    and peer-admin methods are blocked here, not just hidden from the model.
"""
from __future__ import annotations

import http.client
import json
import socket

ALLOWED_METHODS = frozenset({
    "getblockchaininfo", "version", "getblock", "getpeerinfo", "getmininginfo",
    "listwalletunspent", "scanwallettransactions",
})
BLOCKED_METHODS = frozenset({
    "getblocktemplate", "submitblock", "sendrawtransaction", "addnode", "setupnp",
    "waitfornewblock",
})
LOOPBACK = ("127.0.0.1", "localhost", "::1")
MAX_RESPONSE_BYTES = 8 * 1024 * 1024


class NodeError(Exception):
    """q512d answered with an error, or the answer could not be read."""


class NodeUnavailable(NodeError):
    """Nothing is listening at the RPC address."""


class MethodNotAllowed(NodeError):
    pass


class NodeRPC:
    def __init__(self, host: str = "127.0.0.1", port: int = 51213, timeout: float = 10.0,
                 allow_remote: bool = False):
        if host not in LOOPBACK and not allow_remote:
            raise ValueError("refusing non-loopback RPC host %r" % host)
        self.host, self.port, self.timeout = host, int(port), float(timeout)

    @property
    def target(self) -> str:
        return "%s:%d" % (self.host, self.port)

    def call(self, method: str, **params) -> object:
        if method not in ALLOWED_METHODS:
            raise MethodNotAllowed("RPC method %s is not available to QBot" % method)
        body = json.dumps(dict({"method": method}, **params)).encode()
        conn = http.client.HTTPConnection(self.host, self.port, timeout=self.timeout)
        try:
            conn.request("POST", "/", body=body, headers={"Content-Type": "application/json"})
            resp = conn.getresponse()
            raw = resp.read(MAX_RESPONSE_BYTES + 1)
        except (ConnectionRefusedError, socket.timeout, TimeoutError, OSError) as exc:
            if isinstance(exc, (socket.timeout, TimeoutError)):
                raise NodeUnavailable("q512d at %s did not answer within %.0f s"
                                      % (self.target, self.timeout)) from exc
            raise NodeUnavailable(
                "q512d is not running or not reachable at %s. Start the node "
                "(start-node.sh, start-node.bat or the wallet window), or set "
                "[node] rpc_port in qbot.toml." % self.target) from exc
        except http.client.HTTPException as exc:
            raise NodeError("unreadable reply from q512d: %s" % exc) from exc
        finally:
            conn.close()
        if len(raw) > MAX_RESPONSE_BYTES:
            raise NodeError("reply from q512d is too large")
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise NodeError("q512d sent a reply that is not JSON") from exc
        if not isinstance(data, dict):
            raise NodeError("unexpected reply from q512d")
        if "error" in data:
            raise NodeError("q512d error: %s" % data["error"])
        if "result" not in data:
            raise NodeError("q512d reply has no result")
        return data["result"]
