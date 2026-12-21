"""ONVIF PTZ backend, preset persistence, and Wyze PTZ dispatch.

Pan cameras that stream over TUTK (Pan v2/v3/Pro, Cam Pan) are driven
locally through the go2rtc fork's /api/wyze/* control endpoints, the same
K-commands the Wyze app sends. The Wyze Cloud run_action call is kept as
a fallback for cameras the local path cannot reach.
"""

from __future__ import annotations

import json
import os
import threading
import time
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

STATE_JSON = os.getenv("STATE_JSON", "/wyze-config/wyze-bridge.state.json")
PRESETS_JSON = os.getenv("PTZ_PRESETS_JSON", "/wyze-config/ptz-presets.json")
PTZ_MIN_INTERVAL = float(os.getenv("PTZ_MIN_INTERVAL", "0.6"))
GO2RTC_URL = os.getenv("GO2RTC_URL", "http://127.0.0.1:1984").rstrip("/")
# Step size for the dashboard arrows, in degrees of motor travel.
PTZ_STEP_DEGREES = int(os.getenv("PTZ_STEP_DEGREES", "15"))
# A ContinuousMove with no Stop is stopped after this many seconds.
PTZ_CONTINUOUS_TIMEOUT = float(os.getenv("PTZ_CONTINUOUS_TIMEOUT", "5"))

# K11002 rotate_action directions.
DIR_STOP, DIR_LEFT, DIR_RIGHT, DIR_UP, DIR_DOWN = 0, 1, 2, 3, 4
# Motor range reported by K11006 on HL_PAN3: horizontal 0-359 (grows to
# the left), vertical 0-180 (0 = straight up, grows downward).
H_MAX, V_MAX = 359, 180


def onvif_to_motor(x: float, y: float) -> tuple[int, int]:
    """ONVIF generic position (-1..1, +x right, +y up) to motor (vertical, horizontal)."""
    x = max(-1.0, min(1.0, x))
    y = max(-1.0, min(1.0, y))
    return round((1.0 - y) / 2.0 * V_MAX), round((1.0 - x) / 2.0 * H_MAX)


def motor_to_onvif(vertical: int, horizontal: int) -> tuple[float, float]:
    """Motor (vertical, horizontal) to ONVIF generic position (x, y)."""
    return 1.0 - 2.0 * horizontal / H_MAX, 1.0 - 2.0 * vertical / V_MAX


def parse_onvif_duration(text: str, default: float) -> float:
    """Seconds in an xs:duration such as PT5S or PT0.5S; default if absent or odd."""
    m = re.fullmatch(r"P(?:T(?:(\d+(?:\.\d+)?)M)?(?:(\d+(?:\.\d+)?)S)?)", (text or "").strip())
    if not m or not any(m.groups()):
        return default
    return float(m.group(1) or 0) * 60 + float(m.group(2) or 0)


