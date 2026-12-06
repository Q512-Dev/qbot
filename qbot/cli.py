"""Command line: start-up checks, the local tool server, the chat and one-shot mode."""
from __future__ import annotations

import argparse
import logging
import logging.handlers
import sys
import time
import webbrowser

from . import APP_NAME, __version__, config, hardware, models
from .agent import Session
from .engine import LocalModel, ModelError
from .fallback import RuleBot
from .paths import app_dir, logs_dir, models_dir, prompts_dir, tools_dir
from .textfmt import StreamMarkdown, strip_markdown
from .savefile import save
from .tools import build_registry

USER_PREFIX = "you: "
BOT_PREFIX = "qbot: "
CUT_OFF_NOTE = '[reply cut off; type "continue" for more]'
log_file = logging.getLogger("qbot")

HELP = """Commands:
  /status     node height, peers and sync state     /balance   wallet balance
  /peers      connected peers                        /mining    mining readiness
  /address    your receive address                   /activity  recent wallet transactions
  /cargokey   print your full cargo public key       /tools     tools the AI can use
  /save NAME  save the code from the last reply to tools/NAME (/save! NAME overwrites)
  /prompt NAME  send prompts/NAME.txt as your message (/prompt alone lists them)
  /web        show the address of the HTML tools     /reset     new conversation
  /exit       quit (Ctrl+D works too)
Type "continue" if a reply was cut off. QBot can read your node and wallet;
it cannot send coins, mine, or see your password."""

SLASH_TOOLS = {"/status": "node_status", "/balance": "wallet_balance", "/peers": "peer_list",
               "/mining": "mining_status", "/address": "wallet_address",
               "/activity": "wallet_recent_activity", "/version": "node_version"}


def log(msg: str = "") -> None:
    print(msg, file=sys.stderr, flush=True)
    log_file.info(msg)


