"""Chat routing with a fake model: tool calls, fallback and streaming."""
import json
import unittest

from qbot.agent import Session, StreamFilter, parse_tool_calls, ensure_pre_tail_total
from qbot.engine import ModelError
from qbot.tools import Tool, ToolRegistry


class FakeRules:
    def __init__(self):
        self.asked = []

    def reply(self, text):
        self.asked.append(text)
        return "rule reply"

    def reset(self):
        pass


class FakeModel:
    n_ctx = 4096

    def __init__(self, outputs, fail=False):
        self.outputs = list(outputs)
        self.fail = fail
        self.seen = []

    def count_messages(self, messages):
        return sum(len(m["content"]) // 4 + 8 for m in messages)

    def complete(self, messages, max_tokens, temperature, timeout, on_text=None):
        self.seen.append(messages)
        if self.fail:
            raise ModelError("boom")
        out = self.outputs.pop(0)
        for ch in out:
            if on_text:
                on_text(ch)
        return out, "stop"


def registry():
    reg = ToolRegistry()
    reg.register(Tool("node_status", "status", lambda: {"height": 42, "synced": True}))
    return reg


class SessionTests(unittest.TestCase):
    def test_tool_round_trip(self):
        model = FakeModel(['<tool_call>\n{"name": "node_status", "arguments": {}}\n</tool_call>',
                           "Your node is at height 42."])
        shown = []
        s = Session(registry(), FakeRules(), model)
        r = s.ask("what height?", shown.append)
        self.assertEqual(r.source, "model")
        self.assertEqual(r.text, "Your node is at height 42.")
        self.assertEqual("".join(shown), "Your node is at height 42.")  # tool call never shown
        last_prompt = model.seen[1][-1]["content"]
        self.assertIn("<tool_response>", last_prompt)
        self.assertIn('"height":42', last_prompt)

    def test_bare_json_tool_call(self):
        model = FakeModel(['```json\n{"name": "node_status", "arguments": {}}\n```', "42."])
        shown = []
        r = Session(registry(), FakeRules(), model).ask("height?", shown.append)
        self.assertEqual(r.text, "42.")
        self.assertEqual("".join(shown), "42.")

    def test_tool_call_in_other_tags(self):
        text = '<response>\n  {"name": "node_status", "arguments": {}}\n</response>'
        self.assertEqual(parse_tool_calls(text, {"node_status"}), [("node_status", {})])

    def test_code_answer_with_json_is_not_a_call(self):
        # A long HTML page that happens to mention a JSON object is not a call.
        html = "```html\n<p>example</p>\n<script>const x = " + '{"name": "node_status", "arguments": {}}' + ";</script>\n```\n" + ("ok " * 200)
        self.assertEqual(parse_tool_calls(html, {"node_status"}), [])
        # A short bare name/arguments object, or a ```json fence, is a call.
        self.assertEqual(parse_tool_calls('```json\n{"name": "example", "arguments": {}}\n```', {"node_status"}),
                         [("example", {})])

    def test_leading_calls_then_guess_runs_calls(self):
        text = ('```json\n{"name": "node_status", "arguments": {}}\n```\n\n'
                '```json\n{"name": "block_info", "arguments": {"hash": "tip"}}\n```\n\n'
                'After retrieving the node status, here is a guess...')
        known = {"node_status", "block_info"}
        self.assertEqual(parse_tool_calls(text, known),
                         [("node_status", {}), ("block_info", {"hash": "tip"})])

    def test_leading_calls_then_guess_hides_guess(self):
        model = FakeModel(['```json\n{"name": "node_status", "arguments": {}}\n```\nIt is probably 5.',
                           "42."])
        shown = []
        r = Session(registry(), FakeRules(), model).ask("height?", shown.append)
        self.assertEqual(r.text, "42.")
        self.assertEqual("".join(shown), "42.")

    def test_unknown_leading_json_is_a_failed_call(self):
        text = '```json\n{"name": "example", "arguments": {}}\n```'
        self.assertEqual(parse_tool_calls(text, {"node_status"}), [("example", {})])

    def test_system_prompt_lists_tools_only(self):
        s = Session(registry(), FakeRules(), FakeModel(["hi"]))
        content = s.system_message()["content"]
        self.assertIn('"name": "node_status"', content)
        self.assertNotIn("submitblock", content)

    def test_model_failure_falls_back_to_rules(self):
        rules = FakeRules()
        r = Session(registry(), rules, FakeModel([], fail=True)).ask("tell me a joke")
        self.assertEqual((r.source, r.text), ("rules", "rule reply"))
        self.assertIn("model failed", r.note)

    def test_no_model_routes_node_questions_to_tools(self):
        rules = FakeRules()
        s = Session(registry(), rules, None)
        r = s.ask("is my node synced?")
        self.assertEqual(r.source, "tool")
        self.assertIn("height 42" if "height" in r.text else "42", r.text)
        self.assertEqual(s.ask("what is the height of everest").source, "rules")
        self.assertEqual(rules.asked, ["what is the height of everest"])

    def test_unknown_tool_reported_to_model(self):
        model = FakeModel(['<tool_call>{"name": "sendrawtransaction", "arguments": {}}</tool_call>',
                           "I can't do that."])
        r = Session(registry(), FakeRules(), model).ask("broadcast this")
        self.assertEqual(r.text, "I can't do that.")
        dump = " ".join(m["content"] for m in model.seen[1])
        self.assertIn("no such tool", dump)

    def test_tool_rounds_are_capped(self):
        loop = '<tool_call>{"name": "node_status", "arguments": {}}</tool_call>'
        model = FakeModel([loop] * 10)
        Session(registry(), FakeRules(), model).ask("x")
        self.assertLessEqual(len(model.seen), 5)

    def test_history_trimmed_to_context(self):
        model = FakeModel(["ok"] * 50)
        model.n_ctx = 900
        s = Session(registry(), FakeRules(), model)
        for _ in range(20):
            s.ask("y" * 400)
        self.assertLess(model.count_messages(model.seen[-1]), 900)

    def test_password_never_reaches_model(self):
        model = FakeModel(["ok"])
        s = Session(registry(), FakeRules(), model)
        s.ask("hello")
        dump = json.dumps(model.seen)
        self.assertNotIn("password=", dump.lower())


class StreamFilterTests(unittest.TestCase):
    def test_partial_tag_held_back(self):
        out = []
        f = StreamFilter(out.append)
        for piece in ["Sure. ", "<tool", "_call>{...}"]:
            f.feed(piece)
        f.finish()
        self.assertEqual("".join(out).strip(), "Sure.")

    def test_plain_text_passes(self):
        out = []
        f = StreamFilter(out.append)
        for piece in ["a < b", " and c"]:
            f.feed(piece)
        f.finish()
        self.assertEqual("".join(out), "a < b and c")



RAW_BLOCK_INFO = """{
  "name": "block_info",
  "arguments": {
    "hash": "15eea98864f13a24072edd6eb88b0ef9056e9785d36a020b8b792e5bb19358ce"
  }
}"""

FENCED_BLOCK_INFO = "```json\n" + RAW_BLOCK_INFO + "\n```"


def registry_with_block_and_supply():
    from qbot.emission import supply_tool
    reg = ToolRegistry()
    reg.register(Tool("node_status", "status", lambda: {"height": 42, "synced": True},
                      uses_node=True))
    reg.register(Tool("block_info", "b", lambda hash="tip": {"hash": hash, "size": 1},
                      {"type": "object", "properties": {"hash": {"type": "string"}}},
                      uses_node=True))
    reg.register(supply_tool())
    return reg


class ToolCallPrintingTests(unittest.TestCase):
    def test_raw_json_tool_call_is_not_printed_and_is_run(self):
        model = FakeModel([RAW_BLOCK_INFO, "The block is 1 byte."])
        shown = []
        r = Session(registry_with_block_and_supply(), FakeRules(), model).ask(
            "what size is that block?", shown.append)
        self.assertEqual(r.text, "The block is 1 byte.")
        self.assertEqual("".join(shown), "The block is 1 byte.")
        self.assertNotIn("block_info", "".join(shown))
        self.assertNotIn("15eea988", "".join(shown))
        self.assertIn("15eea988", model.seen[1][-1]["content"])

    def test_fenced_json_tool_call_is_not_printed_and_is_run(self):
        model = FakeModel([FENCED_BLOCK_INFO, "ok."])
        shown = []
        r = Session(registry_with_block_and_supply(), FakeRules(), model).ask("size?", shown.append)
        self.assertEqual(r.text, "ok.")
        self.assertEqual("".join(shown), "ok.")

    def test_unknown_tool_forces_plain_text_and_does_not_dump_json(self):
        call = '{"name": "sendrawtransaction", "arguments": {}}'
        model = FakeModel([call, "I can't do that."])
        shown = []
        r = Session(registry_with_block_and_supply(), FakeRules(), model).ask(
            "broadcast this", shown.append)
        self.assertEqual(r.text, "I can't do that.")
        self.assertEqual("".join(shown), "")  # forced-text pass is not streamed
        self.assertIn("no such tool", model.seen[1][-1]["content"] + model.seen[1][-2]["content"]
                      if len(model.seen[1]) > 1 else model.seen[1][-1]["content"])
        self.assertIn("Do not call any tool", model.seen[1][-1]["content"])
        # One error, then one forced plain-text completion (2 completes).
        self.assertEqual(len(model.seen), 2)
        self.assertNotIn("sendrawtransaction", r.text)

    def test_supply_question_uses_schedule_tool_without_a_node(self):
        # A model that correctly calls supply_schedule, plus the rules intent path.
        call = '{"name": "supply_schedule", "arguments": {}}'
        model = FakeModel([call, "Scheduled issuance before the tail is 31,694,193.36403200 Q512."])
        shown = []
        r = Session(registry_with_block_and_supply(), FakeRules(), model).ask(
            "how many coins will be produced when the 1 coin tail starts", shown.append)
        # The scheduled figure is not the produced total; the post-check must add it.
        self.assertIn("31,694,168", r.text)
        self.assertNotIn("block_info", "".join(shown))
        self.assertIn("3169419336403200", model.seen[1][-1]["content"])
        self.assertIn("31,694,168.36403200 Q512", model.seen[1][-1]["content"])

    def test_tail_question_always_includes_produced_total(self):
        # The exact phrasing from the v0.1.2 Windows test: the model mentioned
        # the height and the yearly tail, but left out the produced total.
        question = "how many coins will be produced when the 1 coin tail starts"
        omitted = ("The 1 Q512 tail will start at height 3942000 and add "
                   "262800 Q512 a year to the supply.")
        self.assertNotIn("31694168", omitted.replace(",", ""))
        call = '{"name": "supply_schedule", "arguments": {}}'
        model = FakeModel([call, omitted])
        shown = []
        holds = []
        r = Session(registry_with_block_and_supply(), FakeRules(), model).ask(
            question, shown.append, on_hold=holds.append)
        self.assertIn("31,694,168", r.text)
        self.assertIn("31,694,168", "".join(shown))
        self.assertTrue(any(h == "checking..." for h in holds))
        self.assertFalse(any("node" in str(h) for h in holds))
        # And the bare helper agrees.
        self.assertIn("31,694,168", ensure_pre_tail_total(question, omitted))

    def test_node_tool_hold_says_checking_node(self):
        call = '{"name": "block_info", "arguments": {"hash": "tip"}}'
        model = FakeModel([call, "The block is 1 byte."])
        holds = []
        Session(registry_with_block_and_supply(), FakeRules(), model).ask(
            "what size is that block?", lambda _s: None, on_hold=holds.append)
        self.assertTrue(any(h == "checking node..." for h in holds))
        self.assertFalse(any(h == "checking..." for h in holds))


if __name__ == "__main__":
    unittest.main()
