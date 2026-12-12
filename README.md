# Wyze Protect Bridge

A free, open-source bridge that brings **Wyze cameras** (including **2025/2026 firmwares** and **remote-network cameras**) into **UniFi Protect**, **[Keystone](https://github.com/seeARMS/keystone)** (virtual AI Key & AI Port), Home Assistant, and any RTSP/WebRTC client — with **ONVIF auto-discovery** and **ONVIF PTZ** support.

No legacy Python TUTK 4.2.1 binaries. No MediaMTX. No firmware downgrades.

## Why This Exists

- **2025/2026 Wyze firmware broke legacy TUTK bridges:** Older Python bridges relying on `libIOTCAPIs_ALL.so` (TUTK SDK 4.2.1) time out with `IOTC_ER_TIMEOUT (-13)` on Wyze Cam V4 (`4.52.9.5332+`), V3 (`4.36.16+`), and Pan V3 (`4.50.17+`).
- **Remote cameras need TURN relays:** Cameras on different networks/VLANs under the same Wyze account require AWS KVS TURN relays over WebRTC.
- **UniFi Protect & Keystone need clean ONVIF:** UniFi Protect adopts third-party cameras over ONVIF with unique MACs, WS-Discovery, and clean H.264 RTSP (without `PCMU/8000` audio stalling playback).

**Wyze Protect Bridge** combines:
1. **`wyze-bridge`** ([`IDisposable/docker-wyze-bridge:edge`](https://github.com/IDisposable/docker-wyze-bridge)) — pure-Go + `go2rtc` bridge supporting both **LAN TUTK** (V2/Pan V2) and **Wyze WebRTC + AWS TURN** (V4/V3/Pan V3, local or remote).
2. **`onvif-bridge`** (`ghcr.io/dmkjr/wyze-protect-bridge`) — lightweight Python 3.13 zero-dependency ONVIF + WS-Discovery + PTZ server built specifically for UniFi Protect & Keystone.

## Architecture

```
Wyze Cameras (Local LAN + Remote Networks via AWS TURN)
        │
        ▼
  wyze-bridge (Go + go2rtc)
   ├── WebUI:   http://<HOST_IP>:5000
   ├── go2rtc:  http://<HOST_IP>:1984
   └── RTSP:    rtsp://<HOST_IP>:8555/<cam>?video=h264
        │
        ▼
  onvif-bridge (ghcr.io/dmkjr/wyze-protect-bridge)
   ├── WS-Discovery:  UDP 239.255.255.250:3702
   ├── Camera 1:      http://<HOST_IP>:8001  (ONVIF + /snapshot)
   ├── Camera 2:      http://<HOST_IP>:8002  (ONVIF + PTZ + /snapshot)
   └── ...
        │
        ▼
  UniFi Protect ──▶ Keystone (AI Key / Virtual AI Port)
```

## Quick Start

### 1. Prerequisites
- A Linux/Docker host on the same LAN as your UniFi Protect console.
- A Wyze Developer API Key & Key ID from the [Wyze Developer Console](https://developer-api-console.wyze.com/#/apikey/view).

### 2. Configure & Start

```bash
git clone https://github.com/dmkjr/wyze-protect-bridge.git
cd wyze-protect-bridge
cp .env.example .env
```

Edit `.env` and fill in `HOST_IP`, `WYZE_EMAIL`, `WYZE_PASSWORD`, `WYZE_API_ID`, and `WYZE_API_KEY`, then start the stack:

```bash
docker compose up -d
```

Open **`http://<HOST_IP>:5000`** to verify your cameras are streaming live.

### 3. Adopt into UniFi Protect & Keystone

See the full walkthrough in [docs/unifi-protect-keystone.md](docs/unifi-protect-keystone.md):
1. In **UniFi Protect → Settings → System → Advanced**, enable **Discover Third-Party Cameras**.
2. Open **UniFi Protect → UniFi Devices**: your Wyze cameras will auto-appear via WS-Discovery (or click the **`?`** icon → **Try Advanced Adoption** and enter `<HOST_IP>:8001`, `<HOST_IP>:8002`, etc.).
3. Pair adopted cameras with your **Keystone** virtual AI Port for smart detections, event descriptions, face/plate recognition, and Find Anything search.

## Camera Compatibility

| Camera Model | Wyze Code | Transport | Remote Networks | PTZ |
|---|---|---|---|---|
| Wyze Cam V4 (2K) | `HL_CAM4` | WebRTC + AWS TURN | Yes | — |
| Wyze Cam V3 | `WYZE_CAKP2JFUS` | WebRTC + AWS TURN | Yes | — |
| Wyze Cam Pan V3 | `HL_PAN3` | WebRTC + AWS TURN | Yes | ONVIF PTZ |
| Wyze Cam V2 | `WYZEC1-JZ` | LAN TUTK | LAN only | — |
| Wyze Cam Pan V2 | `HL_PAN2` | LAN TUTK | LAN only | ONVIF PTZ |
| Wyze Cam V3 Pro | `HL_CAM3P` | LAN TUTK / WebRTC | Via WebRTC | — |
| Wyze Doorbell V2 | `HL_DB2` | LAN TUTK / WebRTC | Via WebRTC | — |

## Configuration Reference

| Variable | Default | Description |
|---|---|---|
| `HOST_IP` | *(required)* | LAN IP of the Docker host running this stack |
| `WYZE_EMAIL` | *(required)* | Wyze account email |
| `WYZE_PASSWORD` | *(optional)* | Wyze account password (not needed if `config/wyze-bridge.state.json` already has a valid token) |
| `WYZE_API_ID` | *(required)* | Wyze Developer API Key ID |
| `WYZE_API_KEY` | *(required)* | Wyze Developer API Key |
| `BRIDGE_PORT` | `5000` | WebUI port for `wyze-bridge` |
| `RTSP_PORT` | `8555` | RTSP port for `go2rtc` (defaults to `8555` to avoid colliding with Home Assistant's `:8554`) |
| `MODEL_OVERRIDES` | `HL_CAM4:is_webrtc=true;WYZE_CAKP2JFUS:is_webrtc=true;HL_PAN3:is_webrtc=true` | Semicolon-separated model overrides passed to `wyze-bridge` |
| `ONVIF_BASE_PORT` | `8001` | Starting TCP port for auto-discovered ONVIF camera endpoints |
| `ONVIF_INCLUDE_CAMERAS` | *(all)* | Optional comma-separated allowlist of camera names (e.g. `man_cave,dayroom_cam`) |
| `ONVIF_USER` / `ONVIF_PASS` | `wyze` / `wyze1234` | Credentials for ONVIF adoption |
| `ONVIF_AUTH_REQUIRED` | `false` | Set `true` to enforce HTTP Basic / WS-Security UsernameToken auth on ONVIF SOAP requests |
| `WS_DISCOVERY` | `true` | Enable UDP multicast WS-Discovery (`239.255.255.250:3702`) for UniFi Protect auto-discovery |

## Credits & License

- Built on top of [`IDisposable/docker-wyze-bridge`](https://github.com/IDisposable/docker-wyze-bridge) and [`AlexxIT/go2rtc`](https://github.com/AlexxIT/go2rtc).
- Designed to pair seamlessly with [`seeARMS/keystone`](https://github.com/seeARMS/keystone) for UniFi Protect.
- Original code in this repository is licensed under the [MIT License](LICENSE).
