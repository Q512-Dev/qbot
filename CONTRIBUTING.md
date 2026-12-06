# Contributing to QBot

QBot is a starting point. Fixes, small tools, and clearer docs are welcome.

## Pull requests

1. Open a pull request against the default branch of this repository.
2. Keep the change focused: one fix or one tool per pull request when you can.
3. Run the unit tests and say that you did: `python -m unittest discover -s tests -t .`
4. Do not add a model file, a wallet, chain data, or secrets.

## Sharing an HTML tool

See [community/README.md](community/README.md) for the folder layout and the
rules (read-only API only, no external scripts or trackers, no wallet or key
handling). Add the folder under `community/` and mention the model and Q512
version you used.

## Code

The layout of the `qbot/` package is described in the README. New node or
wallet tools belong in `qbot/tools/`, stay read-only unless you are adding a
gated write tool, and need tests. Do not open `q512d` RPC to anything but
127.0.0.1 in default settings.

Please do not include generated `build/`, `dist/`, or `models/*.gguf` files.
