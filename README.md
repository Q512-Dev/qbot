# QBot

A small AI helper that runs on your own computer, next to your Q512 node.

QBot runs on the same CPU you mine with. There's no account, no cloud
service and no GPU needed. Double-click it, and it opens a live dashboard of
your node in your browser. Then you can ask it questions in the window, like
"is my node synced?", "what's my balance?", or "write me a page that alerts me
when my node falls behind." Answers come from a local model, and QBot checks
your node directly when the question is about your node.

It is a starting point for builders, not a finished product. It **reads**
your node and wallet. It can't send coins, mine, or see your password. The
default model is meant for about 8 GB of RAM; a smaller profile is included
for tighter machines, and you can swap in a bigger model with one line of
config. If your computer can't run a model, QBot still works: a rule-based
chatbot ([PyBot](https://github.com/huggingface/pybot) from Hugging Face)
answers instead, and the dashboard and node commands keep working.

Take it apart and build on it.

---

## Quick start

Windows: `QBot-<version>-windows-x86_64.zip`. Linux: `QBot-<version>-linux-x86_64.tar.gz`.
Check the file against `SHA256SUMS` before you run it.

1. **Unzip.** On Windows, right-click the zip, Extract All. You want the folder
   that contains `QBot.exe` (it is named `QBot`). Put that folder next to your
   Q512 folder if you can, for example both under Downloads:

   ```text
   q512-win64-.../     your node, wallet and miner
   QBot/               this
   ```

   On Linux: `tar -xzf QBot-<version>-linux-x86_64.tar.gz`.

2. **Get the model** (about 4.7 GB, one time). Windows: double-click
   `get-model.bat`. Linux: `./get-model.sh`. This downloads
   `qwen2.5-coder-7b-instruct-q4_k_m.gguf` from the official Qwen page on
   Hugging Face into `QBot/models/` and checks its SHA-256. If you skip this
   step, QBot still starts, using the rule-based fallback.

   Under about 8 GB of RAM, get the smaller model instead:
   `get-model.bat lowram` or `./get-model.sh lowram`, then start QBot with
   `--profile lowram`.

3. **Start your Q512 node** as usual (start-node script or the wallet window).

4. **Run QBot.** Windows: double-click `QBot.exe`. Linux: `./QBot`.
   It looks for your node at `127.0.0.1:51213`, or at the port in a nearby
   `q512.conf`. It opens the dashboard at
   **http://127.0.0.1:51280/tools/Q512.html** and waits for questions in its
   window.

To see your balance, QBot needs your address or wallet file. It will look for
`my.q5w` in a `Q512`, `q512-win64-...`, or `q512-linux64-...` folder next to
QBot, including the usual nested zip layout, and one folder up if QBot was
left inside its own zip folder. Only the public part of the file is read.

If the dashboard shows no balance, open `qbot.toml` in a text editor and set
one of these. Each setting goes on its own line. Use forward slashes, or
single quotes if you want backslashes. Close the quote on the same line:

```toml
[wallet]
address = "q51..."
# or:
path = "C:/Users/You/Downloads/q512-win64-9d14d23/q512-win64-9d14d23/my.q5w"
```

It never asks for, and never needs, your wallet password.

```text
QBot 0.1.2 - a local AI for your Q512 node.
Model: qwen2.5-coder-7b-instruct-q4_k_m.gguf (7 CPU threads, 8192-token context), offline.
Dashboard and HTML tools: http://127.0.0.1:51280/tools/Q512.html
Read-only: it can check your node and wallet but cannot send coins or see passwords.
Type /help for commands, /exit to quit.

you: is my node synced, and what's my spendable balance?
qbot: Your node is synced at height 2412 with 6 peers. You have 2450.00000000 Q512 spendable.
```

(That's an example. Your numbers come from your node.) On a typical desktop
CPU, the model takes a few seconds to load and 10 to 30 seconds for a short
answer. Writing a whole web page takes several minutes.

## The QBot folder

Everything QBot uses lives in its own folder. Nothing goes into AppData, your
home folder or the registry. Relative paths in `qbot.toml` are relative to
this folder. To move or remove QBot, move or delete the folder.

| Path | What it is |
|---|---|
| `QBot.exe` / `QBot` | the program (chat window + local web server) |
| `qbot.toml` | settings, with comments; every line is optional |
| `profiles/` | ready configs: `lowram.toml`, `bigbox.toml`, `gpu.toml` |
| `models/` | GGUF model files. `get-model` saves here. |
| `tools/` | HTML tools, served at `http://127.0.0.1:51280/tools/` (`Q512.html` is the dashboard) |
| `prompts/` | starter prompts (see below) |
| `community/` | how to share a tool you built, plus one example |
| `logs/qbot.log` | start-up messages and web requests (never your chat) |
| `get-model.bat`, `get-model.sh`, `get-model.ps1` | download and verify a model (`lowram` / `bigbox` optional) |
| `_internal/` | Python, llama.cpp and PyBot. Leave it alone. |

### Commands

| Command | What it does |
|---|---|
| `/status`, `/balance` | node height, peers and sync; wallet balance |
| `/peers`, `/mining`, `/version` | peers, mining readiness, node version |
| `/address`, `/activity` | your receive address; wallet transactions in recent blocks |
| `/cargokey` | print your full ML-KEM-1024 cargo public key (for someone sending you cargo) |
| `/prompt NAME` | send `prompts/NAME.txt` as your message (`/prompt` alone lists them) |
| `/save NAME.html` | save the code from the last reply into `tools/NAME.html` (`/save!` overwrites) |
| `/web`, `/tools` | the dashboard address; the tools the AI can call |
| `/reset`, `/exit` | new conversation, quit |
| `continue` | carry on with a reply that was cut off |

One-shot and piped use: `QBot -p "is my node synced?"`, or
`echo "/status" | QBot`. Use `QBot --check` to see what it detected,
`QBot --serve` to run only the dashboard server, and
`QBot --profile lowram` (or `bigbox`, or `gpu`) to overlay a ready config
on top of your `qbot.toml` without losing the wallet path you already set.

---

## HTML tools and the local API

Web pages can't talk to `q512d` directly. Its RPC has no password and isn't
built for browsers, which is exactly why it has to stay private. So QBot runs
a tiny web server on `127.0.0.1` that serves the `tools/` folder and offers
the same read-only tools the AI uses as a JSON API:

| URL | Returns |
|---|---|
| `/api/node_status` | height, bestblockhash, connections, synced, behind, syncstatus, version, commit |
| `/api/mining_status` | difficulty_bits, network_hashrate_estimate, mining_ready, mempool_transactions |
| `/api/peer_list` | count, peers (addr, inbound, height) |
| `/api/wallet_balance` | address, spendable, immature_or_locked, unconfirmed |
| `/api/wallet_unspent?limit=200` | unspent outputs: height, value (base units), coinbase, spendable, confirmations |
| `/api/wallet_recent_activity?blocks=160` | recent wallet transactions |
| `/api/block_info?hash=tip` | hash and size of a block |
| `/api/supply_schedule` | consensus subsidy and issuance; optional `?height=`; no node needed |
| `/api/tools` | the list above, from the running QBot |

Every answer is `{"ok": true, "result": {...}}` or `{"ok": false, "error": "..."}`.
The network hashrate is an estimate from the current difficulty at the 2-minute
target. It isn't measured, so it can differ from the explorer's figure, which
also uses block times.

Any `.html` file you put in `tools/` can use these with `fetch("/api/...")`.
The server only listens on this computer, answers only GET requests, refuses
pages that reach it under another host name, sends no CORS headers (so other
websites can't read your data), and never serves files outside `tools/`.

## Build from the stock config

These starter prompts are in `prompts/`. Each was run for real against a
local node with the default 7B Q4_K_M model, and the results are noted
honestly. Run one with `/prompt NAME`, wait for the reply, then save it with
`/save`. Saved pages open at `http://127.0.0.1:51280/tools/<file>`.

| Prompt (`/prompt ...`) | What it makes | Save as | What happened in our tests |
|---|---|---|---|
| `build-q512-dashboard` | A dashboard like `tools/Q512.html`: height, sync, peers, hashrate, difficulty, mining, wallet, peers table | `/save my-dashboard.html` | 3 runs, about 3.5 to 4.5 minutes each. The final prompt's runs showed every value correctly, but each had one flaw: the explorer links came out as plain text or as raw `<a href=...>` text, and the layout was simpler than the shipped page. An earlier version of the prompt read mining fields from the wrong call and showed a false error banner. |
| `build-mining-earnings` | "My mining earnings" from your wallet's unspent outputs: blocks found, total mined, spendable, maturing, a recent-rewards table with explorer links | `/save mining-earnings.html` | 2 runs, about 3 to 5.5 minutes. Both showed correct totals and a correct table. One showed an empty red error bar; the other showed a coin total instead of the block count for "last 720 blocks". |
| `build-node-watcher` | A watcher page that turns red, beeps and can send a browser notification when the node has no peers, falls behind or stops getting blocks | `/save node-watcher.html` | 2 runs, about 2.5 minutes. The first page got stuck on "Loading..." (a notification error stopped its script). After the prompt was tightened, the second page alerted correctly ("no peers connected") but left out the stats panel. |
| `explain-latest-block` | Not a page: a chat answer that looks up the latest block and your node status and explains them in plain words | (nothing saved) | 2 runs, about 1 to 1.5 minutes. After a fix to how QBot reads the model's tool calls, it used the real values (height, hash, size, peers) and explained them correctly. |

**Honest summary:** on this 8-core test machine, the 7B Q4_K_M model writes pages that
work and show real data, but almost every page had one small bug or a missing piece on
the first try. The fix usually takes one more message ("make the hashes real
links", "add the stats panel"). That's why the shipped `tools/Q512.html` is the
dashboard to rely on.

Tips that make the 7B model more reliable:

- Tell it the exact API fields, as these prompts do. It can't guess them.
- Ask for one complete `html` code block with inline CSS and JS and no libraries.
- If a reply is cut off, type `continue`, then `/save` (the parts are joined).
- Check a page in the browser before trusting it. If something's off, describe
  the problem in the chat ("the peers table is empty but I have 3 peers") and
  save again with `/save!`.
- A bigger model (see below) writes noticeably better pages.

The shipped `tools/Q512.html` is hand-written and tested. It's the dashboard
you can rely on. Pages the model writes are a starting point.

---

## How it picks a model

At start-up, QBot checks your RAM and CPU cores:

| Your RAM | What runs |
|---|---|
| under 6 GB | rule-based PyBot only, with a message saying so. The dashboard and node commands still work. |
| 6 to 12 GB | the 7B model with a 4096-token context |
| 12 GB or more | the 7B model with an 8192-token context |

It uses all cores but one, so your PC (or your miner) stays usable. If the
model file is missing or fails to load, PyBot answers instead. You can force
either mode with `[model] mode = "model"` or `"rules"`. If you mine on the same
machine, set `[model] threads` to leave room for the miner. For a machine
under about 8 GB, see [Ready profiles](#ready-profiles) (`lowram`).

**Swapping models:** put any `.gguf` file in `models/`. The largest one there
is used, so adding a bigger model upgrades without deleting anything. You can
also set `[model] path = "models/whatever.gguf"`. Qwen2.5-family models work
best with the tools, because QBot uses Qwen's tool-call format. Other
instruct models usually manage fine for chat.

## Stronger PCs

The included model is chosen to run on 8 GB machines. If you have more RAM,
these are drop-in upgrades from the same official Qwen repositories. They're
all Apache-2.0, and each is available as a single file:

| RAM | Model file | Size | Page |
|---|---|---|---|
| 16 GB+ | `qwen2.5-coder-7b-instruct-q8_0.gguf` | 8.1 GB | [Qwen2.5-Coder-7B-Instruct-GGUF](https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF) |
| 32 GB+ | `qwen2.5-coder-14b-instruct-q4_k_m.gguf` (or `-q8_0`, 15.7 GB) | 9.0 GB | [Qwen2.5-Coder-14B-Instruct-GGUF](https://huggingface.co/Qwen/Qwen2.5-Coder-14B-Instruct-GGUF) |
| 64 GB+ | `qwen2.5-coder-32b-instruct-q4_k_m.gguf` (or `-q8_0`, 34.8 GB) | 19.9 GB | [Qwen2.5-Coder-32B-Instruct-GGUF](https://huggingface.co/Qwen/Qwen2.5-Coder-32B-Instruct-GGUF) |

Download the file into `QBot/models/` (from the page's "Files" tab, or
`https://huggingface.co/Qwen/<repo>/resolve/main/<file>`), and it's picked up
on the next start. The repos also offer split versions (`-00001-of-00003.gguf`
and so on). If you use those, keep every part together in `models/`; only the
first part is loaded.

Be realistic about speed: on a CPU, the time each token takes grows with
model size. A 14B model is roughly half the speed of the 7B, and a 32B model
on a desktop CPU may manage only one or two tokens a second. More RAM lets a
model *fit*; it doesn't make it fast. You can raise the context with
`[model] ctx = 16384` (Qwen2.5-Coder supports up to 32768), at the cost of more RAM.

### Optional: GPU offload

The shipped builds are **CPU-only**, and that's the default. If you have a
supported GPU and run QBot from source (see "For builders"), you can install
a GPU-enabled llama-cpp-python and offload layers to it:

```sh
# NVIDIA (needs the CUDA toolkit)
CMAKE_ARGS="-DGGML_CUDA=on" pip install --force-reinstall --no-cache-dir llama-cpp-python==0.3.34
# AMD / Intel / NVIDIA via Vulkan (needs the Vulkan SDK)
CMAKE_ARGS="-DGGML_VULKAN=on" pip install --force-reinstall --no-cache-dir llama-cpp-python==0.3.34
# Apple Silicon (Metal)
CMAKE_ARGS="-DGGML_METAL=on" pip install --force-reinstall --no-cache-dir llama-cpp-python==0.3.34
```

Then set `[model] gpu_layers = -1` (all layers) or a number such as `20` if the
whole model doesn't fit in video memory. You can also pass `--gpu-layers N`.
Some honest notes:

- This builds llama.cpp from source, which needs a C++ compiler and the vendor
  SDK. It's the fiddliest part of the whole setup.
- A 7B Q4 model needs about 5 GB of video memory to offload fully. Partial
  offload helps less than you might expect.
- If your llama-cpp-python has no GPU support, or loading on the GPU fails,
  QBot says so and loads on the CPU instead.
- GPU setups are not tested by the project yet. CPU is the supported path.

---

## Ready profiles

`profiles/` holds three ready configs that only set `[model]`. They are meant
to be overlaid on the `qbot.toml` you already edited, so your wallet path
stays put.

| File | For | Model |
|---|---|---|
| `profiles/lowram.toml` | under about 8 GB of RAM | `qwen2.5-1.5b-instruct-q4_k_m.gguf` (1.1 GB, Q4_K_M) |
| `profiles/bigbox.toml` | about 16 GB or more | `qwen2.5-coder-7b-instruct-q8_0.gguf` (8.1 GB, Q8_0) |
| `profiles/gpu.toml` | a GPU build of llama-cpp-python (not the shipped CPU builds) | whatever model you already have; sets `gpu_layers = -1` |

Use one like this:

```text
QBot --profile lowram
QBot.exe --profile bigbox
```

`--profile NAME` reads `profiles/NAME.toml` (or a path you pass) on top of
`qbot.toml`. `--config FILE` is the settings file itself, if you want to
point at a whole file instead of the default `qbot.toml`.

You can also copy the `[model]` block from a profile into `qbot.toml`. Do
not copy the whole profile over `qbot.toml` if you have already set a wallet
path there.

Download the matching model once, then start QBot again:

```text
QBot --get-model lowram
get-model.bat lowram
./get-model.sh bigbox
```

`--get-model` with no name still gets the default 7B Q4_K_M file. The
SHA-256 values in the profiles and in `get-model` were taken from the official
Hugging Face LFS pointers:

| File | Size (bytes) | SHA-256 | Pinned revision |
|---|---|---|---|
| `qwen2.5-1.5b-instruct-q4_k_m.gguf` | 1,117,320,736 | `6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e` | [91cad511](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/tree/91cad51170dc346986eccefdc2dd33a9da36ead9) |
| `qwen2.5-coder-7b-instruct-q8_0.gguf` | 8,098,525,184 | `b36a4e1c3ddf2ba6fd5501b926128e5fc6430881caaff07e9629bd18f06f685f` | [13fb94bf](https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF/tree/13fb94bfda8c8cf22497dc57b78f391a9acb426a) (same as the default 7B Q4) |

The 1.5B file is Qwen2.5-1.5B-Instruct (Apache-2.0), not the coder model.
It is smaller and faster, and it writes weaker pages.

## Sharing a tool you built

If you make a page with QBot and want to share it, the `community/` folder
has the layout and the rules: one folder per tool, the HTML file, the prompt
that built it, and a short README with your handle, the model, and the Q512
version you tested. Pages must use the read-only `/api/` only, with no
external scripts or trackers, and no wallet or key handling. See
`community/README.md` and `CONTRIBUTING.md`.

---

## Safety

- **Read-only.** The AI, the dashboard and the API can use only the read
  tools. The RPC client itself refuses `getblocktemplate`, `submitblock`,
  `sendrawtransaction`, `addnode`, `setupnp` and `waitfornewblock`, even when
  asked for them by name.
- **No passwords, no keys.** Only the public part of the wallet file is read
  (address, ownership commitment, cargo public key). The encrypted part is
  never opened, the code has no way to decrypt it, and tools can't take
  password-like arguments. An address alone is enough for balances.
- **Local only.** `q512d` RPC has no password; it relies on listening only on
  `127.0.0.1`. QBot refuses any other node host unless you set
  `[node] allow_remote = true`, and its own web server listens only on
  `127.0.0.1`. Never forward ports 51213 or 51280.
- **`/save` writes only where you say.** It saves into `tools/` only, takes
  simple file names, and won't replace a file unless you use `/save!`. The AI
  can't save files by itself.
- **The AI can be wrong.** It reports the node's numbers when it uses a tool,
  but it can still misread them or make things up in general chat. Pages it
  writes can have bugs. Check anything important with the wallet or the
  [block explorer](https://explorer.q512.dev).
- **Models are code you run.** Download models only from sources you trust.
  The default is checked against a pinned SHA-256.
- **Antivirus:** the builds are unsigned PyInstaller apps, and some antivirus
  tools flag those by reflex. Check the SHA-256 against `SHA256SUMS`, or run
  from source.

## Config reference

Settings come from `qbot.toml` in the QBot folder (or `--config FILE`, or
`$QBOT_CONFIG`). Every key is optional. Command-line flags override the file.

| Key | Default | Meaning |
|---|---|---|
| `[model] mode` | `"auto"` | `auto` (by RAM), `model` (always try), `rules` (never load a model) |
| `[model] path` | `""` | a GGUF file; empty = largest `.gguf` in `models/` |
| `[model] ctx` | `0` | context tokens; 0 = 4096 or 8192 by RAM, capped at the model's max |
| `[model] max_tokens` | `0` | reply length cap; 0 = until done or the context is full |
| `[model] threads` | `0` | CPU threads; 0 = all cores but one |
| `[model] gpu_layers` | `0` | GPU offload (see above); 0 = CPU only, -1 = all |
| `[model] temperature` | `0.3` | lower = more predictable |
| `[model] timeout` | `120` | seconds to first token, or between tokens |
| `[model] min_ram_gb` | `6.0` | below this, auto mode skips the model |
| `[node] rpc_host` | `"127.0.0.1"` | loopback only unless `allow_remote` |
| `[node] rpc_port` | `0` | 0 = `rpcport=` from the Q512 folder's `q512.conf`, else 51213 |
| `[node] q512_folder` | `"../Q512"` | the Q512 folder next to QBot (optional) |
| `[node] conf` | `""` | a specific `q512.conf` to read `rpcport=` from |
| `[node] timeout` | `10` | RPC timeout in seconds |
| `[node] allow_remote` | `false` | allow a non-loopback node host (unsafe) |
| `[wallet] address` | `""` | your `q51...` address (enough for balances) |
| `[wallet] path` | `""` | wallet file (public part only); empty = auto-detect `my.q5w` (see Quick start) |
| `[wallet] network` | `"mainnet"` | address prefix: mainnet `q5`, testnet `tq5`, regtest `rq5` |
| `[tools] enabled` | `true` | false = chat only, no node or wallet access |
| `[tools] readonly` | `true` | the only supported value in this version |
| `[web] enabled` | `true` | run the local HTML tool server |
| `[web] port` | `51280` | its port (the next free one of ten is used if busy) |
| `[web] open_browser` | `true` | open the dashboard at start-up |
| `[web] start_page` | `"tools/Q512.html"` | page to open |

Flags: `-p TEXT`, `-c FILE`, `--profile NAME`, `--model FILE`, `--rules-only`,
`--threads N`, `--ctx N`, `--gpu-layers N`, `--rpc-port PORT`, `--wallet FILE`,
`--web-port PORT`, `--no-web`, `--no-browser`, `--serve`, `--get-model [NAME]`,
`--check`, `-v`, `--version`.

---

## For builders

### Code layout

| Path | What it is |
|---|---|
| `qbot/cli.py` | start-up, chat loop, slash commands |
| `qbot/agent.py` | one chat session: model + tool-call loop, fallback routing |
| `qbot/engine.py` | loads a GGUF with llama.cpp, streams replies, GPU fallback |
| `qbot/web.py` | the 127.0.0.1 server for `tools/` and `/api/` |
| `qbot/hardware.py` | RAM/core detection and the tier table |
| `qbot/models.py` | pinned default model, discovery in `models/`, verified download |
| `qbot/config.py`, `qbot/paths.py` | settings, the QBot-folder layout |
| `qbot/savefile.py` | `/save` |
| `qbot/tools/` | the tool layer: `base.py` (registry and rules), `rpc.py` (q512d client), `wallet_file.py`, `q512.py` (the read tools) |
| `bot/`, `pybot.py` | upstream PyBot, unmodified (the rule-based fallback) |
| `packaging/` | PyInstaller spec, build scripts, smoke test |

### Adding a tool

A tool is a function plus a short description and a JSON-schema list of
arguments. Add a method to `Q512Tools` in `qbot/tools/q512.py`, and list it in
`tools()`:

```python
def chain_tip_age(self) -> dict:
    info = self._rpc("getblockchaininfo")
    return {"height": info["height"], "tiptime": info.get("tiptime")}

# in tools():
Tool("chain_tip_age", "Height and timestamp of the latest block.",
     self.chain_tip_age, {"type": "object", "properties": {}}),
```

That's all. The AI sees it, and so does the API, at `/api/chain_tip_age`.
The registry validates arguments, catches crashes and caps the result size.
Some rules keep this safe:

- New RPC methods have to be added to `ALLOWED_METHODS` in `tools/rpc.py`.
  That's deliberate, so review what the method can do first.
- Tools that change anything (sending, cargo) must use `access=Access.WRITE`.
  Write tools are hidden and refused while `readonly` is on, and even then they
  run only after a `Confirmer` shows the exact action to the human and gets a
  yes. Secrets come from a `SecretPrompt`, never from model arguments, and the
  registry rejects parameters named like `password` or `seed`.
- The same `ToolRegistry` (`schemas()` / `call()`) is what an MCP server would
  wrap later, so other agents get the same tools and the same rules.

### Run from source and test

```sh
python3 -m venv venv && . venv/bin/activate        # Python 3.11+
pip install llama-cpp-python==0.3.34 --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu
python -m qbot --check
python -m unittest discover -s tests -t .           # unit tests (no node or model needed)
scripts/live-smoke.sh /path/to/q512-linux64-<commit>-devtest   # optional: throwaway private chain
```

The live smoke test starts a disposable devtest `q512d` in a temp folder on
private ports, with no seed nodes. It mines a few blocks to a throwaway wallet,
runs `tests/live`, compares against `q512-wallet balance`, and cleans up.

### Build the packages

```sh
pip install pyinstaller==6.22.3
packaging/build-linux.sh release/          # Linux: QBot/ folder as .tar.gz + SHA256SUMS
packaging\build-windows.bat release\       # Windows: QBot\ folder as .zip + SHA256SUMS
python packaging/smoke.py dist/QBot/QBot
```

PyInstaller can't cross-compile. Build Windows packages on Windows (or in CI
on `windows-latest`; see `.github/workflows/build.yml`). Build Linux packages
on an older distro such as Ubuntu 22.04, so they run on newer ones too. On
Windows, pin `numpy==1.26.4`. The model is never bundled.

---

## Credits and licenses

- **QBot** is Apache-2.0 (`LICENSE`). See `NOTICE` for details.
- **PyBot** by [Hugging Face](https://github.com/huggingface/pybot), Apache-2.0,
  is included unmodified from commit `7d63c7fbebb44c7e466e5c8b5c1f341ab767929e`
  as the rule-based fallback. QBot around it is a modified and extended
  package. Hugging Face doesn't endorse Q512.
- **Qwen2.5-Coder-7B-Instruct** by the Qwen team, Alibaba Cloud, Apache-2.0
  (`models/LICENSE-Qwen2.5-Coder`). It's downloaded separately, not shipped.
  Alibaba Cloud doesn't endorse Q512.
- **llama.cpp** and **llama-cpp-python** (MIT) do the actual model work.

If you drop in a different model, its license is yours to follow.
