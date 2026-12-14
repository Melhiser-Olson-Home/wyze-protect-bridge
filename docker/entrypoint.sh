#!/bin/sh
# Wyze Protect Bridge — self-contained entrypoint.
#
# Supervises two processes in ONE container:
#   1. wyze-bridge (Go engine; it spawns and manages its own go2rtc)
#   2. onvif-bridge (this repo's Python ONVIF/Protect/dashboard layer)
#
# If either process exits, both are terminated and the container exits so the
# Docker restart policy can bring the whole stack back cleanly.
set -u

ENGINE_PID=""
ONVIF_PID=""

shutdown() {
    [ -n "${ONVIF_PID:-}" ] && kill "$ONVIF_PID" 2>/dev/null
    [ -n "${ENGINE_PID:-}" ] && kill "$ENGINE_PID" 2>/dev/null
    wait 2>/dev/null
    exit "${1:-0}"
}
trap 'shutdown 0' TERM INT
trap 'shutdown 1' EXIT HUP

BRIDGE_PORT="${BRIDGE_PORT:-5000}"

echo "[entrypoint] starting wyze-bridge engine (port ${BRIDGE_PORT})…"
/usr/local/bin/wyze-bridge &
ENGINE_PID=$!

# Give the engine a moment, then wait for its API to answer.
READY=0
for i in $(seq 1 60); do
    if ! kill -0 "$ENGINE_PID" 2>/dev/null; then
        echo "[entrypoint] ERROR: wyze-bridge exited during startup" >&2
        shutdown 1
    fi
    if python3 - <<EOF 2>/dev/null
import urllib.request, sys
try:
    urllib.request.urlopen("http://127.0.0.1:${BRIDGE_PORT}/api/cameras", timeout=2)
except Exception:
    sys.exit(1)
EOF
    then
        READY=1
        break
    fi
    sleep 2
done

if [ "$READY" != "1" ]; then
    echo "[entrypoint] WARNING: engine API not ready after 120s; starting ONVIF layer anyway (it retries discovery)" >&2
fi

echo "[entrypoint] starting onvif-bridge (dashboard :${DASHBOARD_PORT:-8088})…"
python3 /app/server.py &
ONVIF_PID=$!

# Exit as soon as either process dies.
while true; do
    if ! kill -0 "$ENGINE_PID" 2>/dev/null; then
        echo "[entrypoint] ERROR: wyze-bridge engine exited; stopping container" >&2
        shutdown 1
    fi
    if ! kill -0 "$ONVIF_PID" 2>/dev/null; then
        echo "[entrypoint] ERROR: onvif-bridge exited; stopping container" >&2
        shutdown 1
    fi
    sleep 5
done