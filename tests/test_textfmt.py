import unittest

from qbot.textfmt import StreamMarkdown, strip_markdown


class StripTests(unittest.TestCase):
    def test_bold_italic_code_heading_link(self):
        self.assertEqual(strip_markdown("**800 Q512** spendable"), "800 Q512 spendable")
        self.assertEqual(strip_markdown("this is *not* hidden"), "this is not hidden")
        self.assertEqual(strip_markdown("## Tip\nhello"), "Tip\nhello")
        self.assertEqual(strip_markdown("[explorer](https://explorer.q512.dev)"),
                         "explorer (https://explorer.q512.dev)")

    def test_inline_code(self):
        self.assertEqual(strip_markdown("type `/status`"), "type /status")

    def test_fence_content_kept(self):
        text = "```html\n<h1>Hi</h1>\n```"
        self.assertEqual(strip_markdown(text), "<h1>Hi</h1>")


class StreamTests(unittest.TestCase):
    def test_partial_bold_is_held(self):
        out = []
        s = StreamMarkdown(out.append)
        s.feed("You have **80")
        self.assertEqual("".join(out), "You have ")
        s.feed("0 Q512** now.")
        s.finish()
        self.assertEqual("".join(out), "You have 800 Q512 now.")

    def test_plain_text_streams(self):
        out = []
        s = StreamMarkdown(out.append)
        s.feed("Hello ")
        s.feed("world.")
        s.finish()
        self.assertEqual("".join(out), "Hello world.")
