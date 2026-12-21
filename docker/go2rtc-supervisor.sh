#!/bin/sh
# go2rtc supervisor, installed as /usr/local/bin/go2rtc so the engine starts
# this instead of the real binary (/usr/local/bin/go2rtc.real).
#
# The engine starts go2rtc once and never restarts it: a single crash left
# every camera down until the container was restarted. This restarts it, and
# saves the crash output (a Go panic goes to stderr, which the engine drops as
# unparseable) to $GO2RTC_CRASH_LOG.
#
# stdout (go2rtc's log) still goes to the engine. Only the last lines of
# stderr are kept, so verbose stderr tracing cannot fill the disk.
REAL="${GO2RTC_REAL:-/usr/local/bin/go2rtc.real}"
CRASH_LOG="${GO2RTC_CRASH_LOG:-/config/go2rtc-crash.log}"
TAIL_LINES=200

# The engine runs this in its own process group and stops it at shutdown:
# take go2rtc down with it.
trap 'trap - TERM INT HUP; kill -TERM 0 2>/dev/null; exit 0' TERM INT HUP

note() {
    # PID 1's stdout is the container log; the engine would drop this line.
    { echo "[go2rtc-supervisor] $*" >/proc/1/fd/1; } 2>/dev/null || echo "[go2rtc-supervisor] $*" >&2
}

while :; do
    rm -f /tmp/go2rtc.rc
    # stderr -> pipe -> tail; stdout -> fd 3 (the engine).
    { { "$REAL" "$@"; echo $? >/tmp/go2rtc.rc; } 2>&1 >&3 | tail -n "$TAIL_LINES" >/tmp/go2rtc.stderr; } 3>&1 &
    wait $!
    rc="$(cat /tmp/go2rtc.rc 2>/dev/null || echo '?')"
    if [ -f "$CRASH_LOG" ] && [ "$(wc -c <"$CRASH_LOG")" -gt 1048576 ]; then
        tail -n 2000 "$CRASH_LOG" >"$CRASH_LOG.tmp" && mv "$CRASH_LOG.tmp" "$CRASH_LOG"
    fi
    {
        echo "=== go2rtc exited with status $rc at $(date -u +%Y-%m-%dT%H:%M:%SZ)"
        cat /tmp/go2rtc.stderr 2>/dev/null
    } >>"$CRASH_LOG" 2>/dev/null
    first="$(grep -m1 -E '^(panic|fatal error)' /tmp/go2rtc.stderr 2>/dev/null)"
    note "go2rtc exited (status $rc)${first:+: $first}; restarting in 2 s (details in $CRASH_LOG)"
    sleep 2
done
