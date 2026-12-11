#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

if [ ! -d ".venv" ]; then
  echo "Virtual environment '.venv' not found."
  echo "Run: python3 -m venv .venv && .venv/bin/pip install -r requirements.txt"
  exit 1
fi

# shellcheck disable=SC1091
source ".venv/bin/activate"

HOST="${HOST:-0.0.0.0}"
PORT="${PORT:-8000}"

echo "Local URL:  http://127.0.0.1:${PORT}"
if [ "$HOST" = "0.0.0.0" ]; then
  LAN_IP="$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || true)"
  if [ -n "$LAN_IP" ]; then
    echo "Mobile URL: http://${LAN_IP}:${PORT}  (same Wi-Fi)"
  fi
fi
exec uvicorn app.main:app --reload --reload-dir app --host "$HOST" --port "$PORT"
