#!/usr/bin/env bash
# WSL2 launcher for basalt-qwen4-lora (RTX 5060 8 GB, Qwen4-35B-A3B NVFP4 + runtime LoRA).
# Defaults to the fastest verified WSL2 profile: 128K + MTP (--spec 4) + auto expert placement + OpenUncensored.
set -euo pipefail

BENCH_ROOT="${BASALT_BENCH_ROOT:-$HOME/.local/share/basalt-qwen4-lora-test}"
BASALT_BIN="${BASALT_BIN:-$BENCH_ROOT/basalt-v2-prefix-cache-preview/bin/basalt}"
CUDA_LIB="${BASALT_CUDA_LIB:-$BENCH_ROOT/cuda/lib}"
MODEL_PACK="${BASALT_MODEL_PACK:-/mnt/g/models/Qwen4-35B-A3B-Basalt/Qwen4-35B-A3B-NVFP4.basalt}"
LORA_ROOT="${BASALT_LORA_ROOT:-$BENCH_ROOT/routed-adapters}"

CONTEXT="128k"
DRAFTER="mtp"
ADAPTER="OpenUncensored"
PORT="8080"
HOST="127.0.0.1"
PROMPT_CACHE="6"

usage() {
  cat <<EOF
Usage: $0 [options]
  --context 128k|256k      Context window (default: 128k; 0 experts on SSD in WSL2)
  --drafter mtp|dflash2    Speculative drafter (default: mtp -> --spec 4; dflash2 -> --spec 8)
  --adapter NAME|none      Adapter folder inside LORA_ROOT to auto-load (default: OpenUncensored)
  --port PORT              HTTP port (default: 8080)
  --prompt-cache N         In-memory prefix checkpoints (default: 6; 0 disables cache)
  -h, --help               Show this help
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --context) CONTEXT="$2"; shift 2 ;;
    --drafter) DRAFTER="$2"; shift 2 ;;
    --adapter) ADAPTER="$2"; shift 2 ;;
    --port) PORT="$2"; shift 2 ;;
    --prompt-cache) PROMPT_CACHE="$2"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown option: $1" >&2; usage; exit 2 ;;
  esac
done

case "$CONTEXT" in
  128k|128K) MAX_CTX=131072 ;;
  256k|256K) MAX_CTX=262144 ;;
  *) echo "Unsupported --context: $CONTEXT (use 128k or 256k)" >&2; exit 2 ;;
esac

case "$DRAFTER" in
  mtp) SPEC=4 ;;
  dflash2) SPEC=8 ;;
  *) echo "Unsupported --drafter: $DRAFTER (use mtp or dflash2)" >&2; exit 2 ;;
esac

if [[ ! -x "$BASALT_BIN" ]]; then
  echo "Basalt binary not found or not executable: $BASALT_BIN" >&2
  exit 1
fi
if [[ ! -f "$MODEL_PACK" ]]; then
  echo "Model pack not found: $MODEL_PACK" >&2
  exit 1
fi
if [[ "$ADAPTER" != "none" && ! -d "$LORA_ROOT/$ADAPTER" ]]; then
  echo "Adapter directory not found: $LORA_ROOT/$ADAPTER" >&2
  exit 1
fi

unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY all_proxy ALL_PROXY
export LD_LIBRARY_PATH="$CUDA_LIB${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"

if [[ "$ADAPTER" != "none" ]]; then
  (
    # Wait until Basalt finishes loading weights and accepts /v1/load_lora_adapter (200 instead of 503).
    for _ in $(seq 1 180); do
      resp=$(curl -sS -w "\n%{http_code}" "http://$HOST:$PORT/v1/load_lora_adapter" \
        -H 'Content-Type: application/json' \
        -d "{\"lora_name\":\"$ADAPTER\"}" 2>/dev/null || true)
      code=$(echo "$resp" | tail -n1)
      body=$(echo "$resp" | sed '$d')
      if [[ "$code" == "200" ]]; then
        echo ""
        echo "[launcher] LoRA ready: $body"
        echo "[launcher] Send \"lora\": \"$ADAPTER\" in POST http://$HOST:$PORT/v1/chat/completions"
        exit 0
      fi
      sleep 1
    done
    echo "[launcher] Warning: timed out waiting to register adapter $ADAPTER" >&2
  ) &
  LOADER_PID=$!
  trap 'kill "$LOADER_PID" 2>/dev/null || true' EXIT
fi

echo "[launcher] Starting Basalt LoRA: ctx=$CONTEXT ($MAX_CTX) drafter=$DRAFTER spec=$SPEC adapter=$ADAPTER port=$PORT"
exec "$BASALT_BIN" serve "$MODEL_PACK" \
  --alias qwen4-35b-a3b-nvfp4 \
  --host "$HOST" --port "$PORT" \
  --max-running 1 \
  --max-context "$MAX_CTX" \
  --kv nvfp4 \
  --kv-resident 20480 \
  --ple-io direct \
  --pool-workers 4 \
  --drafter "$DRAFTER" \
  --spec "$SPEC" \
  --prompt-cache "$PROMPT_CACHE" \
  --lora-root "$LORA_ROOT"
