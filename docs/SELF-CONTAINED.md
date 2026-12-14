# Self-Contained Deployment (v2.0.0)

Starting with v2.0.0 the container bundles the streaming engine itself, so
**no separate upstream `wyze-bridge` container is required**.

## What changed

| | v1.x | v2.0.0 |
|---|---|---|
| Containers | 2 (`wyze-bridge` + `wyze-protect-bridge`) | **1** |
| Wyze auth | upstream engine only | bundled engine (same pinned code) |
| Streams | upstream go2rtc | bundled go2rtc (managed by bundled engine) |
| ONVIF/Protect layer | Python shim reading upstream state | unchanged, now reads its own engine state |

The bundled engine is pinned to the exact revision proven in production
(`37c7a60e…`, the `4.6.0-edge.20261102` build). See `engine/UPSTREAM.md`
for the pin record and update procedure.

## License

The combined work is **AGPL-3.0** (the bundled engine is AGPL-3.0).
Prior MIT-licensed original code is relicensed by its copyright holder.
See `LICENSE` and `THIRD_PARTY_NOTICES.md`.

## Deploy

```bash
cp .env.example .env    # fill WYZE_EMAIL + WYZE_PASSWORD or API ID/KEY
docker compose -f docker-compose.selfcontained.yml up -d
```

Single container, host networking. Ports:

| Port | What |
|---|---|
| 5000 | Engine WebUI + internal API (was upstream's port) |
| 1984 | go2rtc API |
| 8555 | go2rtc RTSP output |
| 8889 | WebRTC |
| 8088 | ONVIF dashboard (same UI as v1.x) |
| 8001+ | Per-camera ONVIF endpoints for UniFi Protect |

## Migration from the two-container stack

1. Deploy the self-contained container on **different host ports first**
   (set `BRIDGE_PORT`, `RTSP_PORT`, `ONVIF_PORT_START` to free values, e.g.
   5001/8556/8101) — side-by-side with the old stack.
2. Verify: dashboard shows all cameras, Protect discovers the ONVIF
   endpoints, streams play, PTZ works.
3. Repoint UniFi Protect cameras to the new ONVIF ports, confirm event
   flow, then stop the old `wyze-bridge` container.
4. Move `/config` state (tokens) if you want to carry over auth; otherwise
   the bundled engine re-authenticates from `WYZE_EMAIL`/API keys.

## Rollback

The old two-container stack is untouched until step 3. Rolling back =
repoint Protect to the old ports and remove the new container.
