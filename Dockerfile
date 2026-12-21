# syntax=docker/dockerfile:1
#
# Wyze Protect Bridge — SELF-CONTAINED image.
#
# Bundles everything into ONE container so no separate upstream container is
# required:
#   1. wyze-bridge Go streaming engine (pinned, AGPL-3.0) — Wyze API auth,
#      camera discovery, TUTK P2P + WebRTC/KVS stream orchestration, WebUI.
#   2. go2rtc (MIT), built from the IDisposable/go2rtc fork — stream
#      multiplexer: RTSP out, WebRTC out, JPEG snapshots, native wyze://
#      producers, plus /api/wyze/* device control (PTZ).
#   3. gwell-proxy (same pinned source) — GW_GC1/GW_GC2 LAN sidecar.
#   4. onvif-bridge (this repo) — Python ONVIF/WS-Discovery/PTZ/dashboard
#      layer for UniFi Protect & Keystone.
#
# Engine pin is explicit and reviewed — see engine/UPSTREAM.md. Never float it.

ARG GO2RTC_REPO=https://github.com/IDisposable/go2rtc.git
ARG GO2RTC_REF=fb3517067941dae3e74fd3c2976862138f8524c5
ARG ENGINE_REF=37c7a60e333d848867663087740415be71e736c0
ARG ENGINE_REPO=https://github.com/IDisposable/docker-wyze-bridge.git

# ── Stage 1: build go2rtc from the IDisposable/go2rtc fork ──────────────────
# The fork adds the /api/wyze/* device-control endpoints (pan/tilt, presets,
# night vision, ...) that stock go2rtc lacks; PTZ on Pan cameras needs them.
# Same fork and commit the engine's own image builds. Cross-compiled on the
# build platform so multi-arch builds don't run Go under emulation.
FROM --platform=$BUILDPLATFORM golang:1.26.4-alpine AS go2rtc-fetch
RUN apk add --no-cache git ca-certificates
ARG GO2RTC_REPO
ARG GO2RTC_REF
ARG TARGETARCH
WORKDIR /src
RUN git init -q . && git remote add origin "$GO2RTC_REPO" && \
    git fetch -q --depth 1 origin "$GO2RTC_REF" && git checkout -q FETCH_HEAD
RUN set -eu; \
    ARCH="${TARGETARCH:-$(go env GOARCH)}"; \
    if [ "$ARCH" = "arm" ]; then export GOARM=7; fi; \
    CGO_ENABLED=0 GOOS=linux GOARCH="$ARCH" \
      go build -ldflags="-s -w" -o /go2rtc . && \
    cp www/video-rtc.js /video-rtc.js

# ── Stage 2: build the pinned Go engine ─────────────────────────────────────
FROM golang:1.26.4-alpine AS engine-build
RUN apk add --no-cache git ca-certificates
ARG ENGINE_REPO
ARG ENGINE_REF
WORKDIR /src
RUN git clone "$ENGINE_REPO" . && git checkout "$ENGINE_REF"
COPY --from=go2rtc-fetch /video-rtc.js ./internal/webui/static/video-rtc.js
ARG ENGINE_VERSION=dev
RUN CGO_ENABLED=0 GOOS=linux \
    go build -ldflags="-s -w -X main.Version=${ENGINE_VERSION}" \
    -o /wyze-bridge ./cmd/wyze-bridge && \
    CGO_ENABLED=0 GOOS=linux \
    go build -ldflags="-s -w" \
    -o /gwell-proxy ./cmd/gwell-proxy

# ── Stage 3: runtime ────────────────────────────────────────────────────────
FROM alpine:3.21

# ffmpeg: go2rtc JPEG snapshots (/api/frame.jpeg) + gwell-proxy RTSP push.
RUN apk add --no-cache ca-certificates tzdata ffmpeg python3 iproute2 && \
    mkdir -p /config /media/snapshots /media/recordings /app

COPY --from=engine-build  /wyze-bridge  /usr/local/bin/wyze-bridge
COPY --from=engine-build  /gwell-proxy  /usr/local/bin/gwell-proxy
COPY --from=go2rtc-fetch  /go2rtc       /usr/local/bin/go2rtc.real
# Supervisor in go2rtc's place: restarts it after a crash (docker/go2rtc-supervisor.sh).
COPY docker/go2rtc-supervisor.sh /usr/local/bin/go2rtc
COPY onvif-bridge/*.py /app/
COPY docker/entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh /usr/local/bin/wyze-bridge /usr/local/bin/go2rtc /usr/local/bin/go2rtc.real

# Engine WebUI :5000 (configurable via BRIDGE_PORT), go2rtc API :1984,
# go2rtc RTSP :8555, ONVIF dashboard :8088, ONVIF per-cam :8001+.
EXPOSE 5000 1984 8555 8889 8088

VOLUME ["/config", "/media"]

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python3 -c "import os,urllib.request; p=int(os.getenv('DASHBOARD_PORT','8088')); urllib.request.urlopen(f'http://127.0.0.1:{p}/health',timeout=3)" || exit 1

ENV PYTHONUNBUFFERED=1 \
    STATE_DIR=/config \
    BRIDGE_PORT=5000 \
    DASHBOARD_PORT=8088 \
    RTSP_PORT=8555 \
    WYZE_BRIDGE_URL=http://127.0.0.1:5000 \
    GO2RTC_YAML=/config/go2rtc.yaml \
    STATE_JSON=/config/wyze-bridge.state.json \
    ONVIF_REGISTRY_FILE=/config/onvif-registry.json \
    TELEMETRY_ID_FILE=/config/.telemetry_id
# NOTE: do NOT set GO2RTC_URL here — the engine reads the same variable and
# would switch to "external go2rtc" mode instead of spawning its own.
# The Python layer's built-in default (http://127.0.0.1:1984) already points
# at the engine-spawned go2rtc.

ENTRYPOINT ["/entrypoint.sh"]