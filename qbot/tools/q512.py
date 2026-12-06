"""Read-only Q512 tools: node, chain, peers, mining status and wallet balance.

Every tool here is ``Access.READ``. They use only RPC methods that exist in
q512d v1.0.x and the password-free public part of the wallet file.
"""
from __future__ import annotations

import re

from .base import Tool, ToolError
from .rpc import NodeError, NodeRPC
from .wallet_file import WalletFileError, decode_address, read_public_info
from dataclasses import replace

COIN = 100_000_000
SCAN_BATCH = 16          # q512d's per-call limit for scanwallettransactions
MAX_SCAN_BLOCKS = 720    # about a day of 2-minute blocks
COINBASE_MATURITY = 100


def coins(base_units: int) -> str:
    sign = "-" if base_units < 0 else ""
    whole, frac = divmod(abs(int(base_units)), COIN)
    return "%s%d.%08d Q512" % (sign, whole, frac)


TARGET_SPACING = 120  # seconds


def estimate_hashrate(bits) -> dict | None:
    """Network hashrate implied by the compact difficulty target at 2-minute blocks.

    hashes per block = 2^256 / (target + 1). This is an estimate from the
    current difficulty, not a measurement of recent blocks.
    """
    try:
        bits = int(bits)
    except (TypeError, ValueError):
        return None
    exponent, mantissa = bits >> 24, bits & 0x007FFFFF
    if mantissa == 0:
        return None
    target = mantissa << (8 * (exponent - 3)) if exponent >= 3 else mantissa >> (8 * (3 - exponent))
    rate = (2 ** 256) / (target + 1) / TARGET_SPACING
    for unit, div in (("GH/s", 1e9), ("MH/s", 1e6), ("kH/s", 1e3)):
        if rate >= div:
            return {"hashes_per_second": round(rate, 1), "display": "%.2f %s" % (rate / div, unit)}
    return {"hashes_per_second": round(rate, 1), "display": "%.1f H/s" % rate}


