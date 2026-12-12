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
  3. Enter the camera's ONVIF `IP:Port` (e.g. `10.0.10.199:8001`, `10.0.10.199:8002`) and your `ONVIF_USER` / `ONVIF_PASS` (default: `wyze` / `wyze1234`).

## 3. Pair with Keystone (Virtual AI Port)

1. Ensure Keystone is adopted in **UniFi Protect → UniFi Devices** as a virtual AI Key / AI Port.
2. Open your virtual **AI Port** in Protect → **Pair Cameras**, and select your adopted Wyze ONVIF cameras.
3. Keystone will automatically run smart detections (person, vehicle, animal, package, audio), generate event descriptions, and index clips for **Find Anything** search.

## 4. Using PTZ Controls

Cameras in `PTZ_MODELS` (`HL_PAN2`, `HL_PAN3`, `HL_PAN4`, `HL_PANP`, `WYZECP1_JEF`, `ME_WCO3`) automatically advertise the ONVIF PTZ service (`/onvif/ptz_service`). UniFi Protect exposes pan/tilt controls directly on the camera's live view, which `onvif-bridge` translates into Wyze API actions using your active session token in `config/wyze-bridge.state.json`.

## Troubleshooting

- **Black video screen in Protect:** Verify `rtsp://<HOST_IP>:8555/<cam>?video=h264` is reachable and that `wyze-bridge` shows the camera streaming at `http://<HOST_IP>:5000`. If a WebRTC camera stalls, restart `go2rtc` via `curl -X POST http://<HOST_IP>:1984/api/restart`.
- **Port 8554 already in use (Home Assistant co-location):** Keep `RTSP_PORT=8555` in `.env`. The `onvif-bridge` RTSP guard automatically updates `go2rtc.yaml` and restarts `go2rtc` if it ever resets to `:8554`.
- **Remote cameras not streaming:** Confirm `wyze-bridge` is using `:edge` (or newer) so `/internal/wyze/webrtc/<cam>` returns `"urls"` (plural) for AWS TURN servers.
