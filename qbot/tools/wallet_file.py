"""Read the public part of a Q512 wallet file (.q5w) without a password.

Layout (src/wallet/wallet.cpp, format v2/v3): 8-byte magic ``Q5WLT001``,
version, kdf, cipher bytes, then big-endian u64-length-prefixed salt, nonce, ML-DSA-87
public key and ML-KEM-1024 public key, then the encrypted secret part.
Only the public keys are read here. The encrypted part is never touched,
and this module has no way to decrypt it.
"""
from __future__ import annotations

import hashlib
import struct
from dataclasses import dataclass
from pathlib import Path

MAGIC = b"Q5WLT001"
VERSIONS = (2, 3)
ML_DSA_87_PUBLIC_KEY_SIZE = 2592
ML_KEM_1024_PUBLIC_KEY_SIZE = 1568
HRP = {"mainnet": "q5", "testnet": "tq5", "regtest": "rq5"}
_CHARSET = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"
MAX_HEADER = 64 * 1024


class WalletFileError(Exception):
    pass


def _polymod(values) -> int:
    gen = (0x3B6A57B2, 0x26508E6D, 0x1EA119FA, 0x3D4233DD, 0x2A1462B3)
    chk = 1
    for v in values:
        top = chk >> 25
        chk = ((chk & 0x1FFFFFF) << 5) ^ v
        for i in range(5):
            if (top >> i) & 1:
                chk ^= gen[i]
    return chk


def _convert_bits(data: bytes, frm: int, to: int) -> list[int]:
    acc = bits = 0
    out = []
    maxv = (1 << to) - 1
    for b in data:
        acc = (acc << frm) | b
        bits += frm
        while bits >= to:
            bits -= to
            out.append((acc >> bits) & maxv)
    if bits:
        out.append((acc << (to - bits)) & maxv)
    return out


def encode_address(commitment: bytes, network: str = "mainnet") -> str:
    """Q512 v1 address: bech32 over (format=1, key_type=1, hash=1, commitment)."""
    if len(commitment) != 32:
        raise ValueError("commitment must be 32 bytes")
    hrp = HRP[network]
    data = _convert_bits(bytes((1, 1, 1)) + commitment, 8, 5)
    expanded = [ord(c) >> 5 for c in hrp] + [0] + [ord(c) & 31 for c in hrp]
    mod = _polymod(expanded + data + [0] * 6) ^ 1
    checksum = [(mod >> (5 * (5 - i))) & 31 for i in range(6)]
    return hrp + "1" + "".join(_CHARSET[d] for d in data + checksum)


@dataclass(frozen=True)
class WalletPublicInfo:
    path: str
    public_key: bytes
    cargo_public_key: bytes

    @property
    def commitment(self) -> bytes:
        return hashlib.sha256(self.public_key).digest()

    @property
    def commitment_hex(self) -> str:
        return self.commitment.hex()

    def address(self, network: str = "mainnet") -> str:
        return encode_address(self.commitment, network)

    @property
    def cargo_key_fingerprint(self) -> str:
        return hashlib.sha256(self.cargo_public_key).hexdigest()


def read_public_info(path: str | Path) -> WalletPublicInfo:
    p = Path(path).expanduser()
    try:
        with p.open("rb") as fh:
            head = fh.read(MAX_HEADER)
    except FileNotFoundError as exc:
        raise WalletFileError("wallet file not found: %s" % p) from exc
    except OSError as exc:
        raise WalletFileError("cannot read wallet file %s: %s" % (p, exc.strerror)) from exc
    if not head.startswith(MAGIC):
        raise WalletFileError("%s is not a Q512 wallet file" % p)
    off = len(MAGIC)
    try:
        version, kdf, cipher = head[off], head[off + 1], head[off + 2]
        off += 3
        if version not in VERSIONS or kdf != 1 or cipher != 1:
            raise WalletFileError("unsupported wallet format (version %d)" % version)
        fields = []
        for _ in range(4):
            (n,) = struct.unpack_from(">Q", head, off)
            off += 8
            if n > MAX_HEADER or off + n > len(head):
                raise WalletFileError("wallet file header is damaged")
            fields.append(head[off:off + n])
            off += n
    except (IndexError, struct.error) as exc:
        raise WalletFileError("wallet file header is damaged") from exc
    _salt, _nonce, pub, kem = fields
    if len(pub) != ML_DSA_87_PUBLIC_KEY_SIZE or len(kem) != ML_KEM_1024_PUBLIC_KEY_SIZE:
        raise WalletFileError("wallet file has unexpected key sizes")
    return WalletPublicInfo(str(p), bytes(pub), bytes(kem))


def decode_address(address: str) -> tuple[str, bytes]:
    """Return (network, 32-byte commitment) for a Q512 v1 address, or raise ValueError."""
    addr = address.strip().lower()
    hrp, sep, data_part = addr.rpartition("1")
    network = {v: k for k, v in HRP.items()}.get(hrp)
    if not sep or network is None or len(data_part) < 7:
        raise ValueError("not a Q512 address")
    try:
        data = [_CHARSET.index(c) for c in data_part]
    except ValueError as exc:
        raise ValueError("invalid character in address") from exc
    expanded = [ord(c) >> 5 for c in hrp] + [0] + [ord(c) & 31 for c in hrp]
    if _polymod(expanded + data) != 1:
        raise ValueError("address checksum does not match")
    acc = bits = 0
    out = bytearray()
    for v in data[:-6]:
        acc = (acc << 5) | v
        bits += 5
        if bits >= 8:
            bits -= 8
            out.append((acc >> bits) & 0xFF)
    if len(out) != 35 or out[:3] != b"\x01\x01\x01":
        raise ValueError("unsupported address format")
    return network, bytes(out[3:])
