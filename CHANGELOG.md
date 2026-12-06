# Changelog

## 0.1.2

- Tool-call JSON (bare `{...}`, a ```json fence, `<tool_call>`, or a
  name/arguments object in a short reply) is buffered and never printed.
  Valid names are run; unknown names or bad arguments get one short error
  and then a forced plain-text answer. Tool rounds are capped at 3, with
  a 180-second overall deadline.
- "checking node..." is printed on its own line, and only when a tool
  actually calls the node RPC. Local tools such as `supply_schedule` show
  "checking..." instead.
- New `supply_schedule` tool (no node) for subsidy and issuance questions,
  matching the Q512 consensus functions exactly. The tool result leads with
  a ready-to-say total: 31,694,168.36403200 Q512 will have been produced
  before the 1 Q512 tail starts at height 3,942,000. If the model omits
  that figure on a supply, total, or tail question, QBot appends the line
  so the number always appears. Large figures use thousands separators
  (3,942,000; 262,800; 31,694,168.36403200). Scheduled issuance is 25 Q512
  higher than the produced total because genesis claims 0.

## 0.1.1

- Config errors print the file, the line, a likely cause (for example a
  missing closing quote or a Windows path in double quotes) and a correct
  example. On Windows the window waits for Enter before closing, including
  after other fatal start-up errors.
- Wallet paths accept Windows backslashes (forward slashes, single quotes, or
  an automatic rewrite of double-quoted paths). An empty path looks for
  `my.q5w` in `../Q512/`, a sibling `../q512-win64-*/` (or `q512-linux64-*`),
  and the nested zip layout one level deeper, including one folder above
  QBot when QBot itself was left inside its zip folder.
- Model replies stream to the console as tokens arrive. A short
  "checking node..." line is shown while the model calls a tool. Markdown
  markers such as `**` are stripped in the console (saved `/save` pages are
  unchanged).
- The `/tools/` index uses the same dark theme as the dashboard.
- Ready configs in `profiles/`: `lowram.toml` (1.5B Q4_K_M), `bigbox.toml`
  (7B Q8_0) and `gpu.toml`. Use `QBot --profile NAME` to overlay one on
  `qbot.toml`, or copy the `[model]` block in. `QBot --get-model lowram`
  (or `bigbox`) downloads and verifies that model; hashes were taken from
  the official Hugging Face LFS pointers.
- `community/` explains how to share a tool, with `CONTRIBUTING.md` for pull
  requests and one starter-prompt example (`mining-earnings`).

## 0.1.0

- First release: local chat, read-only node and wallet tools, a dashboard,
  starter prompts, and CPU builds for Windows and Linux. The default model
  is downloaded separately.