class Q512Tools:
    """Builds the read tools around one RPC client and an optional wallet path."""

    def __init__(self, rpc: NodeRPC, wallet_path: str = "", network: str = "mainnet",
                 address: str = ""):
        self.rpc = rpc
        self.wallet_path = wallet_path
        self.network = network
        self.address = address

    # -- helpers -----------------------------------------------------------
    def _rpc(self, method: str, **params):
        try:
            return self.rpc.call(method, **params)
        except NodeError as exc:
            raise ToolError(str(exc)) from exc

    def _owner(self) -> tuple[str, str]:
        """(address, commitment hex) from [wallet] address or the wallet file."""
        if self.address:
            try:
                _net, commitment = decode_address(self.address)
            except ValueError as exc:
                raise ToolError("[wallet] address: %s" % exc) from exc
            return self.address.strip().lower(), commitment.hex()
        w = self._wallet()
        return w.address(self.network), w.commitment_hex

    def _wallet(self):
        if not self.wallet_path:
            raise ToolError("no wallet is set. In qbot.toml add [wallet] address = \"q51...\" "
                            "or path = \"../Q512/my.q5w\" (no password is needed)")
        try:
            return read_public_info(self.wallet_path)
        except WalletFileError as exc:
            raise ToolError(str(exc)) from exc

    # -- tools -------------------------------------------------------------
    def node_status(self) -> dict:
        info = self._rpc("getblockchaininfo")
        keys = ("chain", "height", "bestblockhash", "connections", "synced", "syncstatus",
                "behind", "peerheight", "miningready", "version", "commit")
        return {k: info.get(k) for k in keys if k in info}

    def node_version(self) -> dict:
        return self._rpc("version")

    def peer_list(self) -> dict:
        peers = self._rpc("getpeerinfo") or []
        shown = [{k: p.get(k) for k in ("addr", "inbound", "height", "handshaken") if k in p}
                 for p in peers[:16]]
        return {"count": len(peers), "peers": shown}

    def mining_status(self) -> dict:
        mining = self._rpc("getmininginfo")
        chain = self._rpc("getblockchaininfo")
        bits = mining.get("difficulty_bits")
        return {
            "height": mining.get("blocks"),
            "network_hashrate_estimate": estimate_hashrate(bits),
            "next_height": mining.get("nextheight"),
            "difficulty_bits": mining.get("difficulty_bits"),
            "mempool_transactions": mining.get("mempooltransactions"),
            "chainwork": mining.get("chainwork"),
            "mining_ready": chain.get("miningready"),
            "synced": chain.get("synced"),
            "sync_status": chain.get("syncstatus"),
            "note": "QBot cannot start or stop mining; use the miner or wallet window.",
        }

    def block_info(self, hash: str = "tip") -> dict:  # noqa: A002 - matches RPC field
        if hash in ("", "tip", "latest"):
            hash = self._rpc("getblockchaininfo").get("bestblockhash", "")
        if not re.fullmatch(r"[0-9a-fA-F]{64}", hash or ""):
            raise ToolError("hash must be 64 hex characters, or \"tip\"")
        return self._rpc("getblock", hash=hash.lower())

    def wallet_address(self) -> dict:
        address, commitment = self._owner()
        return {"address": address, "ownership_commitment": commitment}

    def cargo_key_info(self) -> dict:
        w = self._wallet()
        return {"algorithm": "ML-KEM-1024", "public_key_bytes": len(w.cargo_public_key),
                "fingerprint_sha256": w.cargo_key_fingerprint,
                "note": "Senders need the full key; the user can print it with /cargokey."}

    def _unspent(self):
        address, commitment = self._owner()
        return address, self._rpc("listwalletunspent", ownershipcommitment=commitment)

    def wallet_balance(self) -> dict:
        address, res = self._unspent()
        confirmed = spendable = unconfirmed = 0
        outputs = res.get("outputs") or []
        for o in outputs:
            value = int(o.get("value", 0))
            if o.get("confirmed"):
                confirmed += value
                if o.get("spendable"):
                    spendable += value
            else:
                unconfirmed += value
        return {
            "address": address,
            "height": res.get("height"),
            "spendable": coins(spendable),
            "immature_or_locked": coins(confirmed - spendable),
            "confirmed_total": coins(confirmed),
            "unconfirmed": coins(unconfirmed),
            "unspent_outputs": len(outputs),
            "note": "Mined coins become spendable after %d confirmations." % COINBASE_MATURITY,
        }

    def wallet_unspent(self, limit: int = 200) -> dict:
        """Unspent outputs, newest first: for earnings pages and charts."""
        address, res = self._unspent()
        tip = int(res.get("height") or 0)
        outs = sorted(res.get("outputs") or [], key=lambda o: -int(o.get("originatingheight", 0)))
        rows = [{"height": o.get("originatingheight"), "value": int(o.get("value", 0)),
                 "coins": coins(int(o.get("value", 0))), "coinbase": bool(o.get("coinbase")),
                 "confirmed": bool(o.get("confirmed")), "spendable": bool(o.get("spendable")),
                 "confirmations": (tip - int(o.get("originatingheight", 0)) + 1)
                 if o.get("confirmed") else 0}
                for o in outs[:max(1, min(int(limit), 1000))]]
        return {"address": address, "height": tip, "count": len(outs), "outputs": rows,
                "note": "value is in base units (1 Q512 = 100,000,000)."}

    def wallet_recent_activity(self, blocks: int = 160) -> dict:
        _address, commitment = self._owner()
        blocks = max(1, min(int(blocks), MAX_SCAN_BLOCKS))
        tip = int(self._rpc("getblockchaininfo").get("height", 0))
        start = max(0, tip - blocks + 1)
        txs = []
        height = start
        while height <= tip:
            res = self._rpc("scanwallettransactions", ownershipcommitment=commitment,
                            startheight=height, maxblocks=SCAN_BATCH)
            for t in res.get("transactions") or []:
                txs.append({"txid": t.get("txid"), "height": t.get("height"),
                            "coinbase": t.get("coinbase")})
            nxt = int(res.get("nextheight", height + SCAN_BATCH))
            if nxt <= height:
                break
            height = nxt
        return {"scanned_from": start, "scanned_to": tip, "transactions_found": len(txs),
                "latest": txs[-10:][::-1]}

    def tools(self) -> list[Tool]:
        none = {"type": "object", "properties": {}}
        return [replace(t, uses_node=True) for t in [
            Tool("node_status", "Q512 node state: height, best block, peers, sync status, "
                 "version. Use for 'is my node synced', 'what height'.", self.node_status, none),
            Tool("node_version", "Version and build commit of the local q512d.",
                 self.node_version, none),
            Tool("peer_list", "Connected peers (address, inbound, height).", self.peer_list, none),
            Tool("mining_status", "Mining readiness, difficulty bits, mempool size.",
                 self.mining_status, none),
            Tool("block_info", "Size of a block by hash, or the latest block with \"tip\".",
                 self.block_info, {"type": "object", "properties": {"hash": {
                     "type": "string", "description": "64-hex block hash or \"tip\""}}}),
            Tool("wallet_address", "The user's receive address and ownership commitment.",
                 self.wallet_address, none),
            Tool("wallet_balance", "The user's wallet balance: spendable, immature and "
                 "unconfirmed coins.", self.wallet_balance, none),
            Tool("wallet_unspent", "The wallet's unspent outputs (newest first) with height, "
                 "value, coinbase flag and confirmations. Good for mining earnings.",
                 self.wallet_unspent, {"type": "object", "properties": {"limit": {"type": "integer"}}}),
            Tool("wallet_recent_activity", "Recent wallet transactions found in the last N "
                 "blocks (default 160, max %d)." % MAX_SCAN_BLOCKS, self.wallet_recent_activity,
                 {"type": "object", "properties": {"blocks": {"type": "integer"}}}),
            Tool("cargo_key_info", "Fingerprint of the wallet's ML-KEM-1024 cargo public key.",
                 self.cargo_key_info, none),
        ]]