def setup_file_log() -> None:
    """logs/qbot.log inside the QBot folder: start-up and web requests, never chat text."""
    try:
        logs_dir().mkdir(exist_ok=True)
        handler = logging.handlers.RotatingFileHandler(
            logs_dir() / "qbot.log", maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    except OSError:
        return
    handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
    log_file.addHandler(handler)
    log_file.setLevel(logging.INFO)
    log_file.propagate = False


def maybe_pause(code: int) -> int:
    """On Windows, wait for Enter after a fatal error so a double-clicked window stays open."""
    if code and sys.platform == "win32" and sys.stdin.isatty():
        try:
            input("Press Enter to close this window.")
        except (EOFError, KeyboardInterrupt):
            print()
    return code


def parse_args(argv):
    p = argparse.ArgumentParser(
        prog=APP_NAME,
        description="QBot: a local CPU AI helper for your Q512 node, with HTML tools and "
                    "rule-based PyBot as a fallback.",
        epilog="Settings come from qbot.toml in the QBot folder; flags override it.")
    p.add_argument("-p", "--prompt", metavar="TEXT", help="answer one message and exit")
    p.add_argument("-c", "--config", metavar="FILE", help="settings file to use")
    p.add_argument("--profile", metavar="NAME",
                   help="overlay profiles/NAME.toml (or a .toml path) on top of qbot.toml; "
                        "wallet and node settings in qbot.toml are kept")
    p.add_argument("--model", metavar="GGUF", help="model file (overrides [model] path)")
    p.add_argument("--rules-only", action="store_true",
                   help="skip the model; use rule-based PyBot (node commands still work)")
    p.add_argument("--threads", type=int, metavar="N", help="CPU threads for the model")
    p.add_argument("--gpu-layers", type=int, metavar="N", dest="gpu_layers",
                   help="layers to offload to a GPU (-1 = all; needs a GPU build of "
                        "llama-cpp-python; default 0 = CPU)")
    p.add_argument("--ctx", type=int, metavar="N", help="context window in tokens")
    p.add_argument("--rpc-port", type=int, metavar="PORT", help="q512d RPC port (default 51213)")
    p.add_argument("--wallet", metavar="FILE", help="wallet file to read (no password needed)")
    p.add_argument("--web-port", type=int, metavar="PORT", help="port for the HTML tools")
    p.add_argument("--no-web", action="store_true", help="don't start the HTML tool server")
    p.add_argument("--no-browser", action="store_true", help="don't open the dashboard")
    p.add_argument("--serve", action="store_true",
                   help="only run the HTML tool server (no model, no chat)")
    p.add_argument("--get-model", nargs="?", const="default", metavar="NAME",
                   help="download and verify a model into models/, then exit "
                        "(default, lowram, or bigbox)")
    p.add_argument("--check", action="store_true",
                   help="print hardware, model and node checks, then exit")
    p.add_argument("-v", "--verbose", action="store_true", help="show where each reply came from")
    p.add_argument("--version", action="version", version="%s %s" % (APP_NAME, __version__))
    return p.parse_args(argv)


def apply_flags(s: config.Settings, a) -> None:
    if a.model:
        s.model.path = str(config.resolve(a.model))
        if s.model.mode == "auto":
            s.model.mode = "model"
    if a.rules_only:
        s.model.mode = "rules"
    if a.threads:
        s.model.threads = a.threads
    if a.ctx:
        s.model.ctx = a.ctx
    if a.gpu_layers is not None:
        s.model.gpu_layers = a.gpu_layers
    if a.rpc_port:
        s.node.rpc_port = a.rpc_port
    if a.wallet:
        s.wallet.path = str(config.resolve(a.wallet))
    if a.web_port:
        s.web.port = a.web_port
    if a.no_web:
        s.web.enabled = False
    if a.no_browser:
        s.web.open_browser = False
    config.validate(s)


def plan_model(s: config.Settings, hw: hardware.Hardware):
    """Decide whether to load a model. Returns (path or None, n_ctx, message)."""
    tier = hardware.pick_tier(hw, s.model.min_ram_gb)
    if s.model.mode == "rules":
        return None, 0, "Rules-only mode (set in qbot.toml or --rules-only)."
    if s.model.mode == "auto" and not tier.use_model:
        return None, 0, ("This computer has %s. Running the rule-based PyBot only; node "
                         "commands such as /status and /balance and the HTML tools still work. "
                         "(Set [model] mode = \"model\" to try anyway.)" % tier.reason)
    path, note = models.resolve(s.model.path, models_dir())
    if path is None:
        return None, 0, ("No model loaded: %s. Run get-model.bat / get-model.sh (or %s "
                         "--get-model) to download the default model. Using rule-based PyBot "
                         "for now." % (note, APP_NAME))
    n_ctx = s.model.ctx or tier.n_ctx or 4096
    return path, n_ctx, "Model: %s (%s; tier %s, %s)" % (path.name, note, tier.name, tier.reason)


def check(s: config.Settings, hw: hardware.Hardware, registry) -> int:
    log("%s %s in %s" % (APP_NAME, __version__, app_dir()))
    log("Settings: %s" % s.source)
    for note in s.notes:
        log("  found " + note)
    ram = "%.1f GB" % hw.total_ram_gib if hw.total_ram_gib else "unknown"
    log("Hardware: %s RAM, %d cores -> %d model threads" % (
        ram, hw.logical_cores, s.model.threads or hardware.default_threads(hw)))
    path, n_ctx, msg = plan_model(s, hw)
    log(msg)
    if path is not None:
        log("Context: %d tokens, GPU layers: %d" % (n_ctx, s.model.gpu_layers))
    log("Node RPC: %s:%d" % (s.node.rpc_host, s.node.rpc_port))
    if "node_status" in registry.names():
        log("  " + Session(registry, None).run_tool("node_status"))
    log("Wallet: %s" % (s.wallet.address or s.wallet.path or "not set ([wallet] in qbot.toml)"))
    if s.wallet.path or s.wallet.address:
        log("  " + Session(registry, None).run_tool("wallet_address"))
    log("Tools (read-only): %s" % (", ".join(registry.names()) or "disabled"))
    log("HTML tools: %s on 127.0.0.1:%d" % ("enabled" if s.web.enabled else "disabled", s.web.port))
    return 0


def start_web(s: config.Settings, registry):
    """Start the tool server on the configured port (or the next free one of ten)."""
    from .web import ToolServer
    for port in range(s.web.port, s.web.port + 10):
        try:
            return ToolServer(registry, tools_dir(), port, log=log_file.info).start()
        except OSError:
            continue
    log("Couldn't start the HTML tool server: ports %d-%d are busy." % (s.web.port, s.web.port + 9))
    return None


def banner(model, startup_msg: str, web_url: str | None) -> None:
    print("QBot %s - a local AI for your Q512 node." % __version__)
    if model is not None:
        where = ("%d GPU layers" % model.gpu_layers if model.gpu_layers
                 else "%d CPU threads" % model.threads)
        print("Model: %s (%s, %d-token context), offline." % (model.path.name, where, model.n_ctx))
    else:
        print(startup_msg)
    if web_url:
        print("Dashboard and HTML tools: %s" % web_url)
    print("Read-only: it can check your node and wallet but cannot send coins or see "
          "passwords.\nType /help for commands, /exit to quit.\n")


def main(argv=None) -> int:
    try:
        return maybe_pause(_main(argv))
    except SystemExit as exc:
        code = 0 if exc.code is None else (exc.code if isinstance(exc.code, int) else 1)
        if code:
            return maybe_pause(code)
        raise
    except Exception as exc:  # noqa: BLE001 - last resort so the window stays open
        log("QBot failed to start: %s" % exc)
        return maybe_pause(1)


def _main(argv=None) -> int:
    args = parse_args(argv)
    setup_file_log()
    try:
        settings = config.load(args.config)
        if args.profile:
            config.apply_profile(settings, args.profile)
        apply_flags(settings, args)
    except config.ConfigError as exc:
        log("Config error: %s" % exc)
        return 2
    if args.get_model:
        try:
            models.download_default(models_dir(), models.lookup_model(args.get_model))
        except ValueError as exc:
            log("%s" % exc)
            return 2
        except (OSError, RuntimeError) as exc:
            log("Download failed: %s" % exc)
            return 1
        return 0

    hw = hardware.detect()
    registry, q512 = build_registry(settings)
    if args.check:
        return check(settings, hw, registry)
    log_file.info("start %s %s in %s; node %s:%d", APP_NAME, __version__, app_dir(),
                  settings.node.rpc_host, settings.node.rpc_port)

    interactive = args.prompt is None and sys.stdin.isatty()
    web = None
    if settings.web.enabled and (interactive or args.serve):
        web = start_web(settings, registry)
    web_url = web.url(settings.web.start_page) if web else None
    if args.serve:
        if web is None:
            return 1
        print("Serving HTML tools at %s (Ctrl+C to stop)." % web_url, flush=True)
        if settings.web.open_browser:
            webbrowser.open(web_url)
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            return 0

    path, n_ctx, startup_msg = plan_model(settings, hw)
    model = None
    if path is not None:
        threads = settings.model.threads or hardware.default_threads(hw)
        log("Loading %s ..." % path.name)
        t0 = time.perf_counter()
        try:
            model = LocalModel.load(path, n_ctx, threads, settings.model.gpu_layers)
            log("Model ready in %.1f s." % (time.perf_counter() - t0))
        except ModelError as exc:
            startup_msg = "Could not load the model (%s). Using rule-based PyBot." % exc
            log(startup_msg)
    else:
        log(startup_msg)

    session = Session(registry, RuleBot(), model, settings.model.temperature,
                      settings.model.timeout, settings.model.max_tokens)
    if args.prompt is not None:
        return one_turn(session, args.prompt, args.verbose, stream=sys.stdout.isatty())
    if not interactive:
        for line in sys.stdin:
            text = line.rstrip("\r\n")
            if text.strip().lower().startswith("/prompt"):
                prompt, msg = load_prompt(text.strip()[7:])
                log(msg)
                if prompt:
                    one_turn(session, prompt, args.verbose, stream=False)
                continue
            out = command_reply(session, q512, text.strip(), web_url)
            if out is not None:
                print(out, flush=True)
            elif text.strip():
                one_turn(session, text, args.verbose, stream=False)
        return 0
    if web_url and settings.web.open_browser:
        try:
            webbrowser.open(web_url)
        except Exception:  # noqa: BLE001 - no browser is fine
            pass
    return chat(session, q512, model, startup_msg, args.verbose, web_url)


def one_turn(session: Session, text: str, verbose: bool, stream: bool) -> int:
    t0 = time.perf_counter()
    status = {"shown": False}
    md = StreamMarkdown(lambda s: (sys.stdout.write(s), sys.stdout.flush())) if stream else None

    def emit(piece: str) -> None:
        if status["shown"]:
            sys.stdout.write("qbot: ")
            sys.stdout.flush()
            status["shown"] = False
        md.feed(piece)

    def on_hold(label: str = "checking...") -> None:
        if stream and not status["shown"]:
            # Own line, so a later answer cannot overwrite it mid-word.
            # "checking node..." only when a tool actually talks to the node.
            if label not in ("checking node...", "checking..."):
                label = "checking..."
            sys.stdout.write(label + "\n")
            sys.stdout.flush()
            status["shown"] = True

    reply = session.ask(text, emit if stream else None, on_hold=on_hold if stream else None)
    if stream:
        if status["shown"]:
            sys.stdout.write("qbot: ")
            sys.stdout.flush()
            status["shown"] = False
        if md:
            md.finish()
        if not reply.streamed:
            print(strip_markdown(reply.text), flush=True)
        else:
            print(flush=True)
    else:
        print(strip_markdown(reply.text), flush=True)
    if reply.cut_off:
        log(CUT_OFF_NOTE)
    if reply.note:
        log("[%s]" % reply.note)
    if verbose:
        log("[%s | %.0f ms]" % (reply.source, (time.perf_counter() - t0) * 1000))
    return 0


def load_prompt(arg: str) -> tuple[str | None, str]:
    """(prompt text or None, message). Only plain names from the prompts/ folder."""
    names = sorted(p.stem for p in prompts_dir().glob("*.txt"))
    name = arg.strip().removesuffix(".txt")
    if not name:
        return None, "Prompts: " + (", ".join(names) or "none") + ". Use /prompt NAME."
    if name not in names:
        return None, "No prompt called %s. Prompts: %s" % (name, ", ".join(names) or "none")
    text = (prompts_dir() / (name + ".txt")).read_text(encoding="utf-8")
    lines = [l for l in text.splitlines() if not l.startswith("#")]
    return " ".join(" ".join(lines).split()), "Sending prompts/%s.txt ..." % name


def command_reply(session: Session, q512, text: str, web_url: str | None = None) -> str | None:
    """Answer a slash command without the model, or return None if it isn't one."""
    cmd, _, arg = text.strip().partition(" ")
    cmd = cmd.lower()
    if cmd == "/help":
        return HELP
    if cmd == "/tools":
        return "The AI can use: %s" % (", ".join(session.registry.names()) or "nothing (tools off)")
    if cmd == "/web":
        return ("HTML tools: %s" % web_url) if web_url else "The HTML tool server is not running."
    if cmd in ("/save", "/save!"):
        return save(session.last_reply, arg, tools_dir(), overwrite=cmd == "/save!")
    if cmd == "/cargokey":
        try:
            w = q512._wallet()
        except Exception as exc:  # noqa: BLE001
            return "Couldn't read the wallet: %s" % exc
        return "Cargo public key (ML-KEM-1024, %d bytes):\n%s" % (
            len(w.cargo_public_key), w.cargo_public_key.hex())
    if cmd in SLASH_TOOLS:
        return BOT_PREFIX + session.run_tool(SLASH_TOOLS[cmd])
    return None


def chat(session: Session, q512, model, startup_msg: str, verbose: bool,
         web_url: str | None) -> int:
    try:
        import readline  # noqa: F401
    except ImportError:
        pass
    banner(model, startup_msg, web_url)
    while True:
        try:
            text = input(USER_PREFIX)
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        cmd = text.strip().lower()
        if not cmd:
            continue
        if cmd in ("/exit", "/quit", "/bye"):
            return 0
        if cmd == "/reset":
            session.reset()
            print("New conversation.\n")
            continue
        if cmd.startswith("/prompt"):
            prompt, msg = load_prompt(text.strip()[7:])
            print(msg + "\n")
            if not prompt:
                continue
            text = prompt
        else:
            out = command_reply(session, q512, text, web_url)
            if out is not None:
                print(out + "\n")
                continue
        sys.stdout.write(BOT_PREFIX)
        sys.stdout.flush()
        one_turn(session, text, verbose, stream=True)
        print()


if __name__ == "__main__":
    sys.exit(main())
