# Adopting Wyze Cameras in UniFi Protect & Keystone

This guide walks through adopting your Wyze cameras into **UniFi Protect** via ONVIF and pairing them with **[Keystone](https://github.com/seeARMS/keystone)** for local AI detections, event descriptions, face/license-plate recognition, and Find Anything search.

## 1. Enable Third-Party Cameras in UniFi Protect

1. Open UniFi Protect → **Settings** → **System** → **Advanced**.
2. Enable **Discover Third-Party Cameras**.

## 2. Adopt Your Wyze Cameras

With `WS_DISCOVERY=true` (enabled by default), each camera exposed by `onvif-bridge` responds to UniFi Protect's multicast ONVIF probes on `239.255.255.250:3702`.

- **Auto-Discovery:** Open **UniFi Protect → UniFi Devices**. Within ~30 seconds, your cameras appear as `Wyze <Model> (<Nickname>)` with a **Click to Adopt** prompt.
- **Manual / Advanced Adoption:** If a camera doesn't auto-appear (e.g. across VLANs without mDNS/multicast forwarding):
  1. In **UniFi Devices**, click the **`?`** icon next to the Search bar under **Overview**.
  2. Click **Try Advanced Adoption**.
  3. Enter the camera's ONVIF `IP:Port` (e.g. `192.168.1.50:8001`, `192.168.1.50:8002`) and your `ONVIF_USER` / `ONVIF_PASS` (default: `wyze` / `wyze1234`).

## 3. Add Local AI Functionality with Keystone

Third-party ONVIF cameras in UniFi Protect normally only get continuous recording. Pairing them with **[Keystone](https://github.com/seeARMS/keystone)** unlocks Protect's full AI feature set locally with zero cloud fees:

### Install Keystone (Docker Compose)
If you don't have Keystone installed yet:

```bash
mkdir keystone && cd keystone
curl -fsSLO https://raw.githubusercontent.com/seeARMS/keystone/main/docker-compose.yml
curl -fsSLO https://raw.githubusercontent.com/seeARMS/keystone/main/scripts/setup-compose.py
python3 setup-compose.py
docker compose up -d
```

*(Other install methods — Home Assistant OS add-on, Proxmox LXC, Unraid, macOS Apple Silicon — are covered at [keystone.armstr.ng/docs/install](https://keystone.armstr.ng/docs/install/).)*

### Adopt Keystone & Pair Your Wyze Cameras
1. Open **UniFi Protect → UniFi Devices** and adopt **Keystone** as a virtual **AI Key** and **AI Port** (enable the virtual AI Port in Keystone's config/dashboard — supports up to 10 HD third-party ONVIF cameras).
2. In **UniFi Protect → UniFi Devices**, click your adopted **AI Port** → **Pair Cameras**.
3. Select the Wyze ONVIF cameras you adopted in Step 2 (e.g., *Man Cave*, *Dayroom Cam*, *Living Room*).
4. In each paired Wyze camera's Protect settings (**Recording Mode / Detection Settings**), turn on:
   - **Smart Detections:** Person, Vehicle, Animal, Package, and Smart Audio alarms
   - **Detection Zones / Line Crossing / Loitering**
   - **Face Recognition & License Plate Recognition** (if enabled in Keystone)
   - **Event Descriptions & Find Anything** (plain-English search across all Wyze clips in Protect's native search bar)

For tuning vision models (Ollama / local GPU / Apple Silicon) and per-feature switches, see the [Keystone After-Adoption Guide](https://keystone.armstr.ng/docs/after-adoption/).

## 4. Using PTZ Controls

Cameras in `PTZ_MODELS` (`HL_PAN2`, `HL_PAN3`, `HL_PAN4`, `HL_PANP`, `WYZECP1_JEF`, `ME_WCO3`) automatically advertise the ONVIF PTZ service (`/onvif/ptz_service`). UniFi Protect exposes pan/tilt controls directly on the camera's live view, which `onvif-bridge` translates into Wyze API actions using your active session token in `config/wyze-bridge.state.json`.

## Troubleshooting

- **Black video screen in Protect:** Verify `rtsp://<HOST_IP>:8555/<cam>?video=h264` is reachable and that `wyze-bridge` shows the camera streaming at `http://<HOST_IP>:5000`. If a WebRTC camera stalls, restart `go2rtc` via `curl -X POST http://<HOST_IP>:1984/api/restart`.
- **Port 8554 already in use (Home Assistant co-location):** Keep `RTSP_PORT=8555` in `.env`. The `onvif-bridge` RTSP guard automatically updates `go2rtc.yaml` and restarts `go2rtc` if it ever resets to `:8554`.
- **Remote cameras not streaming:** Confirm `wyze-bridge` is using `:edge` (or newer) so `/internal/wyze/webrtc/<cam>` returns `"urls"` (plural) for AWS TURN servers.
