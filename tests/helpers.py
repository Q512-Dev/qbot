"""Shared test helpers: a fake q512d and a fake wallet file."""
from __future__ import annotations

import hashlib
import json
import struct
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

COMMIT_SEEN: list[dict] = []


def make_wallet(path: Path, seed: bytes = b"t") -> bytes:
    """Write a structurally valid .q5w header with dummy keys; return the public key."""
    pub = (hashlib.sha256(seed).digest() * 81)[:2592]
    kem = (hashlib.sha256(seed + b"k").digest() * 49)[:1568]

    def lp(b: bytes) -> bytes:
        return struct.pack(">Q", len(b)) + b
    body = b"Q5WLT001" + bytes((3, 1, 1)) + lp(b"s" * 16) + lp(b"n" * 12) + lp(pub) + lp(kem)
    body += struct.pack(">Q", 4) + b"xxxx" + lp(b"t" * 16)
    path.write_bytes(body)
    return pub


class FakeNode:
    """Answers q512d JSON-RPC over HTTP on 127.0.0.1 with canned results."""

    def __init__(self, responses: dict):
        self.responses = responses
        self.requests: list[dict] = []
        node = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                req = json.loads(body)
                node.requests.append(req)
                answer = node.responses.get(req.get("method"), {"error": "method-not-found"})
                if callable(answer):
                    answer = answer(req)
                data = json.dumps(answer).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *a):  # silence
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()


CHAIN = {"result": {"chain": "main", "height": 250, "bestblockhash": "ab" * 32, "connections": 3,
                    "synced": True, "syncstatus": "synced", "behind": 0, "peerheight": 250,
                    "miningready": True, "version": "1.0.1", "commit": "9d14d23"}}


def free_port() -> int:
    import socket
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port
