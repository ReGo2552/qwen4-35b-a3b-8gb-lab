#!/usr/bin/env bash
# Integration runner for the BenchDesk black-box QA suite.
#
# Usage:
#   BENCHDESK_URL=http://127.0.0.1:8095 ./run_integration.sh
#
# Waits for the server to become ready, then runs:
#   GOPROXY=off go test -race -v -count=1 ./...
set -euo pipefail

cd "$(dirname "$0")"

GO_BIN="${GO_BIN:-/home/erik/.local/go/bin/go}"
if ! command -v "$GO_BIN" >/dev/null 2>&1; then
  GO_BIN="$(command -v go || true)"
fi
if [ -z "$GO_BIN" ]; then
  echo "error: go toolchain not found (set GO_BIN)" >&2
  exit 1
fi

if [ -z "${BENCHDESK_URL:-}" ]; then
  echo "error: BENCHDESK_URL is not set (e.g. BENCHDESK_URL=http://127.0.0.1:8095)" >&2
  exit 1
fi

# --- readiness check -------------------------------------------------------
# Extract host:port from the URL (scheme stripped, trailing slash removed).
url="${BENCHDESK_URL%/}"
hostport="${url#*://}"
hostport="${hostport%%/*}"
host="${hostport%%:*}"
port="${hostport##*:}"
if [ "$host" = "$hostport" ]; then
  port=80 # no explicit port in URL
fi

echo "Waiting for BenchDesk at ${host}:${port} ..."
ready=0
for _ in $(seq 1 60); do
  if command -v curl >/dev/null 2>&1; then
    if curl -fsS -o /dev/null --max-time 1 "${url%/}/health" 2>/dev/null; then
      ready=1
      break
    fi
  else
    # Fallback: bash /dev/tcp probe.
    if (exec 3<>"/dev/tcp/${host}/${port}") 2>/dev/null; then
      exec 3>&- 3<&- || true
      ready=1
      break
    fi
  fi
  sleep 1
done

if [ "$ready" -ne 1 ]; then
  echo "error: BenchDesk at ${BENCHDESK_URL} is not ready (no /health 200 within 60s)" >&2
  exit 1
fi
echo "BenchDesk is ready."

# --- run the suite ----------------------------------------------------------
export GOPROXY=off
exec "$GO_BIN" test -race -v -count=1 ./...