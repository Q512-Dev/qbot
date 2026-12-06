#!/usr/bin/env bash
# Live smoke test: start a throwaway q512d (devtest build) in a temp folder,
# mine a few blocks to a throwaway wallet, run tests/live, then clean up.
#
#   scripts/live-smoke.sh /path/to/q512-linux64-<commit>-devtest
#
# Uses private ports, no seed nodes and no UPnP. Nothing touches a real
# wallet or a public node.
set -euo pipefail
BIN=${1:?usage: live-smoke.sh /path/to/unpacked-devtest-release}
HERE=$(cd "$(dirname "$0")/.." && pwd)
PY=${PYTHON:-python3}
RPC=${RPC_PORT:-52713}
P2P=${P2P_PORT:-52712}
BLOCKS=${BLOCKS:-5}
TMP=$(mktemp -d)
chmod 700 "$TMP"
cleanup() { kill "${MINER:-}" "${NODE:-}" 2>/dev/null || true; wait 2>/dev/null || true; rm -rf "$TMP"; }
trap cleanup EXIT

"$BIN/q512d" --data-dir="$TMP/data" --p2p-port="$P2P" --rpc-port="$RPC" --no-seeds \
    --mine-without-peers --development-allow-provisional-mainnet > "$TMP/node.log" 2>&1 &
NODE=$!
for _ in $(seq 30); do grep -q "RPC listening" "$TMP/node.log" && break; sleep 1; done

printf 'throwaway-smoke-test\n' > "$TMP/pw"
"$BIN/q512-wallet" create --wallet="$TMP/smoke.q5w" --password-fd=3 3<"$TMP/pw" > /dev/null
rm -f "$TMP/pw"
COMMIT=$("$BIN/q512-wallet" address --wallet="$TMP/smoke.q5w" | sed -n 's/^ownership_commitment=//p')

"$BIN/q512-miner" --rpc-host=127.0.0.1 --rpc-port="$RPC" --threads=1 --light \
    --no-large-pages --priority=low --payout-commitment="$COMMIT" > "$TMP/miner.log" 2>&1 &
MINER=$!
for _ in $(seq 120); do [ "$(grep -c accepted "$TMP/miner.log" || true)" -ge "$BLOCKS" ] && break; sleep 1; done
kill "$MINER"; MINER=

cd "$HERE"
Q512_LIVE_RPC_PORT=$RPC Q512_LIVE_WALLET="$TMP/smoke.q5w" "$PY" -m unittest -v tests.live.test_live_node
echo "--- wallet CLI for comparison:"
"$BIN/q512-wallet" balance --wallet="$TMP/smoke.q5w" --rpc-port="$RPC"
echo "--- companion:"
"$PY" -m qbot --rules-only --rpc-port "$RPC" --wallet "$TMP/smoke.q5w" -p "what's my balance" 2>/dev/null
