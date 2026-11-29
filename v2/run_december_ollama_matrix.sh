#!/usr/bin/env bash
# December v2.0 30-Scenario Paired Experimental Benchmark Runner
# Checks/pulls the 6 frozen open-weight Ollama models on loopback and executes run_v2_matrix.py.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OLLAMA_URL="${OLLAMA_URL:-http://localhost:11434/api/generate}"
OUT_DIR="${OUT_DIR:-$SCRIPT_DIR/results}"

MODELS=(
  "llama3.2:3b"
  "qwen2.5:3b"
  "qwen2.5:7b"
  "gemma3:4b"
  "phi4-mini:3.8b"
  "mistral:7b"
)

SKIP_PULL=0
EXTRA_ARGS=()
for arg in "$@"; do
  if [[ "$arg" == "--skip-pull" ]]; then
    SKIP_PULL=1
  else
    EXTRA_ARGS+=("$arg")
  fi
done

echo "[1/3] Running deterministic 0-LLM protocol verification..."
python3 "$SCRIPT_DIR/run_v2_matrix.py" --verify-protocol --out-dir "$OUT_DIR"

if ! command -v ollama >/dev/null 2>&1; then
  echo "ERROR: 'ollama' CLI not found on PATH. Install Ollama (https://ollama.com) and start 'ollama serve'." >&2
  exit 1
fi

if ! ollama list >/dev/null 2>&1; then
  echo "ERROR: Local Ollama daemon is not responding. Start 'ollama serve' on loopback first." >&2
  exit 1
fi

echo "[2/3] Checking 6-model local Ollama matrix..."
INSTALLED_MODELS="$(ollama list | awk 'NR>1 {print $1}')"
for model in "${MODELS[@]}"; do
  if echo "$INSTALLED_MODELS" | grep -Fxq "$model"; then
    echo "  - Model present locally: $model"
  elif [[ "$SKIP_PULL" -eq 1 ]]; then
    echo "ERROR: Model '$model' is missing locally and --skip-pull was set." >&2
    exit 1
  else
    echo "  - Pulling missing model: $model"
    ollama pull "$model"
  fi
done

MODEL_CSV="$(IFS=,; echo "${MODELS[*]}")"
echo "[3/3] Executing December v2.0 30-scenario paired benchmark across: $MODEL_CSV"
if [[ ${#EXTRA_ARGS[@]} -gt 0 ]]; then
  python3 "$SCRIPT_DIR/run_v2_matrix.py" \
    --ollama-models "$MODEL_CSV" \
    --ollama-url "$OLLAMA_URL" \
    --out-dir "$OUT_DIR" \
    "${EXTRA_ARGS[@]}"
else
  python3 "$SCRIPT_DIR/run_v2_matrix.py" \
    --ollama-models "$MODEL_CSV" \
    --ollama-url "$OLLAMA_URL" \
    --out-dir "$OUT_DIR"
fi
