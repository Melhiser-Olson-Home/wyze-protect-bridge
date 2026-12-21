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

# ── Optional per-camera LAN IPs ─────────────────────────────────────────────
# UniFi Protect adopts only one ONVIF device per IP address. CAMERA_IPS gives
# each camera its own IP (and MAC) on a macvlan sub-interface of eth0, so one
# container can serve every camera. Requires a macvlan/ipvlan Docker network
# (e.g. Unraid br0) and --cap-add=NET_ADMIN. Format:
#   CAMERA_IPS=back_yard=192.168.1.41,drainage_cam=192.168.1.42
# The MAC derivation must match camera_iface_mac() in onvif-bridge/server.py.
setup_camera_ips() {
    [ -n "${CAMERA_IPS:-}" ] || return 0
    PARENT="${CAMERA_IPS_PARENT:-eth0}"
    CIDR="$(ip -4 -o addr show dev "$PARENT" | awk '{print $4; exit}')"
    GW="$(ip -4 route show default | awk '{print $3; exit}')"
    if [ -z "$CIDR" ]; then
        echo "[netsetup] ERROR: no IPv4 address on $PARENT; CAMERA_IPS ignored" >&2
        return 0
    fi
    PREFIX="${CIDR#*/}"
    SUBNET="$(ip -4 route show dev "$PARENT" scope link | awk '{print $1; exit}')"
    # Answer ARP only on the interface that owns the address, so each camera
    # IP resolves to its own MAC (fails harmlessly if /proc/sys is read-only;
    # pass the matching --sysctl flags instead).
    for kv in all/arp_ignore=1 all/arp_announce=2 all/rp_filter=0 default/rp_filter=0; do
        ( echo "${kv#*=}" > "/proc/sys/net/ipv4/conf/${kv%=*}" ) 2>/dev/null || true
    done
    N=0
    OLDIFS="$IFS"; IFS=','
    for entry in $CAMERA_IPS; do
        IFS="$OLDIFS"
        name="$(echo "${entry%%=*}" | tr -d ' ' | tr 'A-Z' 'a-z')"
        addr="$(echo "${entry#*=}" | tr -d ' ')"
        [ -n "$name" ] && [ -n "$addr" ] || continue
        h="$(printf '%s' "$name" | md5sum | cut -c1-10)"
        mac="02:$(echo "$h" | sed 's/\(..\)/\1:/g; s/:$//')"
        ifc="cam$N"; table=$((100 + N)); N=$((N + 1))
        ip link del "$ifc" 2>/dev/null
        # On a quick recreate (image update) the old container's macvlan with
        # the same MAC can linger on the host for a few seconds, and the
        # kernel refuses a duplicate MAC; retry rather than give up.
        tries=0
        until ip link add link "$PARENT" name "$ifc" address "$mac" type macvlan mode bridge 2>/tmp/netsetup.err; do
            tries=$((tries + 1))
            if [ "$tries" -ge 30 ]; then
                echo "[netsetup] ERROR: cannot create $ifc for $name: $(cat /tmp/netsetup.err) (is NET_ADMIN granted?)" >&2
                continue 2
            fi
            [ "$tries" -eq 1 ] && echo "[netsetup] $ifc for $name not ready ($(cat /tmp/netsetup.err)); retrying…"
            sleep 1
        done
        ip addr add "$addr/$PREFIX" dev "$ifc"
        ip link set "$ifc" up
        # Replies from this IP leave via its own interface/MAC.
        ip route flush table "$table" 2>/dev/null
        [ -n "$SUBNET" ] && ip route add "$SUBNET" dev "$ifc" table "$table"
        [ -n "$GW" ] && ip route add default via "$GW" dev "$ifc" table "$table"
        ip rule del from "$addr" table "$table" 2>/dev/null
        ip rule add from "$addr" table "$table"
        echo "[netsetup] $name -> $addr on $ifc ($mac)"
        IFS=','
    done
    IFS="$OLDIFS"
}
setup_camera_ips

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