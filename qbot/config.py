"""Settings: built-in defaults, then qbot.toml, then command-line flags.

Every key is optional. See qbot.example.toml for the full list.
"""
from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path

from .paths import default_config_path, resolve

LOOPBACK_HOSTS = ("127.0.0.1", "localhost", "::1")


@dataclass
class ModelSettings:
    mode: str = "auto"          # auto | model | rules
    path: str = ""              # empty: pick from models/ next to the app
    ctx: int = 0                # 0: by RAM tier, capped at the model's maximum
    max_tokens: int = 0         # 0: until the model stops or the context is full
    threads: int = 0            # 0: all cores but one
    gpu_layers: int = 0         # 0: CPU only; -1: all layers (needs a GPU build of llama-cpp-python)
    temperature: float = 0.3
    timeout: float = 120.0      # seconds to first token / between tokens
    min_ram_gb: float = 6.0     # below this, auto mode uses rules only


@dataclass
class NodeSettings:
    rpc_host: str = "127.0.0.1"
    rpc_port: int = 0           # 0: auto (rpcport= from q512.conf, else 51213)
    conf: str = ""              # q512.conf to read rpcport from; empty: <q512_folder>/q512.conf
    q512_folder: str = "../Q512"  # sibling Q512 folder, optional
    timeout: float = 10.0
    allow_remote: bool = False  # dangerous: RPC has no password


@dataclass
class WalletSettings:
    path: str = ""              # wallet file; empty: <q512_folder>/my.q5w if it exists
    address: str = ""           # or just an address (q51...), for balance only
    network: str = "mainnet"    # mainnet | testnet | regtest (address prefix only)


@dataclass
class ToolSettings:
    enabled: bool = True
    readonly: bool = True       # write tools do not exist yet; this stays true


@dataclass
class WebSettings:
    enabled: bool = True
    port: int = 51280           # http://127.0.0.1:<port>/tools/...
    open_browser: bool = True
    start_page: str = "tools/Q512.html"


@dataclass
class Settings:
    model: ModelSettings = field(default_factory=ModelSettings)
    node: NodeSettings = field(default_factory=NodeSettings)
    wallet: WalletSettings = field(default_factory=WalletSettings)
    tools: ToolSettings = field(default_factory=ToolSettings)
    web: WebSettings = field(default_factory=WebSettings)
    notes: list = field(default_factory=list)
    source: str = "built-in defaults"


class ConfigError(ValueError):
    pass


def _apply(section_obj, data: dict, section: str) -> None:
    known = {f.name: f for f in fields(section_obj)}
    for key, value in data.items():
        if key not in known:
            raise ConfigError("unknown setting [%s] %s" % (section, key))
        default = getattr(section_obj, key)
        if isinstance(default, bool):
            if not isinstance(value, bool):
                raise ConfigError("[%s] %s must be true or false" % (section, key))
        elif isinstance(default, (int, float)):
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ConfigError("[%s] %s must be a number" % (section, key))
            value = type(default)(value)
        elif isinstance(default, str) and not isinstance(value, str):
            raise ConfigError("[%s] %s must be a string" % (section, key))
        setattr(section_obj, key, value)


def read_rpcport_from_conf(path: Path) -> int | None:
    """Read ``rpcport=`` from a q512.conf file, if present."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        if key.strip() == "rpcport":
            try:
                port = int(value.strip())
            except ValueError:
                return None
            return port if 0 < port < 65536 else None
    return None


def load(path: str | None = None) -> Settings:
    """Load settings. ``path`` or $QBOT_CONFIG or the default file."""
    settings = Settings()
    explicit = path or os.environ.get("QBOT_CONFIG")
    cfg = Path(explicit).expanduser() if explicit else default_config_path()
    data: dict = {}
    if cfg.is_file():
        try:
            with cfg.open("rb") as fh:
                data = tomllib.load(fh)
        except (OSError, tomllib.TOMLDecodeError) as exc:
            raise ConfigError("could not read %s: %s" % (cfg, exc)) from exc
        settings.source = str(cfg)
    elif explicit:
        raise ConfigError("config file not found: %s" % cfg)
    for name in data:
        if name not in ("model", "node", "wallet", "tools", "web"):
            raise ConfigError("unknown section [%s]" % name)
        if not isinstance(data[name], dict):
            raise ConfigError("[%s] must be a table" % name)
        _apply(getattr(settings, name), data[name], name)
    finish(settings)
    validate(settings)
    return settings


def finish(s: Settings) -> None:
    """Resolve relative paths and the optional sibling Q512 folder."""
    folder = resolve(s.node.q512_folder) if s.node.q512_folder else None
    if folder is not None and not folder.is_dir():
        folder = None
    if s.node.rpc_port == 0:
        conf = resolve(s.node.conf) if s.node.conf else (folder / "q512.conf" if folder else None)
        port = read_rpcport_from_conf(conf) if conf else None
        s.node.rpc_port = port or 51213
        if port:
            s.notes.append("RPC port %d from %s" % (port, conf))
    if s.wallet.path:
        s.wallet.path = str(resolve(s.wallet.path))
    elif not s.wallet.address and folder is not None and (folder / "my.q5w").is_file():
        s.wallet.path = str(folder / "my.q5w")
        s.notes.append("wallet %s (public part only)" % s.wallet.path)
    if s.model.path:
        s.model.path = str(resolve(s.model.path))


def validate(s: Settings) -> None:
    if s.model.mode not in ("auto", "model", "rules"):
        raise ConfigError("[model] mode must be auto, model or rules")
    if not 0 <= s.node.rpc_port < 65536 or not 0 < s.web.port < 65536:
        raise ConfigError("ports must be 1-65535")
    if s.node.rpc_host not in LOOPBACK_HOSTS and not s.node.allow_remote:
        raise ConfigError(
            "[node] rpc_host=%s is not this computer. q512d RPC has no password, so the "
            "QBot only talks to 127.0.0.1 unless allow_remote = true." % s.node.rpc_host)
    if s.wallet.network not in ("mainnet", "testnet", "regtest"):
        raise ConfigError("[wallet] network must be mainnet, testnet or regtest")
    if s.wallet.address and not s.wallet.address.startswith(("q51", "tq51", "rq51")):
        raise ConfigError("[wallet] address must be a Q512 address (q51...)")
    if not s.tools.readonly:
        raise ConfigError("[tools] readonly = false is not supported in this version: "
                          "there are no write tools yet")
