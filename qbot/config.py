"""Settings: built-in defaults, then qbot.toml, then an optional profile, then flags.

Every key is optional.
"""
from __future__ import annotations

import os
import re
import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path

from .paths import app_dir, default_config_path, profiles_dir, resolve

LOOPBACK_HOSTS = ("127.0.0.1", "localhost", "::1")
WALLET_NAME = "my.q5w"
# Folders that look like a Q512 install, next to QBot or one level up
# (the Windows zip extracts to QBot-.../QBot/, beside q512-win64-.../).
Q512_DIR_GLOBS = ("Q512", "q512-win64-*", "q512-linux64-*")
PATH_KEYS = ("path", "q512_folder", "conf")
_PATH_ASSIGN = re.compile(
    r'^(\s*(?:' + "|".join(PATH_KEYS) + r')\s*=\s*)"(.*)"(\s*(?:#.*)?)?\s*$')
_TOML_LOC = re.compile(r"\(at line (\d+), column (\d+)\)")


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
    path: str = ""              # wallet file; empty: auto-detect my.q5w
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


def normalize_cfg_path(path: str) -> str:
    """Turn Windows backslashes into slashes so Path works the same everywhere."""
    if path and ("\\" in path or re.match(r"^[A-Za-z]:/", path)):
        return path.replace("\\", "/")
    return path


def soften_windows_paths(text: str) -> str:
    """Rewrite double-quoted path values that use backslashes so TOML will accept them.

    ``path = "C:\\Users\\me\\my.q5w"`` is invalid TOML (``\\U`` is a unicode
    escape). Forward slashes and single-quoted strings are already valid.
    """
    out = []
    for line in text.splitlines(keepends=True):
        ended = ""
        if line.endswith("\r\n"):
            body, ended = line[:-2], "\r\n"
        elif line.endswith("\n"):
            body, ended = line[:-1], "\n"
        else:
            body = line
        m = _PATH_ASSIGN.match(body)
        if m and "\\" in m.group(2):
            value = m.group(2).replace("\\\\", "\\").replace("\\", "/")
            line = '%s"%s"%s%s' % (m.group(1), value, m.group(3) or "", ended)
        out.append(line)
    return "".join(out)


def explain_toml_error(path: Path, exc: Exception, text: str) -> str:
    """A config error the user can act on: file, line, likely cause, and an example."""
    msg = str(exc)
    loc = _TOML_LOC.search(msg)
    line_no = int(loc.group(1)) if loc else None
    col = int(loc.group(2)) if loc else None
    lines = text.splitlines()
    snippet = ""
    if line_no and 1 <= line_no <= len(lines):
        lo = max(1, line_no - 1)
        hi = min(len(lines), line_no + 1)
        snippet = "\n".join("  %d: %s" % (n, lines[n - 1]) for n in range(lo, hi + 1))
        where = "line %d, column %d" % (line_no, col or 0)
    else:
        where = "the file"

    low = msg.lower()
    if "invalid hex" in low or "unicode escape" in low or "unknown escape" in low or "escape" in low:
        cause = (
            "A Windows path in double quotes used backslashes. TOML treats \\ as an "
            "escape, so C:\\Users breaks (\\U is a unicode escape)."
        )
    elif "illegal character" in low and "\\n" in msg:
        cause = (
            "A string on that line is missing its closing quote, so the line break "
            "was read as part of the value. This often happens if Enter was pressed "
            "before the closing \"."
        )
    elif "unterminated" in low or "never closed" in low or "end of file" in low:
        cause = "A string was opened with a quote and never closed."
    elif "expected '='" in low:
        cause = (
            "That line is not a valid setting. A leftover quote at the start of "
            "the line (from a path on the line above) is a common cause. Each "
            "setting must be on its own line."
        )
    elif "duplicate" in low:
        cause = "The same key is set twice in that section."
    else:
        cause = "The file is not valid TOML."

    example = (
        "Each setting goes on its own line. Write paths with forward slashes, or "
        "use single quotes so backslashes are kept as-is:\n"
        '  path = "C:/Users/Owner/Downloads/q512-win64-9d14d23/q512-win64-9d14d23/my.q5w"\n'
        "  path = 'C:\\Users\\Owner\\Downloads\\q512-win64-9d14d23\\q512-win64-9d14d23\\my.q5w'\n"
        '  network = "mainnet"'
    )
    head = "could not read %s (%s): %s" % (path, where, msg)
    if snippet:
        return "%s\n%s\n\n%s\n\n%s" % (head, snippet, cause, example)
    return "%s\n\n%s\n\n%s" % (head, cause, example)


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


def _looks_like_q512_dir(folder: Path) -> bool:
    return folder.is_dir() and any(
        (folder / name).exists()
        for name in (WALLET_NAME, "q512.conf", "q512d", "q512d.exe",
                     "q512-wallet", "q512-wallet.exe")
    )


