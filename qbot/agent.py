"""One chat session: the model with tools first, the rule bot as fallback.

The model sees tool descriptions in Qwen2.5's native format and asks for a
tool with ``<tool_call>{"name": ..., "arguments": {...}}</tool_call>``.
The session runs the call through the ``ToolRegistry`` and returns the
result in a ``<tool_response>`` block, up to ``MAX_TOOL_ROUNDS`` per turn.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Callable

from .tools.base import ToolRegistry

MAX_TOOL_ROUNDS = 4
PROMPT_SLACK = 32
MIN_REPLY_TOKENS = 128
TOOL_TAG = "<tool_call>"
TOOL_CALL_RE = re.compile(r"<tool_call>\s*(\{.*?\})\s*(?:</tool_call>|$)", re.S)

SYSTEM_PROMPT = (
    "You are QBot, a helpful assistant running offline on the user's own "
    "computer next to their Q512 node. Q512 is a CPU-mined, post-quantum cryptocurrency "
    "(ML-DSA-87 signatures, ML-KEM-1024 encrypted 'cargo' payloads of up to 512 bytes, "
    "about 2-minute blocks). Answer clearly and briefly; give complete code when asked. "
    "Use the tools for anything about the user's node, chain or wallet, and never invent "
    "numbers. When asked to make an HTML tool page, reply with one complete ```html code "
    "block (inline CSS and JavaScript, no external libraries) that reads data with "
    "fetch('/api/<tool name>'), which returns JSON {\"ok\": true, \"result\": {...}}; the user "
    "saves it with /save. You can only read: you cannot send coins, mine, change settings or see "
    "passwords or private keys. If a tool reports an error, explain it plainly. "
    "If you are not sure, say so."
)
CONTINUE_PROMPT = ("Please continue the previous answer exactly where you left off, "
                   "without repeating or apologising.")


def tools_block(schemas: list[dict]) -> str:
    lines = "\n".join(json.dumps(s, separators=(", ", ": ")) for s in schemas)
    return (
        "\n\n# Tools\n\nYou may call one or more functions to assist with the user query.\n\n"
        "You are provided with function signatures within <tools></tools> XML tags:\n"
        "<tools>\n" + lines + "\n</tools>\n\n"
        "For each function call, return a json object with function name and arguments "
        "within <tool_call></tool_call> XML tags:\n<tool_call>\n"
        '{"name": <function-name>, "arguments": <args-json-object>}\n</tool_call>\n'
        "When you call a tool, reply with only the <tool_call> block and wait for the result.")


def _call_from_obj(obj) -> tuple[str, dict] | None:
    if not isinstance(obj, dict) or not isinstance(obj.get("name"), str):
        return None
    args = obj.get("arguments", obj.get("parameters", {})) or {}
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except ValueError:
            args = {"_raw": args[:200]}
    return obj["name"], args if isinstance(args, dict) else {}


def _json_objects(text: str) -> tuple[list, str]:
    """All top-level JSON objects in ``text`` and what is left around them."""
    dec = json.JSONDecoder()
    found, rest, i = [], [], 0
    while i < len(text):
        if text[i] == "{":
            try:
                obj, end = dec.raw_decode(text, i)
                found.append(obj)
                i = end
                continue
            except ValueError:
                pass
        rest.append(text[i])
        i += 1
    return found, "".join(rest)


def parse_tool_calls(text: str, known: set[str] | None = None) -> list[tuple[str, dict]]:
    """Tool calls in a model reply.

    The native form is ``<tool_call>{...}</tool_call>``. Some models (the
    coder models included) instead reply with bare or fenced JSON objects;
    those count only when the whole reply is nothing but calls to known tools,
    so a code answer that happens to contain JSON is left alone.
    """
    calls = []
    for match in TOOL_CALL_RE.finditer(text):
        try:
            call = _call_from_obj(json.loads(match.group(1)))
        except ValueError:
            call = None
        calls.append(call or ("", {"_raw": match.group(1)[:200]}))
    if calls or not known:
        return calls
    objs, rest = _json_objects(text)
    rest = re.sub(r"```(?:json)?|</?[A-Za-z_]+>", "", rest).strip()
    parsed = [_call_from_obj(o) for o in objs]
    if objs and not rest and all(c and c[0] in known for c in parsed):
        return parsed  # type: ignore[return-value]
    # A reply that *opens* with calls and then rambles on (the 7B coder model
    # sometimes guesses the answer after its calls): run the calls, drop the guess.
    return _leading_calls(text, known)


_FENCE_OPEN = re.compile(r"\s*(?:```(?:json)?\s*|<tool_call>\s*)?")
_FENCE_CLOSE = re.compile(r"\s*(?:```|</tool_call>)?")


def _leading_calls(text: str, known: set[str]) -> list[tuple[str, dict]]:
    decoder = json.JSONDecoder()
    calls: list[tuple[str, dict]] = []
    pos = 0
    while True:
        m = _FENCE_OPEN.match(text, pos)
        start = m.end() if m else pos
        if start >= len(text) or text[start] != "{":
            break
        try:
            obj, end = decoder.raw_decode(text, start)
        except ValueError:
            break
        call = _call_from_obj(obj) if isinstance(obj, dict) else None
        if not call or call[0] not in known:
            break
        calls.append(call)
        pos = _FENCE_CLOSE.match(text, end).end()
    return calls


class StreamFilter:
    """Pass streamed text through, but swallow anything from ``<tool_call>`` on."""

    def __init__(self, emit: Callable[[str], None] | None,
                 on_hold: Callable[[], None] | None = None):
        self.emit = emit
        self.on_hold = on_hold
        self.held = ""
        self.blocked = False
        self.decided = False
        self.emitted = ""
        self._held_signaled = False

    def _signal_hold(self) -> None:
        if self.on_hold and not self._held_signaled:
            self._held_signaled = True
            self.on_hold()

    def feed(self, piece: str) -> None:
        if self.blocked:
            return
        if self.emit is None:
            # Don't buffer into self.held (finish() would try to emit it).
            peek = getattr(self, "_peek", "") + piece
            self._peek = peek[-64:]
            head = self._peek.lstrip()
            if head[:1] in "{`" or head.startswith("<tool"):
                self._signal_hold()
            return
        text = self.held + piece
        if not self.emitted:
            head = text.lstrip()
            if not head or (head[0] in "{`" and not self.decided):
                self.held = text  # might be a bare JSON tool call; decide at the end
                if head[:1] in "{`" or head.startswith("<tool"):
                    self._signal_hold()
                return
            self.decided = True
        idx = text.find(TOOL_TAG)
        if idx >= 0:
            self._out(text[:idx].rstrip())
            self.held, self.blocked = "", True
            self._signal_hold()
            return
        keep = 0
        for n in range(min(len(TOOL_TAG) - 1, len(text)), 0, -1):
            if TOOL_TAG.startswith(text[-n:]):
                keep = n
                break
        self._out(text[:len(text) - keep])
        self.held = text[len(text) - keep:]

    def finish(self, is_tool_call: bool = False) -> None:
        if not self.blocked and self.held and not is_tool_call:
            self._out(self.held)
        self.held = ""

    def _out(self, text: str) -> None:
        if text:
            self.emitted += text
            self.emit(text)


@dataclass
class Reply:
    text: str
    source: str           # "model", "rules", "tool"
    streamed: bool = False
    cut_off: bool = False
    note: str = ""        # e.g. why the fallback answered


# Plain-language node questions the rule bot cannot answer by itself.
INTENTS = [
    (re.compile(r"\b(my balance|wallet balance|what'?s my balance|how much q512|my coins)\b", re.I),
     "wallet_balance"),
    (re.compile(r"\b(my address|receive address|wallet address)\b", re.I), "wallet_address"),
    (re.compile(r"\b(peer list|my peers|connected peers|how many peers|node peers)\b", re.I),
     "peer_list"),
    (re.compile(r"\b(mining status|am i mining|mining ready|network difficulty)\b", re.I),
     "mining_status"),
    (re.compile(r"\b(node version|q512d version)\b", re.I), "node_version"),
    (re.compile(r"\b(block height|chain height|current height|synced|syncing|node status|"
                r"my node|chain status)\b", re.I), "node_status"),
]


def format_result(name: str, outcome: dict) -> str:
    """Human-readable text for a tool outcome (rules mode and slash commands)."""
    if not outcome.get("ok"):
        return "Couldn't run %s: %s" % (name, outcome.get("error"))
    r = outcome["result"]
    if name == "wallet_balance":
        return ("Wallet %s at height %s: %s spendable, %s still maturing, %s unconfirmed "
                "(%s unspent outputs)." % (r["address"], r["height"], r["spendable"],
                                           r["immature_or_locked"], r["unconfirmed"],
                                           r["unspent_outputs"]))
    if name == "node_status":
        return ("Node %s (%s): height %s, %s peer(s), %s%s." % (
            r.get("version"), r.get("commit"), r.get("height"), r.get("connections"),
            "synced" if r.get("synced") else "not synced",
            ", " + r["syncstatus"] if r.get("syncstatus") else ""))
    if name == "peer_list":
        peers = ", ".join("%s (height %s)" % (p.get("addr"), p.get("height")) for p in r["peers"])
        return "%d peer(s) connected%s" % (r["count"], (": " + peers) if peers else ".")
    if name == "mining_status":
        return ("Height %s, next block %s, difficulty bits %s, %s in mempool, mining %s." % (
            r["height"], r["next_height"], r["difficulty_bits"], r["mempool_transactions"],
            "ready" if r["mining_ready"] else "not ready"))
    if name == "wallet_address":
        return "Your address: %s" % r["address"]
    if name == "node_version":
        return "q512d %s (%s)" % (r.get("version"), r.get("commit"))
    return json.dumps(r, indent=2)


class Session:
    def __init__(self, registry: ToolRegistry, rules, model=None, temperature: float = 0.3,
                 timeout: float = 120.0, max_tokens: int = 0):
        self.registry, self.rules, self.model = registry, rules, model
        self.temperature, self.timeout, self.max_tokens = temperature, timeout, max_tokens
        self.history: list[dict] = []
        self.last_reply = ""

    # -- prompt building ---------------------------------------------------
    def system_message(self) -> dict:
        schemas = self.registry.schemas()
        return {"role": "system",
                "content": SYSTEM_PROMPT + (tools_block(schemas) if schemas else "")}

    def _messages(self, turn: list[dict]) -> tuple[list[dict], int]:
        """System + history + this turn, oldest history dropped to fit the context."""
        system = [self.system_message()]
        hist = list(self.history)
        ctx = self.model.n_ctx
        while hist and ctx - self.model.count_messages(system + hist + turn) - PROMPT_SLACK \
                < MIN_REPLY_TOKENS:
            del hist[:2]
        self.history[:] = hist
        room = max(1, ctx - self.model.count_messages(system + hist + turn) - PROMPT_SLACK)
        limit = min(self.max_tokens, room) if self.max_tokens else room
        return system + hist + turn, limit

    # -- turns -------------------------------------------------------------
    def ask(self, text: str, emit: Callable[[str], None] | None = None,
            on_hold: Callable[[], None] | None = None) -> Reply:
        reply = self._ask(text, emit, on_hold)
        if text.strip().lower() in ("continue", "/continue") and self.last_reply:
            self.last_reply += "\n" + reply.text
        else:
            self.last_reply = reply.text
        return reply

    def _ask(self, text: str, emit, on_hold=None) -> Reply:
        if text.strip().lower() in ("continue", "/continue"):
            text = CONTINUE_PROMPT
        if self.model is not None:
            try:
                return self._model_turn(text, emit, on_hold)
            except Exception as exc:  # noqa: BLE001 - any model failure -> rules
                reply = self._rules_turn(text)
                reply.note = "model failed (%s); answered by rule-based PyBot" % exc
                return reply
        return self._rules_turn(text)

    def _model_turn(self, text: str, emit, on_hold=None) -> Reply:
        turn = [{"role": "user", "content": text}]
        streamed = False
        for _round in range(MAX_TOOL_ROUNDS + 1):
            messages, limit = self._messages(turn)
            filt = StreamFilter(emit, on_hold=on_hold)
            out, finish = self.model.complete(messages, limit, self.temperature, self.timeout,
                                              on_text=filt.feed)
            calls = parse_tool_calls(out, set(self.registry.names()))
            filt.finish(is_tool_call=bool(calls))
            streamed = streamed or bool(filt.emitted)
            if not calls or _round == MAX_TOOL_ROUNDS:
                visible = out.split(TOOL_TAG)[0].strip() or out.strip()
                turn.append({"role": "assistant", "content": visible})
                self.history.extend(turn)
                return Reply(visible, "model", streamed=bool(filt.emitted),
                             cut_off=finish in ("length", "stalled"))
            turn.append({"role": "assistant", "content": out.strip()})
            responses = []
            for name, args in calls:
                outcome = self.registry.call(name, args)
                responses.append("<tool_response>\n%s\n</tool_response>"
                                 % ToolRegistry.render(outcome))
            turn.append({"role": "user", "content": "\n".join(responses)})
        raise RuntimeError("unreachable")

    def _rules_turn(self, text: str) -> Reply:
        names = set(self.registry.names())
        for pattern, tool in INTENTS:
            if tool in names and pattern.search(text):
                return Reply(format_result(tool, self.registry.call(tool)), "tool")
        return Reply(self.rules.reply(text), "rules")

    def run_tool(self, name: str, args: dict | None = None) -> str:
        return format_result(name, self.registry.call(name, args or {}))

    def reset(self) -> None:
        self.last_reply = ""
        self.history.clear()
        self.rules.reset()