class PtzController:
    """Manages PTZ state, rate-limited movement dispatch, and persistent presets."""

    def __init__(
        self,
        state_json: str = STATE_JSON,
        presets_json: str = PRESETS_JSON,
        min_interval: float = PTZ_MIN_INTERVAL,
        go2rtc_url: str = GO2RTC_URL,
    ) -> None:
        self.state_json = state_json
        self.presets_json = presets_json
        self.min_interval = min_interval
        self.go2rtc_url = go2rtc_url.rstrip("/")
        self._lock = threading.Lock()
        self._last_move: dict[str, float] = {}
        self._last_dir: dict[str, int] = {}
        self._move_gen: dict[str, int] = {}
        self._positions: dict[str, tuple[float, float]] = {}
        self._presets: dict[str, dict[str, dict[str, Any]]] = self._load_presets()

    def _load_presets(self) -> dict[str, dict[str, dict[str, Any]]]:
        try:
            if os.path.isfile(self.presets_json):
                with open(self.presets_json, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    return data
        except Exception:
            pass
        return {}

    def _save_presets(self) -> None:
        try:
            os.makedirs(os.path.dirname(self.presets_json) or ".", exist_ok=True)
            with open(self.presets_json, "w", encoding="utf-8") as f:
                json.dump(self._presets, f, indent=2)
        except OSError:
            pass

    def get_position(self, cam_name: str) -> tuple[float, float]:
        with self._lock:
            return self._positions.get(cam_name, (0.0, 0.0))

    def get_presets(self, cam_name: str) -> list[dict[str, Any]]:
        with self._lock:
            cam_presets = self._presets.get(cam_name, {})
            return [
                {"token": tok, "name": info.get("name", tok), "pan": info.get("pan", 0.0), "tilt": info.get("tilt", 0.0)}
                for tok, info in sorted(cam_presets.items())
            ]

    def set_preset(self, cam_name: str, name: str = "", token: str = "") -> str:
        with self._lock:
            cam_presets = self._presets.setdefault(cam_name, {})
            if not token:
                for idx in range(1, 5):
                    cand = str(idx)
                    if cand not in cam_presets:
                        token = cand
                        break
                else:
                    token = "1"
            pan, tilt = self._positions.get(cam_name, (0.0, 0.0))
        motor = self.read_position(cam_name)
        with self._lock:
            cam_presets = self._presets.setdefault(cam_name, {})
            entry: dict[str, Any] = {"name": name or f"Preset {token}"}
            if motor is not None:
                vertical, horizontal = motor
                pan, tilt = motor_to_onvif(vertical, horizontal)
                entry.update(vertical=vertical, horizontal=horizontal)
            entry.update(pan=round(pan, 3), tilt=round(tilt, 3))
            cam_presets[token] = entry
            self._save_presets()
            return token

    def remove_preset(self, cam_name: str, token: str) -> bool:
        with self._lock:
            cam_presets = self._presets.get(cam_name, {})
            if token in cam_presets:
                del cam_presets[token]
                self._save_presets()
                return True
            return False

    # ── Local control through the go2rtc fork ───────────────────────────────

    def _local(self, command: str, cam_name: str, body: dict[str, Any] | None = None,
               method: str = "POST") -> tuple[bool, Any]:
        """Call go2rtc /api/wyze/<command>; (ok, parsed JSON or error text)."""
        url = (
            f"{self.go2rtc_url}/api/wyze/{command}"
            f"?src={urllib.parse.quote(cam_name, safe='')}&wake=control"
        )
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(url, data=data, method=method)
        if data is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=8) as resp:
                raw = resp.read().decode("utf-8", errors="ignore")
            try:
                return True, json.loads(raw) if raw.strip() else {}
            except ValueError:
                return True, raw
        except urllib.error.HTTPError as ex:
            detail = ex.read().decode("utf-8", errors="ignore").strip()[:160]
            return False, f"HTTP {ex.code} {detail}"
        except Exception as ex:
            return False, str(ex)

    def read_position(self, cam_name: str) -> tuple[int, int] | None:
        """Motor (vertical, horizontal) from the camera, or None if unavailable."""
        ok, data = self._local("ptz_state", cam_name, method="GET")
        if ok and isinstance(data, dict) and "vertical" in data and "horizontal" in data:
            try:
                return int(data["vertical"]), int(data["horizontal"])
            except (TypeError, ValueError):
                return None
        return None

    def _goto(self, cam_name: str, vertical: int, horizontal: int) -> tuple[bool, Any]:
        vertical = max(0, min(V_MAX, int(vertical)))
        horizontal = max(0, min(H_MAX, int(horizontal)))
        ok, data = self._local("ptz_position", cam_name, {"vertical": vertical, "horizontal": horizontal})
        if ok:
            with self._lock:
                self._positions[cam_name] = motor_to_onvif(vertical, horizontal)
        return ok, data

    def _rotate(self, cam_name: str, direction: int, speed: int = 5) -> tuple[bool, Any]:
        return self._local("rotate_action", cam_name, {"direction": direction, "speed": max(1, min(9, speed))})

    def stop(self, cam_name: str) -> dict[str, Any]:
        """Stop a ContinuousMove. Never debounced."""
        with self._lock:
            self._move_gen[cam_name] = self._move_gen.get(cam_name, 0) + 1
            self._last_dir[cam_name] = DIR_STOP
        ok, data = self._rotate(cam_name, DIR_STOP)
        print(f"[ptz] {cam_name} stop -> {'ok' if ok else data}", flush=True)
        return {"ok": ok, "action": "stop", **({} if ok else {"error": data})}

    def _local_move(self, cam_name: str, mode: str, pan: float, tilt: float,
                    home: bool, preset_token: str, timeout: float) -> tuple[bool, str, Any]:
        """Run one PTZ request over the local path; (ok, action, detail)."""
        if home:
            ok, data = self._local("reset_rotation", cam_name, {})
            if ok:
                with self._lock:
                    self._positions[cam_name] = (0.0, 0.0)
            return ok, "home", data

        if preset_token:
            with self._lock:
                preset = dict(self._presets.get(cam_name, {}).get(preset_token) or {})
            if "vertical" in preset and "horizontal" in preset:
                ok, data = self._goto(cam_name, preset["vertical"], preset["horizontal"])
            elif preset:
                vertical, horizontal = onvif_to_motor(float(preset.get("pan", 0.0)), float(preset.get("tilt", 0.0)))
                ok, data = self._goto(cam_name, vertical, horizontal)
            else:
                return False, "preset", f"unknown preset {preset_token}"
            return ok, "preset", data

        if mode == "absolute":
            vertical, horizontal = onvif_to_motor(pan, tilt)
            ok, data = self._goto(cam_name, vertical, horizontal)
            return ok, "goto", data

        if mode == "continuous":
            if abs(pan) < 0.01 and abs(tilt) < 0.01:
                stopped = self.stop(cam_name)
                return stopped["ok"], "stop", stopped.get("error", "")
            if abs(pan) >= abs(tilt):
                direction, speed_in = (DIR_RIGHT if pan > 0 else DIR_LEFT), abs(pan)
            else:
                direction, speed_in = (DIR_UP if tilt > 0 else DIR_DOWN), abs(tilt)
            ok, data = self._rotate(cam_name, direction, round(speed_in * 9))
            if ok:
                with self._lock:
                    gen = self._move_gen.get(cam_name, 0) + 1
                    self._move_gen[cam_name] = gen
                    self._last_dir[cam_name] = direction
                timer = threading.Timer(timeout, self._auto_stop, args=(cam_name, gen))
                timer.daemon = True
                timer.start()
            return ok, "move", data

        # "step" (dashboard arrows) and "relative" (ONVIF RelativeMove):
        # read where the motor is, then go to an absolute target.
        pos = self.read_position(cam_name)
        if pos is None:
            return False, mode, "could not read PTZ position"
        vertical, horizontal = pos
        if mode == "relative":
            horizontal -= round(pan * H_MAX / 2)
            vertical -= round(tilt * V_MAX / 2)
        else:
            if abs(pan) >= abs(tilt):
                horizontal += -PTZ_STEP_DEGREES if pan > 0 else PTZ_STEP_DEGREES
            else:
                vertical += -PTZ_STEP_DEGREES if tilt > 0 else PTZ_STEP_DEGREES
        ok, data = self._goto(cam_name, vertical, horizontal)
        return ok, mode, data

    def _auto_stop(self, cam_name: str, gen: int) -> None:
        with self._lock:
            if self._move_gen.get(cam_name) != gen:
                return
        print(f"[ptz] {cam_name} continuous move timed out; stopping", flush=True)
        self.stop(cam_name)

    def move(
        self,
        cam_name: str,
        mac: str,
        model: str,
        pan: float = 0.0,
        tilt: float = 0.0,
        home: bool = False,
        preset_token: str = "",
        force: bool = False,
        mode: str = "step",
        timeout: float = PTZ_CONTINUOUS_TIMEOUT,
    ) -> dict[str, Any]:
        """Rate-limited PTZ move/home/preset.

        mode: "step" (dashboard arrow, fixed degrees), "continuous" (ONVIF
        ContinuousMove, runs until stop() or timeout), "relative" or
        "absolute" (ONVIF generic -1..1 spaces). Tries the local go2rtc
        control path first, then falls back to the Wyze Cloud API.
        """
        now = time.monotonic()
        with self._lock:
            last = self._last_move.get(cam_name, 0.0)
            if not force and not home and not preset_token and (now - last) < self.min_interval:
                # A repeated ContinuousMove in the same direction only refreshes
                # the auto-stop; a new direction or a stop is never dropped.
                if mode != "continuous" or self._last_dir.get(cam_name) == self._continuous_dir(pan, tilt):
                    return {"ok": True, "debounced": True}
            self._last_move[cam_name] = now

            cur_pan, cur_tilt = self._positions.get(cam_name, (0.0, 0.0))
            if home:
                new_pan, new_tilt = 0.0, 0.0
            elif preset_token and preset_token in self._presets.get(cam_name, {}):
                p = self._presets[cam_name][preset_token]
                new_pan, new_tilt = float(p.get("pan", 0.0)), float(p.get("tilt", 0.0))
            elif mode == "absolute":
                new_pan, new_tilt = max(-1.0, min(1.0, pan)), max(-1.0, min(1.0, tilt))
            else:
                new_pan = max(-1.0, min(1.0, cur_pan + pan * 0.25))
                new_tilt = max(-1.0, min(1.0, cur_tilt + tilt * 0.25))
            self._positions[cam_name] = (new_pan, new_tilt)

        ok, action, detail = self._local_move(cam_name, mode, pan, tilt, home, preset_token, timeout)
        if ok:
            print(f"[ptz] {cam_name} {action} (local) ok", flush=True)
            return {"ok": True, "action": action, "path": "local"}
        print(f"[ptz] {cam_name} {action} local control failed ({detail}); trying Wyze Cloud", flush=True)

        return self._dispatch_wyze_cloud(
            mac=mac,
            model=model,
            pan=pan,
            tilt=tilt,
            home=home,
            preset_token=preset_token,
        )

    @staticmethod
    def _continuous_dir(pan: float, tilt: float) -> int:
        if abs(pan) < 0.01 and abs(tilt) < 0.01:
            return DIR_STOP
        if abs(pan) >= abs(tilt):
            return DIR_RIGHT if pan > 0 else DIR_LEFT
        return DIR_UP if tilt > 0 else DIR_DOWN

    def _dispatch_wyze_cloud(
        self,
        mac: str,
        model: str,
        pan: float,
        tilt: float,
        home: bool = False,
        preset_token: str = "",
    ) -> dict[str, Any]:
        try:
            with open(self.state_json, "r", encoding="utf-8") as f:
                state = json.load(f)
            auth = state.get("auth") or {}
            token = auth.get("access_token")
            phone_id = auth.get("phone_id") or "wyze-protect-bridge"
            if not token:
                return {"ok": False, "error": "no access_token in state.json"}

            if home:
                action_key = "reset_rotation"
                params: dict[str, Any] = {}
            elif preset_token:
                action_key = "cruise_point"
                params = {"cruise_point": str(preset_token)}
            else:
                action_key = "ptz_move"
                params = {
                    "pan": round(max(-1.0, min(1.0, pan)), 2),
                    "tilt": round(max(-1.0, min(1.0, tilt)), 2),
                }

            payload = {
                "phone_id": phone_id,
                "app_name": "com.hualai",
                "app_version": "3.26.0.19",
                "app_ver": "com.hualai___3.26.0.19",
                "sc": "a626948714654991afd3c0dbd7cdb901",
                "sv": "c86fa16fc99d4d6580f82ef3b942e586",
                "ts": int(time.time() * 1000),
                "access_token": token,
                "provider_key": model,
                "instance_id": mac,
                "action_key": action_key,
                "action_params": params,
                "custom_string": "",
            }
            req = urllib.request.Request(
                "https://api.wyzecam.com/app/v2/auto/run_action",
                data=json.dumps(payload).encode("utf-8"),
                headers={
                    "Content-Type": "application/json",
                    "User-Agent": "wyze_ios_3.26.0.19",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=8) as resp:
                body = resp.read().decode("utf-8", errors="ignore")
                print(
                    f"[ptz] {mac} {action_key} {params} -> {resp.status} {body[:160]}",
                    flush=True,
                )
                ok = resp.status == 200
                try:
                    result = (json.loads(body).get("data") or {}).get("result")
                    # run_action answers HTTP 200 even when the camera did
                    # not act; data.result 1 is the only success value.
                    if result is not None and int(result) != 1:
                        ok = False
                except (ValueError, TypeError, AttributeError):
                    pass
                return {"ok": ok, "action": action_key, "path": "cloud", "response": body}
        except Exception as ex:
            print(f"[ptz] error for {mac}: {ex}", flush=True)
            return {"ok": False, "error": str(ex)}
