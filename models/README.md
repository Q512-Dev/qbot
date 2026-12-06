# models/

Put GGUF model files here. QBot uses the **largest** `.gguf` in this
folder (partial downloads are ignored), or the file named in
`[model] path` in `qbot.toml`.

Model files are never stored in git.

## Default model

| | |
|---|---|
| File | `qwen2.5-coder-7b-instruct-q4_k_m.gguf` |
| Size | 4,683,073,536 bytes (4.36 GiB) |
| SHA-256 | `509287f78cb4d4cf6b3843734733b914b2c158e43e22a7f4bf5e963800894d3c` |
| Source | [Qwen/Qwen2.5-Coder-7B-Instruct-GGUF](https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF), revision `13fb94bfda8c8cf22497dc57b78f391a9acb426a` |
| License | Apache-2.0, see `LICENSE-Qwen2.5-Coder` in this folder |
| Needs | about 6 GB of free RAM at a 4096-token context |

Get it with any one of these (each one checks the SHA-256):

- the program: `QBot --get-model` (Windows: `QBot.exe --get-model`)
- Windows: double-click `get-model.bat`
- Linux / macOS: `./get-model.sh`

By hand:

```sh
curl -L --fail -o qwen2.5-coder-7b-instruct-q4_k_m.gguf \
  https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF/resolve/13fb94bfda8c8cf22497dc57b78f391a9acb426a/qwen2.5-coder-7b-instruct-q4_k_m.gguf
sha256sum -c SHA256SUMS
```

Qwen2.5-Coder was made by the Qwen team at Alibaba Cloud. Q512 is not
affiliated with or endorsed by them. If you drop in another model, you are
responsible for following that model's license.

## Other ready models

`profiles/lowram.toml` and `profiles/bigbox.toml` name two more official
Qwen GGUF files. SHA-256 values and download commands are in those profiles
and in the main README. Get one with `QBot --get-model lowram` or
`--get-model bigbox` (or the same name passed to `get-model.sh` /
`get-model.bat`).
