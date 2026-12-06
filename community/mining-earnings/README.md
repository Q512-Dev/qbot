# Mining earnings

A page that reads your wallet's unspent outputs and lists mined coins:
blocks found, total mined, spendable, still maturing, and a recent-rewards
table with links to the explorer.

- Author: Q512 Developers (starter-prompt test)
- Model: `qwen2.5-coder-7b-instruct-q4_k_m.gguf`
- Q512 version: v1.0.1
- Prompt: `prompt.txt` (the shipped `prompts/build-mining-earnings.txt`)

This is the model's output from a test run, kept as an example of the
folder layout, not as a polished product. In that run the totals and the
table were right, but "Blocks Found in Last 720" showed a coin total
instead of a block count. Copy the HTML into your `tools/` folder and
check it against your own wallet before relying on it.
