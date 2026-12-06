"""Detect RAM and CPU cores, and pick a model tier from them.

Only the standard library is used, so this works the same from source and
in the packaged builds on Windows, Linux and macOS.
"""
from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass

GIB = 1024 ** 3


@dataclass(frozen=True)
class Hardware:
    total_ram_bytes: int | None
    available_ram_bytes: int | None
    logical_cores: int

    @property
    def total_ram_gib(self) -> float | None:
        return None if self.total_ram_bytes is None else self.total_ram_bytes / GIB


def _linux_meminfo() -> tuple[int | None, int | None]:
    total = avail = None
    try:
        with open("/proc/meminfo", encoding="ascii", errors="replace") as fh:
            for line in fh:
                key, _, rest = line.partition(":")
                parts = rest.split()
                if not parts:
                    continue
                value = int(parts[0]) * 1024  # kB
                if key == "MemTotal":
                    total = value
                elif key == "MemAvailable":
                    avail = value
    except (OSError, ValueError):
        pass
    return total, avail


def _windows_memory() -> tuple[int | None, int | None]:
    import ctypes

    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [
            ("dwLength", ctypes.c_ulong),
            ("dwMemoryLoad", ctypes.c_ulong),
            ("ullTotalPhys", ctypes.c_ulonglong),
            ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong),
            ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong),
            ("ullAvailVirtual", ctypes.c_ulonglong),
            ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]

    status = MEMORYSTATUSEX()
    status.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
    try:
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):  # type: ignore[attr-defined]
            return int(status.ullTotalPhys), int(status.ullAvailPhys)
    except Exception:  # noqa: BLE001
        pass
    return None, None


def _macos_memory() -> tuple[int | None, int | None]:
    try:
        out = subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True,
                             text=True, timeout=5, check=True).stdout.strip()
        return int(out), None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None, None


def detect() -> Hardware:
    if sys.platform.startswith("linux"):
        total, avail = _linux_meminfo()
    elif os.name == "nt":
        total, avail = _windows_memory()
    elif sys.platform == "darwin":
        total, avail = _macos_memory()
    else:
        total, avail = None, None
    try:
        cores = len(os.sched_getaffinity(0))  # respects containers / taskset
    except (AttributeError, OSError):
        cores = os.cpu_count() or 1
    return Hardware(total, avail, max(1, cores))


def default_threads(hw: Hardware) -> int:
    """All cores but one on machines with more than two, so the PC stays usable."""
    n = hw.logical_cores
    return n - 1 if n > 2 else n


@dataclass(frozen=True)
class Tier:
    name: str
    use_model: bool
    n_ctx: int
    reason: str


def pick_tier(hw: Hardware, min_ram_gib: float = 6.0) -> Tier:
    """Map total RAM to a tier.

    * under ``min_ram_gib`` (default 6 GiB): rule-based PyBot only;
    * up to 12 GiB: the 7B model with a 4096-token context;
    * 12 GiB or more: the 7B model with an 8192-token context.
    Unknown RAM is treated as enough, with a short context, so the app
    still tries the model and falls back if loading fails.
    """
    gib = hw.total_ram_gib
    if gib is None:
        return Tier("unknown", True, 4096, "RAM could not be measured; trying the model")
    if gib < min_ram_gib:
        return Tier("rules", False, 0,
                    "%.1f GB RAM is below the %.0f GB the 7B model needs" % (gib, min_ram_gib))
    if gib < 12:
        return Tier("standard", True, 4096, "%.1f GB RAM" % gib)
    return Tier("large", True, 8192, "%.1f GB RAM" % gib)
