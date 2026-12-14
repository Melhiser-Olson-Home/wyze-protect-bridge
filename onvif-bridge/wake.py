"""On-demand cloud wakeup & stream pre-warm for sleeping Wyze battery cameras and doorbells."""

from __future__ import annotations

import json
import time
import urllib.request
from typing import Any

WAKE_MODELS = {"GW_DBD", "AN_RSCW", "WVOD1", "HL_WCO2", "HL_DB2", "GW_BE1"}


def wake_wyze_camera(
    cam_name: str,
    mac: str,
    model: str,
    state_json: str = "/wyze-config/wyze-bridge.state.json",
    go2rtc_url: str = "http://127.0.0.1:1984",
    prewarm: bool = True,
) -> dict[str, Any]:
    """Send a Wyze Cloud wakeup action and optionally pre-warm the go2rtc stream."""
    cloud_ok = False
    cloud_err = ""
    try:
        with open(state_json, "r", encoding="utf-8") as f:
            state = json.load(f)
        auth = state.get("auth") or {}
        token = auth.get("access_token")
        phone_id = auth.get("phone_id") or "wyze-protect-bridge"
        if token:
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
                "action_key": "power_on",
                "action_params": {},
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
                cloud_ok = resp.status == 200
        else:
            cloud_err = "no access_token in state.json"
    except Exception as ex:
        cloud_err = str(ex)

    prewarm_ok = False
    if prewarm and go2rtc_url:
        try:
            with urllib.request.urlopen(
                f"{go2rtc_url.rstrip('/')}/api/frame.jpeg?src={cam_name}", timeout=8
            ) as r:
                prewarm_ok = r.status == 200 and len(r.read()) > 0
        except Exception:
            prewarm_ok = False

    return {
        "ok": cloud_ok or prewarm_ok,
        "camera": cam_name,
        "cloud_wake": cloud_ok,
        "prewarm": prewarm_ok,
        "error": "" if (cloud_ok or prewarm_ok) else cloud_err,
    }