def discover_q512_dirs(start: Path) -> list[Path]:
    """Q512 folders next to ``start`` (the QBot folder) or one level up."""
    roots, seen, found = [], set(), []
    for root in (start.parent, start.parent.parent):
        if root not in seen:
            seen.add(root)
            roots.append(root)
    for root in roots:
        for pat in Q512_DIR_GLOBS:
            for folder in sorted(root.glob(pat)):
                if not folder.is_dir():
                    continue
                if _looks_like_q512_dir(folder):
                    found.append(folder.resolve())
                # Nested zip layout: q512-win64-<id>/q512-win64-<id>/
                if pat != "Q512":
                    for inner in sorted(folder.glob(pat)):
                        if inner.is_dir() and _looks_like_q512_dir(inner):
                            found.append(inner.resolve())
    uniq, have = [], set()
    for p in found:
        if p not in have:
            have.add(p)
            uniq.append(p)
    return uniq


def discover_wallet(start: Path, q512_folder: Path | None = None) -> Path | None:
    """Find my.q5w: the configured Q512 folder, then auto-detected installs."""
    if q512_folder is not None:
        candidate = q512_folder / WALLET_NAME
        if candidate.is_file():
            return candidate
    found = []
    for folder in discover_q512_dirs(start):
        candidate = folder / WALLET_NAME
        if candidate.is_file():
            found.append(candidate)
    if not found:
        # A wallet sitting in a matching folder even if it has no q512.conf yet.
        roots = [start.parent]
        if start.parent.parent != start.parent:
            roots.append(start.parent.parent)
        for root in roots:
            for pat in ("q512-win64-*", "q512-linux64-*"):
                for folder in sorted(root.glob(pat)):
                    p = folder / WALLET_NAME
                    if p.is_file():
                        found.append(p.resolve())
                    for inner in sorted(folder.glob(pat)):
                        p = inner / WALLET_NAME
                        if p.is_file():
                            found.append(p.resolve())
    uniq, have = [], set()
    for p in found:
        r = p.resolve()
        if r not in have:
            have.add(r)
            uniq.append(r)
    if not uniq:
        return None

    def score(p: Path):
        return (not (p.parent / "q512.conf").is_file(), len(p.parts), str(p).lower())
    uniq.sort(key=score)
    return uniq[0]


def _parse_toml_file(cfg: Path) -> dict:
    try:
        raw = cfg.read_bytes()
    except OSError as exc:
        raise ConfigError("could not read %s: %s" % (cfg, exc)) from exc
    text = raw.decode("utf-8-sig", errors="replace")
    softened = soften_windows_paths(text)
    try:
        return tomllib.loads(softened)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(explain_toml_error(cfg, exc, text)) from exc


def _apply_data(settings: Settings, data: dict) -> None:
    for name in data:
        if name not in ("model", "node", "wallet", "tools", "web"):
            raise ConfigError("unknown section [%s]" % name)
        if not isinstance(data[name], dict):
            raise ConfigError("[%s] must be a table" % name)
        _apply(getattr(settings, name), data[name], name)


def load(path: str | None = None) -> Settings:
    """Load settings. ``path`` or $QBOT_CONFIG or the default file."""
    settings = Settings()
    explicit = path or os.environ.get("QBOT_CONFIG")
    cfg = Path(explicit).expanduser() if explicit else default_config_path()
    if cfg.is_file():
        _apply_data(settings, _parse_toml_file(cfg))
        settings.source = str(cfg)
    elif explicit:
        raise ConfigError("config file not found: %s" % cfg)
    finish(settings)
    validate(settings)
    return settings


def apply_profile(settings: Settings, name: str) -> None:
    """Overlay ``profiles/NAME.toml``, or an explicit path, on top of current settings."""
    given = Path(name).expanduser()
    if given.suffix.lower() == ".toml" and given.is_file():
        path = given
    else:
        path = profiles_dir() / (given.stem + ".toml")
        if not path.is_file():
            raise ConfigError("profile not found: %s (looked for %s)" % (name, path))
    _apply_data(settings, _parse_toml_file(path))
    settings.notes.append("profile %s" % path)
    if settings.source == "built-in defaults":
        settings.source = str(path)
    elif " + profile " not in settings.source:
        settings.source = "%s + profile %s" % (settings.source, path.name)
    finish(settings)
    validate(settings)


def finish(s: Settings) -> None:
    """Resolve relative paths, find a sibling Q512 folder, and auto-detect the wallet."""
    if s.node.q512_folder:
        s.node.q512_folder = normalize_cfg_path(s.node.q512_folder)
    if s.node.conf:
        s.node.conf = normalize_cfg_path(s.node.conf)
    if s.wallet.path:
        s.wallet.path = normalize_cfg_path(s.wallet.path)
    if s.model.path:
        s.model.path = normalize_cfg_path(s.model.path)

    folder = resolve(s.node.q512_folder) if s.node.q512_folder else None
    if folder is not None and not folder.is_dir():
        folder = None
    if folder is None:
        found = discover_q512_dirs(app_dir())
        if found:
            folder = found[0]
            s.node.q512_folder = str(folder)
            s.notes.append("Q512 folder %s" % folder)

    if s.node.rpc_port == 0:
        conf = resolve(s.node.conf) if s.node.conf else (folder / "q512.conf" if folder else None)
        port = read_rpcport_from_conf(conf) if conf else None
        s.node.rpc_port = port or 51213
        if port:
            s.notes.append("RPC port %d from %s" % (port, conf))
    if s.wallet.path:
        s.wallet.path = str(resolve(s.wallet.path))
    elif not s.wallet.address:
        wallet = discover_wallet(app_dir(), folder)
        if wallet is not None:
            s.wallet.path = str(wallet)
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
