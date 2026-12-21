# Third-Party Notices

Wyze Protect Bridge bundles the following third-party components. Their
licenses remain in effect; this project as a whole is distributed under
AGPL-3.0 (see LICENSE).

## wyze-bridge (Go streaming engine)

- Source: https://github.com/IDisposable/docker-wyze-bridge
- Upstream-of-fork: https://github.com/mrlt8/docker-wyze-bridge
- Pinned revision: `37c7a60e333d848867663087740415be71e736c0`
  (release `4.6.0-edge.20261102`; see `engine/UPSTREAM.md`)
- License: **AGPL-3.0**
- Role: Wyze cloud-API authentication, camera discovery, TUTK P2P and
  Wyze WebRTC/KVS stream orchestration, motion events, WebUI.
- Modified: none (built verbatim from the pinned revision).

## go2rtc

- Source: https://github.com/IDisposable/go2rtc (fork of https://github.com/AlexxIT/go2rtc)
- Version: commit fb3517067941dae3e74fd3c2976862138f8524c5, built from source
- License: **MIT**
- Role: stream multiplexer — RTSP output, WebRTC output, JPEG snapshots,
  native `wyze://` producers. Spawned and managed by the wyze-bridge engine.

## gwell-proxy

- Source: https://github.com/IDisposable/docker-wyze-bridge (same repo and
  pinned revision as wyze-bridge; `cmd/gwell-proxy`)
- License: **AGPL-3.0**
- Role: LAN sidecar for GW_GC1/GW_GC2 doorbells.

## Python ONVIF layer

- `onvif-bridge/` in this repository — original work, copyright (c) 2026
  dmkjr, AGPL-3.0 (relicensed from MIT as of v2.0.0).

## Trademarks

"Wyze" and "UniFi Protect" are trademarks of their respective owners. This
project is not affiliated with or endorsed by Wyze Labs, Inc. or Ubiquiti
Inc.
