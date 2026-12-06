"""One chat session: the model with tools first, the rule bot as fallback.

The model sees tool descriptions in Qwen2.5's native format and asks for a
tool with ``<tool_call>{"name": ..., "arguments": {...}}</tool_call>``.
The session runs the call through the ``ToolRegistry`` and returns the
result in a ``<tool_response>`` block, up to ``MAX_TOOL_ROUNDS`` per turn.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from typing import Callable

from .tools.base import ToolRegistry

MAX_TOOL_ROUNDS = 3
PROMPT_SLACK = 32
MIN_REPLY_TOKENS = 128
TURN_DEADLINE = 180.0
SHORT_REPLY = 1500
TOOL_TAG = "<tool_call>"
TOOL_CALL_RE = re.compile(r"<tool_call>\s*(\{.*?\})\s*(?:</tool_call>|$)", re.S)
NAME_ARGS_RE = re.compile(
    r'"name"\s*:\s*"[^"]+"\s*,\s*"(?:arguments|parameters)"\s*:', re.S)
FORCE_TEXT = ("The previous tool call failed or was invalid. Do not call any "
              "tool. Answer the user in plain text now, with no JSON.")

SYSTEM_PROMPT = (
    "You are QBot, a helpful assistant running offline on the user's own "
    "computer next to their Q512 node. Q512 is a CPU-mined, post-quantum cryptocurrency. "
    "Answer clearly and briefly; give complete code when asked. "
    "Use the tools for anything about the user's node, chain or wallet, and never invent "
    "numbers. For subsidy, supply, emission, block-reward or tail questions, call "
    "supply_schedule (no node needed; omit height for the totals when the 1 Q512 tail "
    "starts). Do not call block_info or any node tool for those questions. "
    "Q512 consensus, for context: 120-second blocks; 25 Q512 reward reduced by "
    "floor(previous * 4 / 5) in base units (1 Q512 = 100000000) every 262,800 blocks "
    "(about one year); a 1 Q512 tail from height 3,942,000 (epoch 15); scheduled issuance "
    "before the tail (heights 0 through 3,941,999) is 3,169,419,336,403,200 base units "
    "(31,694,193.36403200 Q512), including the unclaimed height-0 subsidy of 25 Q512; "
    "genesis claims 0, so coins actually produced before the tail are "
    "31,694,168.36403200 Q512 (3,169,416,836,403,200 base units). Always state that "
    "produced-before-tail total when the user asks about supply, total issuance, or "
    "the tail. The tail then adds 262,800 Q512 a year; "
    "100-block coinbase maturity; ASERT difficulty with a 3600-second (one-hour) "
    "half-life after a 3-block bootstrap; 2 MiB maximum block size; ML-DSA-87 signatures; "
    "ML-KEM-1024 cargo of up to 512 bytes; no premine. Still use supply_schedule rather "
    "than doing the arithmetic yourself. "
    "When asked to make an HTML tool page, reply with one complete ```html code "
    "block (inline CSS and JavaScript, no external libraries) that reads data with "
    "fetch('/api/<tool name>'), which returns JSON {\"ok\": true, \"result\": {...}}; the user "
    "saves it with /save. You can only read: you cannot send coins, mine, change settings or see "
    "passwords or private keys. If a tool reports an error, explain it plainly. "
    "If you are not sure, say so. Never show a raw tool-call JSON object as your answer."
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



def looks_like_tool_call(text: str) -> bool:
    """True if this reply should be treated as a tool call, never printed."""
    s = text.lstrip()
    if not s:
        return False
    if s.startswith("<tool_call>") or s.startswith("```json"):
        return True
    if s.startswith("```") and not s.startswith(("```html", "```css", "```js", "```javascript")):
        body = s[3:].lstrip()
        if body.startswith(("json", "{")) or body.lstrip().startswith("{"):
            return True
    if s.startswith("{") and NAME_ARGS_RE.search(s[:SHORT_REPLY]):
        return True
    if len(text) <= SHORT_REPLY and "```html" not in text and NAME_ARGS_RE.search(text):
        return True
    return False


def parse_tool_calls(text: str, known: set[str] | None = None) -> list[tuple[str, dict]]:
    """Tool calls in a model reply.

    The native form is ``<tool_call>{...}</tool_call>``. Some models instead
    reply with bare or fenced JSON. A short reply whose main content is a
    name/arguments object is treated as a call even if the name is unknown
    (the registry then returns a short error). Longer code answers that
    happen to contain JSON, such as an HTML page, are left alone.
    """
    calls = []
    for match in TOOL_CALL_RE.finditer(text):
        try:
            call = _call_from_obj(json.loads(match.group(1)))
        except ValueError:
            call = None
        calls.append(call or ("", {"_raw": match.group(1)[:200]}))
    if calls:
        return calls
    if known is None:
        return []
    objs, rest = _json_objects(text)
    rest = re.sub(r"```(?:json)?|</?[A-Za-z_]+>", "", rest).strip()
    parsed = [_call_from_obj(o) for o in objs]
    if objs and not rest and all(c and c[0] for c in parsed):
        return parsed  # type: ignore[return-value]
    leading = _leading_calls(text, known)
    if leading:
        return leading
    if looks_like_tool_call(text):
        found = [c for c in parsed if c and c[0]]
        if found:
            return found  # type: ignore[return-value]
        return [("", {"_raw": text.strip()[:200]})]
    return []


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
        # A named call counts even if the tool is unknown (failed call).
        if not call or not call[0]:
            break
        calls.append(call)
        pos = _FENCE_CLOSE.match(text, end).end()
    return calls


class StreamFilter:
    """Buffer the start of a reply; never print a tool-call payload."""

    def __init__(self, emit: Callable[[str], None] | None,
                 on_hold: Callable[..., None] | None = None,
                 uses_node: Callable[[str], bool] | None = None):
        self.emit = emit
        self.on_hold = on_hold
        self.uses_node = uses_node or (lambda _name: False)
        self.held = ""
        self.blocked = False
        self.decided = False
        self.emitted = ""
        self._held_signaled = False

    def _hold_label(self) -> str:
        found = re.search(r'"name"\s*:\s*"([^"]+)"', self.held)
        if found and self.uses_node(found.group(1)):
            return "checking node..."
        return "checking..."

    def _signal_hold(self) -> None:
        # Wait until the tool name is visible so a local tool is not labelled
        # as a node call. _model_turn also signals once calls are parsed.
        if self.on_hold and not self._held_signaled:
            if not re.search(r'"name"\s*:\s*"[^"]+"', self.held):
                return
            self._held_signaled = True
            label = self._hold_label()
            try:
                self.on_hold(label)
            except TypeError:
                self.on_hold()

    def _classify(self, text: str) -> str | None:
        """'tool', 'prose', or None if we still need more text."""
        s = text.lstrip()
        if not s:
            return None
        if looks_like_tool_call(text):
            return "tool"
        if s.startswith("<tool") or s.startswith("```") or s.startswith("{"):
            if len(s) < 24 and "\n" not in s[1:]:
                return None
            if looks_like_tool_call(text):
                return "tool"
            if s.startswith("{") or s.startswith("```"):
                return None
        if s[0].isalpha() or s[0] in "\"'*#-" or len(s) >= 8:
            if NAME_ARGS_RE.search(s) and len(text) <= SHORT_REPLY and "```html" not in text:
                return "tool"
            return "prose"
        return None

    def feed(self, piece: str) -> None:
        if self.blocked:
            if piece:
                self.held += piece
                self._signal_hold()
            return
        text = self.held + piece
        if not self.decided:
            kind = self._classify(text)
            if kind == "tool":
                self.held, self.blocked = text, True
                self._signal_hold()
                return
            if kind is None:
                self.held = text
                head = text.lstrip()
                if head[:1] in "{<" or head.startswith("```"):
                    self._signal_hold()
                return
            self.decided = True
            self.held = text
        if self.emit is None:
            self.held = ""
            return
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
        if is_tool_call or self.blocked or looks_like_tool_call(self.held):
            self.held = ""
            self.blocked = True
            return
        if self.held and self.emit is not None:
            self._out(self.held)
        self.held = ""

    def _out(self, text: str) -> None:
        if text and self.emit is not None:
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
    (re.compile(r"\b(when the (1|one)[- ]coin tail|1[- ]coin tail starts|tail starts|"
                r"supply at|total (scheduled )?(supply|issuance)|coins will be produced|"
                r"how many coins (will be )?(produced|issued)|block reward|subsidy schedule|"
                r"emission schedule)\b", re.I), "supply_schedule"),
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
    if name == "supply_schedule":
        from .emission import grouped, pre_tail_produced_sentence
        lead = r.get("say") or pre_tail_produced_sentence()
        if "height" in r:
            return (
                "%s At height %s the subsidy is %s. Scheduled issuance for heights "
                "[0, %s) is %s base units (%s). Spendable issuance at that height "
                "is %s base units (%s), because genesis claims 0 of its scheduled "
                "25 Q512."
                % (lead, grouped(r["height"]), r["subsidy"], grouped(r["height"]),
                   grouped(r["scheduled_issuance_before_height_base_units"]),
                   r["scheduled_issuance_before_height"],
                   grouped(r["spendable_issuance_before_height_base_units"]),
                   r["spendable_issuance_before_height"]))
        return (
            "%s Scheduled issuance for heights 0 through 3,941,999 is %s base "
            "units (%s), including the unclaimed height-0 subsidy of 25 Q512. "
            "The tail then adds %s a year."
            % (lead,
               grouped(r["pre_tail_scheduled_base_units"]), r["pre_tail_scheduled"],
               r["tail_per_year"]))
    return json.dumps(r, indent=2)


# Questions about the schedule totals, not about a wallet balance.
SUPPLY_TOTAL_RE = re.compile(
    r"\b(when the (1|one)[- ]coin tail|1[- ]coin tail starts|tail starts|"
    r"supply at|total (scheduled )?(supply|issuance)|coins will be produced|"
    r"how many coins (will be )?(produced|issued)|block reward|subsidy schedule|"
    r"emission schedule)\b", re.I)
# 31,694,168 with or without separators (the produced-before-tail integer).
PRODUCED_BEFORE_TAIL_RE = re.compile(r"31,?694,?168")


def ensure_pre_tail_total(question: str, answer: str) -> str:
    """If this is a supply/total/tail question, make sure the produced total is in the answer."""
    if not SUPPLY_TOTAL_RE.search(question or ""):
        return answer
    if PRODUCED_BEFORE_TAIL_RE.search(answer or ""):
        return answer
    from .emission import pre_tail_produced_sentence
    line = pre_tail_produced_sentence()
    if (answer or "").strip():
        return answer.rstrip() + "\n" + line
    return line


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
            on_hold: Callable[..., None] | None = None) -> Reply:
        reply = self._ask(text, emit, on_hold)
        filled = ensure_pre_tail_total(text, reply.text)
        if filled != reply.text:
            extra = filled[len(reply.text):] if filled.startswith(reply.text) else "\n" + filled
            if not extra.startswith("\n"):
                extra = "\n" + extra
            if emit and reply.streamed:
                emit(extra)
            reply = Reply(filled, reply.source, streamed=reply.streamed,
                          cut_off=reply.cut_off, note=reply.note)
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
        deadline = time.perf_counter() + TURN_DEADLINE
        known = set(self.registry.names())
        force_text = False
        for _round in range(MAX_TOOL_ROUNDS + 1):
            if time.perf_counter() > deadline:
                visible = "I had to stop: the reply took too long."
                self.history.extend(turn + [{"role": "assistant", "content": visible}])
                return Reply(visible, "model", streamed=streamed, cut_off=True)
            messages, limit = self._messages(turn)
            filt = StreamFilter(None if force_text else emit, on_hold=on_hold,
                                uses_node=self.registry.uses_node)
            out, finish = self.model.complete(messages, limit, self.temperature, self.timeout,
                                              on_text=filt.feed)
            calls = parse_tool_calls(out, known)
            is_call = bool(calls) or looks_like_tool_call(out)
            if force_text:
                is_call = False
                calls = []
            filt.finish(is_tool_call=is_call)
            streamed = streamed or bool(filt.emitted)
            if not calls or _round == MAX_TOOL_ROUNDS or force_text:
                if looks_like_tool_call(out) and force_text:
                    visible = "I couldn't finish that tool call."
                elif looks_like_tool_call(out):
                    visible = "I tried to use a tool I couldn't run, and I shouldn't dump that JSON here."
                else:
                    visible = out.split(TOOL_TAG)[0].strip() or out.strip()
                    if looks_like_tool_call(visible):
                        visible = "I shouldn't show a raw tool call as the answer."
                turn.append({"role": "assistant", "content": visible})
                self.history.extend(turn)
                return Reply(visible, "model", streamed=bool(filt.emitted),
                             cut_off=finish in ("length", "stalled"))
            turn.append({"role": "assistant", "content": out.strip()})
            if on_hold:
                label = ("checking node..."
                         if any(self.registry.uses_node(n) for n, _ in calls)
                         else "checking...")
                try:
                    on_hold(label)
                except TypeError:
                    on_hold()
            responses = []
            failed = False
            for name, args in calls:
                outcome = self.registry.call(name, args)
                if not outcome.get("ok"):
                    failed = True
                body = ToolRegistry.render(outcome)
                if name == "supply_schedule" and outcome.get("ok"):
                    body = format_result(name, outcome) + "\n" + body
                responses.append("<tool_response>\n%s\n</tool_response>" % body)
            turn.append({"role": "user", "content": "\n".join(responses)})
            if failed:
                turn.append({"role": "user", "content": FORCE_TEXT})
                force_text = True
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
