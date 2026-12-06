# Sharing a QBot tool

If you built an HTML tool with QBot and want others to try it, add a folder
here and open a pull request. See [CONTRIBUTING.md](../CONTRIBUTING.md) for
how to send one.

## One folder per tool

```text
community/
  your-tool-name/
    README.md          short description (required)
    your-tool-name.html
    prompt.txt         the prompt that built it, or a close copy
```

The HTML file should work when copied into a running QBot's `tools/` folder
and opened at `http://127.0.0.1:51280/tools/your-tool-name.html`.

## README

Keep it short, and include:

- what the page shows
- your handle (however you want to be credited)
- the model you used (filename or a clear name, such as
  `qwen2.5-coder-7b-instruct-q4_k_m`)
- the Q512 version you tested against (for example `v1.0.1`)
- anything that is known to be rough

## Rules

These are the same limits QBot itself is built around:

- Talk to the node only through QBot's read-only API (`fetch('/api/...')`).
  Do not call `q512d` RPC from the page, and do not add write actions.
- No external scripts, fonts, analytics, or trackers. Inline CSS and
  JavaScript only. A link to [explorer.q512.dev](https://explorer.q512.dev)
  is fine.
- Do not handle wallets, passwords, keys, or seed phrases. QBot never asks
  for those, and a shared tool must not either.
- Do not include a model file, a wallet, chain data, or anyone's address.

A small example, `mining-earnings/`, shows the layout. It was built from the
shipped `build-mining-earnings` starter prompt.
