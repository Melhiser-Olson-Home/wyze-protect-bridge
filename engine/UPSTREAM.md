# Pinned Streaming Engine

This project bundles the **wyze-bridge** Go streaming engine and **go2rtc**
so the container is fully self-contained — no separate upstream container
is required.

## Pinned components

| Component | Source | Pin | License |
|---|---|---|---|
| wyze-bridge (Go engine) | `IDisposable/docker-wyze-bridge` | commit `37c7a60e333d848867663087740415be71e736c0` (release `4.6.0-edge.20261102`, the exact revision running in production on acorn) | AGPL-3.0 |
| go2rtc | `IDisposable/go2rtc` (fork of `AlexxIT/go2rtc`) | commit `fb3517067941dae3e74fd3c2976862138f8524c5` (`edge` branch, built from source) | MIT |
| gwell-proxy (GW_GC1/GW_GC2 sidecar) | `IDisposable/docker-wyze-bridge` (same repo/commit) | built from the same pinned source | AGPL-3.0 |

`IDisposable/docker-wyze-bridge` is itself a fork of
[`mrlt8/docker-wyze-bridge`](https://github.com/mrlt8/docker-wyze-bridge)
(AGPL-3.0). Both upstreams are credited in `THIRD_PARTY_NOTICES.md`.

## Why these pins

- The engine implements the proprietary Wyze streaming protocols:
  **TUTK P2P** (V2 / Pan V2 / V3 Pro) and **Wyze WebRTC + AWS KVS TURN**
  (V3 / V4 / Pan V3). These cannot be reimplemented in Python without the
  closed-source TUTK library or a full protocol reverse-engineering effort.
- Commit `37c7a60e…` is the exact revision of the `:edge` image that has
  served all 12 production cameras since 2026-11-02 (verified via
  `org.opencontainers.image.revision` label on acorn, 2026-12-14).
- go2rtc is built from the `IDisposable/go2rtc` fork, the same fork and
  commit the engine's own image builds. Besides native `wyze://` producers,
  RTSP, WebRTC and JPEG snapshots it adds the `/api/wyze/*` device-control
  endpoints (pan/tilt, presets, night vision). Stock go2rtc lacks them, so
  PTZ on Pan cameras cannot work with an official go2rtc release.

## Updating the pin

1. Review upstream changes: `https://github.com/IDisposable/docker-wyze-bridge/compare/37c7a60e333d848867663087740415be71e736c0...<new-ref>`
2. Update `ENGINE_REF` (and optionally `GO2RTC_REF`) in the root `Dockerfile`.
3. Rebuild, run the side-by-side verification (see `docs/SELF-CONTAINED.md`),
   then bump the pin record here with the new revision and date.

Never float these pins implicitly; every engine change must be an explicit,
reviewed Dockerfile edit.