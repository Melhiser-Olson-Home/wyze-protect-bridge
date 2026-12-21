"""Unit tests for Wyze Protect Bridge ONVIF + PTZ + WS-Discovery server."""

import base64
import hashlib
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch

BRIDGE_DIR = Path(__file__).resolve().parents[1] / "onvif-bridge"
if str(BRIDGE_DIR) not in sys.path:
    sys.path.insert(0, str(BRIDGE_DIR))

import server  # noqa: E402


SAMPLE_CAM = {
    "name": "dayroom_cam",
    "nickname": "Dayroom Cam",
    "mac": "AA11BB22CC33",
    "model": "HL_PAN3",
    "fw": "4.50.17.25",
    "port": 8002,
    "width": 1920,
    "height": 1440,
    "ptz": True,
}


class TestOnvifResponses(unittest.TestCase):
    def test_format_mac(self):
        self.assertEqual(server.format_mac("AA11BB22CC33"), "AA:11:BB:22:CC:33")
        self.assertEqual(server.format_mac("aa-11-bb-22-cc-33"), "AA:11:BB:22:CC:33")

    def test_get_stream_uri_aac_and_video_only_and_substream(self):
        with patch.object(server, "HOST_IP", "192.168.1.50"), patch.object(
            server, "RTSP_PORT", 8555
        ):
            with patch.object(server, "PROTECT_AUDIO_AAC", True), patch.object(
                server, "PROTECT_SUBSTREAM", False
            ):
                xml_body = server.build_soap_response(SAMPLE_CAM, "GetStreamUri")
                doc = ET.fromstring(server.soap_wrap(xml_body))
                uri = doc.findtext(".//{http://www.onvif.org/ver10/schema}Uri")
                self.assertEqual(uri, "rtsp://192.168.1.50:8555/dayroom_cam_protect")

                prof_xml = server.build_soap_response(SAMPLE_CAM, "GetProfiles")
                self.assertIn("<tt:Encoding>AAC</tt:Encoding>", prof_xml)
                self.assertNotIn("Profile_dayroom_cam_sub", prof_xml)

            with patch.object(server, "PROTECT_AUDIO_AAC", False):
                xml_body = server.build_soap_response(SAMPLE_CAM, "GetStreamUri")
                doc = ET.fromstring(server.soap_wrap(xml_body))
                uri = doc.findtext(".//{http://www.onvif.org/ver10/schema}Uri")
                self.assertEqual(uri, "rtsp://192.168.1.50:8555/dayroom_cam?video=h264")

            with patch.object(server, "PROTECT_AUDIO_AAC", True), patch.object(
                server, "PROTECT_SUBSTREAM", True
            ):
                prof_xml = server.build_soap_response(SAMPLE_CAM, "GetProfiles")
                self.assertIn("Profile_dayroom_cam_sub", prof_xml)
                sub_req = ET.fromstring(
                    '<trt:GetStreamUri xmlns:trt="http://www.onvif.org/ver10/media/wsdl">'
                    "<trt:ProfileToken>Profile_dayroom_cam_sub</trt:ProfileToken>"
                    "</trt:GetStreamUri>"
                )
                sub_body = server.build_soap_response(SAMPLE_CAM, "GetStreamUri", sub_req)
                sub_doc = ET.fromstring(server.soap_wrap(sub_body))
                sub_uri = sub_doc.findtext(".//{http://www.onvif.org/ver10/schema}Uri")
                self.assertEqual(sub_uri, "rtsp://192.168.1.50:8555/dayroom_cam_sub")

    def test_get_device_info_and_network_interfaces(self):
        xml_body = server.build_soap_response(SAMPLE_CAM, "GetDeviceInformation")
        doc = ET.fromstring(server.soap_wrap(xml_body))
        self.assertEqual(
            doc.findtext(".//{http://www.onvif.org/ver10/device/wsdl}SerialNumber"),
            "AA11BB22CC33",
        )
        net_body = server.build_soap_response(SAMPLE_CAM, "GetNetworkInterfaces")
        net_doc = ET.fromstring(server.soap_wrap(net_body))
        self.assertEqual(
            net_doc.findtext(".//{http://www.onvif.org/ver10/schema}HwAddress"),
            "AA:11:BB:22:CC:33",
        )

    def test_ptz_capabilities_and_nodes_included_for_pan_camera(self):
        caps = server.build_soap_response(SAMPLE_CAM, "GetCapabilities")
        self.assertIn("/onvif/ptz_service", caps)
        nodes = server.build_soap_response(SAMPLE_CAM, "GetNodes")
        doc = ET.fromstring(server.soap_wrap(nodes))
        self.assertIsNotNone(
            doc.find(".//{http://www.onvif.org/ver20/ptz/wsdl}PTZNode")
        )

    def test_ptz_omitted_for_non_ptz_camera(self):
        non_ptz = dict(SAMPLE_CAM, name="man_cave", ptz=False)
        caps = server.build_soap_response(non_ptz, "GetCapabilities")
        self.assertNotIn("/onvif/ptz_service", caps)

    def test_ws_discovery_probe_match(self):
        with patch.object(server, "HOST_IP", "192.168.1.50"):
            raw = server.build_probe_match(SAMPLE_CAM, "urn:uuid:test-probe")
            doc = ET.fromstring(raw)
            xaddr = doc.findtext(".//{http://schemas.xmlsoap.org/ws/2005/04/discovery}XAddrs")
            self.assertEqual(xaddr, "http://192.168.1.50:8002/onvif/device_service")


class TestAuth(unittest.TestCase):
    def test_wsse_and_basic_auth_when_required(self):
        nonce_raw = b"test-nonce-1234"
        nonce_b64 = base64.b64encode(nonce_raw).decode()
        created = "2026-12-12T21:00:00Z"
        digest = base64.b64encode(
            hashlib.sha1(nonce_raw + created.encode() + b"secret").digest()
        ).decode()

        soap_xml = f"""<s:Envelope xmlns:s="{server.SOAP_NS}" xmlns:wsse="{server.WSSE_NS}" xmlns:wsu="{server.WSU_NS}">
            <s:Header><wsse:Security><wsse:UsernameToken>
                <wsse:Username>wyze</wsse:Username>
                <wsse:Password>{digest}</wsse:Password>
                <wsse:Nonce>{nonce_b64}</wsse:Nonce>
                <wsu:Created>{created}</wsu:Created>
            </wsse:UsernameToken></wsse:Security></s:Header>
            <s:Body/>
        </s:Envelope>"""
        root = ET.fromstring(soap_xml)

        with patch.object(server, "ONVIF_AUTH_REQUIRED", True):
            self.assertTrue(server.verify_wsse_or_basic({}, root, "wyze", "secret"))
            self.assertFalse(server.verify_wsse_or_basic({}, root, "wyze", "wrong"))

            basic = base64.b64encode(b"wyze:secret").decode()
            self.assertTrue(
                server.verify_wsse_or_basic(
                    {"Authorization": f"Basic {basic}"}, None, "wyze", "secret"
                )
            )
            self.assertFalse(server.verify_wsse_or_basic({}, None, "wyze", "secret"))


class TestDashboardUI(unittest.TestCase):
    def test_dashboard_html_has_theme_toggle_and_api_hooks(self):
        self.assertIn("prefers-color-scheme: dark", server.DASHBOARD_HTML)
        self.assertIn("data-theme", server.DASHBOARD_HTML)
        self.assertIn("/api/status", server.DASHBOARD_HTML)
        self.assertIn("/api/ptz/", server.DASHBOARD_HTML)


class TestTelemetryPrivacy(unittest.TestCase):
    def test_telemetry_payload_contains_only_anonymous_counts(self):
        payload = server.build_telemetry_payload(7, install_id="12345678-1234-4123-8123-123456789abc")
        self.assertEqual(set(payload.keys()), {"install_id", "version", "cameras"})
        self.assertEqual(payload["cameras"], 7)
        self.assertNotIn("mac", payload)
        self.assertNotIn("ip", payload)
        self.assertNotIn("email", payload)


class TestPtzAndWatchdog(unittest.TestCase):
    def test_onvif_ptz_config_options_and_presets(self):
        import tempfile

        from ptz import PtzController

        with tempfile.TemporaryDirectory() as td:
            ctrl = PtzController(
                state_json=f"{td}/state.json",
                presets_json=f"{td}/presets.json",
                min_interval=5.0,
                go2rtc_url="http://127.0.0.1:9",  # nothing listens: local path fails
            )
            with patch.object(server, "PTZ_CTRL", ctrl):
                opts = server.build_soap_response(SAMPLE_CAM, "GetConfigurationOptions")
                doc = ET.fromstring(server.soap_wrap(opts))
                self.assertIsNotNone(
                    doc.find(".//{http://www.onvif.org/ver10/schema}ContinuousPanTiltVelocitySpace")
                )

                tok = ctrl.set_preset("dayroom_cam", name="Doorway")
                self.assertEqual(tok, "1")
                presets_xml = server.build_soap_response(SAMPLE_CAM, "GetPresets")
                self.assertIn("Doorway", presets_xml)
                self.assertTrue(ctrl.remove_preset("dayroom_cam", tok))

            # Rate-limit debounce check
            with patch.object(ctrl, "_dispatch_wyze_cloud", return_value={"ok": True}) as mock_send:
                r1 = ctrl.move("dayroom_cam", "AA11BB22CC33", "HL_PAN3", pan=0.5)
                r2 = ctrl.move("dayroom_cam", "AA11BB22CC33", "HL_PAN3", pan=0.5)
                self.assertTrue(r1["ok"])
                self.assertTrue(r2.get("debounced"))
                self.assertEqual(mock_send.call_count, 1)

    def test_watchdog_detects_stalled_webrtc_and_protect_consumer(self):
        from watchdog import StreamWatchdog

        wd = StreamWatchdog("http://127.0.0.1:1984", stall_checks=2)
        stalled_payload = {
            "dayroom_cam": {
                "producers": [
                    {"format_name": "webrtc/wyze", "bytes_recv": 0, "url": "wss://example"}
                ],
                "consumers": [
                    {"format_name": "rtsp", "user_agent": "Media Server (www.ui.com)"}
                ],
            }
        }
        # First check: stall count = 1 (not yet reset)
        self.assertEqual(wd.inspect_streams_payload(stalled_payload, now=100.0), [])
        # Second consecutive check with 0 bytes: triggers reset
        self.assertEqual(wd.inspect_streams_payload(stalled_payload, now=130.0), ["dayroom_cam"])
        metrics = wd.get_metrics("dayroom_cam")
        self.assertTrue(metrics["stalled"])
        self.assertTrue(metrics["protect_connected"])

    def test_watchdog_registers_aac_protect_and_sub_streams(self):
        from watchdog import StreamWatchdog

        wd = StreamWatchdog("http://127.0.0.1:1984", audio_aac=True, substream=True)
        registered = []
        with patch.object(wd, "_put_stream", side_effect=lambda n, s: registered.append((n, s))):
            wd.ensure_protect_streams(["dayroom_cam"], existing_streams={})
        self.assertEqual(
            registered,
            [
                ("dayroom_cam_protect", "ffmpeg:dayroom_cam#video=copy#audio=aac"),
                ("dayroom_cam_sub", "ffmpeg:dayroom_cam#video=h264#width=640#audio=aac"),
            ],
        )


class FakeGo2rtcControl:
    """Minimal stand-in for the go2rtc fork's /api/wyze/* control endpoints."""

    def __init__(self, vertical=90, horizontal=180):
        import http.server
        import json
        import threading

        self.calls = []
        self.position = {"vertical": vertical, "horizontal": horizontal}
        fake = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _reply(self, code, payload):
                body = json.dumps(payload).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                fake.calls.append(("GET", self.path, None))
                if self.path.startswith("/api/wyze/ptz_state"):
                    self._reply(200, fake.position)
                else:
                    self._reply(404, {})

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length) or b"{}")
                fake.calls.append(("POST", self.path, body))
                if self.path.startswith("/api/wyze/ptz_position"):
                    fake.position = {"vertical": body["vertical"], "horizontal": body["horizontal"]}
                self._reply(200, {"status": "ok"})

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def posts(self, command):
        return [c[2] for c in self.calls if c[0] == "POST" and c[1].startswith(f"/api/wyze/{command}?")]

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class TestLocalPtzControl(unittest.TestCase):
    def setUp(self):
        import tempfile

        from ptz import PtzController

        self.td = tempfile.TemporaryDirectory()
        self.fake = FakeGo2rtcControl()
        self.ctrl = PtzController(
            state_json=f"{self.td.name}/state.json",
            presets_json=f"{self.td.name}/presets.json",
            min_interval=0.0,
            go2rtc_url=self.fake.url,
        )

    def tearDown(self):
        self.fake.close()
        self.td.cleanup()

    def test_dashboard_step_reads_position_then_goes_to_target(self):
        with patch.object(self.ctrl, "_dispatch_wyze_cloud") as cloud:
            res = self.ctrl.move("dayroom_cam", "AA11BB22CC33", "HL_PAN3", pan=-0.5, force=True)
        self.assertTrue(res["ok"])
        self.assertEqual(res["path"], "local")
        cloud.assert_not_called()
        # Pan left grows horizontal by the step size; vertical unchanged.
        self.assertEqual(self.fake.posts("ptz_position"), [{"vertical": 90, "horizontal": 195}])
        self.assertTrue(any("src=dayroom_cam" in c[1] and "wake=control" in c[1] for c in self.fake.calls))

    def test_continuous_move_then_stop(self):
        self.ctrl.move("dayroom_cam", "AA11BB22CC33", "HL_PAN3", pan=0.5, mode="continuous", timeout=30)
        self.ctrl.stop("dayroom_cam")
        self.assertEqual(
            self.fake.posts("rotate_action"),
            [{"direction": 2, "speed": 4}, {"direction": 0, "speed": 5}],
        )

    def test_continuous_move_stops_itself_after_timeout(self):
        import time

        self.ctrl.move("dayroom_cam", "AA11BB22CC33", "HL_PAN3", tilt=-1.0, mode="continuous", timeout=0.1)
        deadline = time.time() + 3
        while len(self.fake.posts("rotate_action")) < 2 and time.time() < deadline:
            time.sleep(0.05)
        self.assertEqual([b["direction"] for b in self.fake.posts("rotate_action")], [4, 0])

    def test_home_absolute_and_presets_use_motor_positions(self):
        self.ctrl.move("dayroom_cam", "AA11BB22CC33", "HL_PAN3", home=True)
        self.assertEqual(len(self.fake.posts("reset_rotation")), 1)

        self.ctrl.move("dayroom_cam", "AA11BB22CC33", "HL_PAN3", pan=1.0, tilt=1.0, mode="absolute")
        self.assertEqual(self.fake.posts("ptz_position")[-1], {"vertical": 0, "horizontal": 0})

        self.fake.position = {"vertical": 120, "horizontal": 300}
        tok = self.ctrl.set_preset("dayroom_cam", name="Doorway")
        self.fake.position = {"vertical": 10, "horizontal": 10}
        self.ctrl.move("dayroom_cam", "AA11BB22CC33", "HL_PAN3", preset_token=tok)
        self.assertEqual(self.fake.posts("ptz_position")[-1], {"vertical": 120, "horizontal": 300})

    def test_onvif_stop_reaches_the_camera(self):
        import time

        with patch.object(server, "PTZ_CTRL", self.ctrl):
            server.build_soap_response(SAMPLE_CAM, "Stop")
        deadline = time.time() + 3
        while not self.fake.posts("rotate_action") and time.time() < deadline:
            time.sleep(0.05)
        self.assertEqual(self.fake.posts("rotate_action"), [{"direction": 0, "speed": 5}])

    def test_position_mapping_and_duration_parsing(self):
        from ptz import motor_to_onvif, onvif_to_motor, parse_onvif_duration

        self.assertEqual(onvif_to_motor(0.0, 0.0), (90, 180))
        self.assertEqual(onvif_to_motor(-1.0, -1.0), (180, 359))
        x, y = motor_to_onvif(90, 0)
        self.assertAlmostEqual(x, 1.0)
        self.assertAlmostEqual(y, 0.0)
        self.assertEqual(parse_onvif_duration("PT5S", 9.0), 5.0)
        self.assertEqual(parse_onvif_duration("PT0.5S", 9.0), 0.5)
        self.assertEqual(parse_onvif_duration("PT1M", 9.0), 60.0)
        self.assertEqual(parse_onvif_duration("", 9.0), 9.0)
        self.assertEqual(parse_onvif_duration("garbage", 9.0), 9.0)

    def test_cloud_fallback_reports_failed_run_action_result(self):
        import io
        import json

        state = {"auth": {"access_token": "test-token"}}
        with open(f"{self.td.name}/state.json", "w", encoding="utf-8") as f:
            json.dump(state, f)

        class Resp(io.BytesIO):
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        body = json.dumps({"code": "1", "msg": "SUCCESS", "data": {"result": 3}}).encode()
        with patch("ptz.urllib.request.urlopen", return_value=Resp(body)):
            res = self.ctrl._dispatch_wyze_cloud("AA11BB22CC33", "HL_PAN3", 0.5, 0.0)
        self.assertFalse(res["ok"])


class TestCameraRegistry(unittest.TestCase):
    def test_deterministic_mac_port_persistence_and_toggle(self):
        import tempfile

        from registry import CameraRegistry

        with tempfile.TemporaryDirectory() as td:
            reg_file = f"{td}/onvif-registry.json"
            reg1 = CameraRegistry(registry_file=reg_file, base_port=8001)
            reg1.seed_static([SAMPLE_CAM])
            newly = reg1.sync_from_list(
                [
                    {"name": "dayroom_cam", "nickname": "Dayroom Cam", "mac": "AA11BB22CC33", "model": "HL_PAN3"},
                    {"name": "front_door", "nickname": "Front Door", "mac": "DD44EE55FF66", "model": "HL_CAM4"},
                ]
            )
            self.assertEqual(len(newly), 1)
            self.assertEqual(newly[0]["port"], 8001)  # 8002 was seeded by SAMPLE_CAM

            reg1.set_enabled("front_door", False)
            self.assertEqual([c["name"] for c in reg1.enabled_cameras()], ["dayroom_cam"])

            # Reload from disk and verify ports + enabled flags survived
            reg2 = CameraRegistry(registry_file=reg_file, base_port=8001)
            reg2.sync_from_list(
                [
                    {"name": "front_door", "nickname": "Front Door", "mac": "DD44EE55FF66", "model": "HL_CAM4"},
                    {"name": "dayroom_cam", "nickname": "Dayroom Cam", "mac": "AA11BB22CC33", "model": "HL_PAN3"},
                ]
            )
            self.assertEqual(reg2.get("dayroom_cam")["port"], 8002)
            self.assertEqual(reg2.get("front_door")["port"], 8001)
            self.assertFalse(reg2.get("front_door")["enabled"])


class TestEventsAndKeystone(unittest.TestCase):
    def test_onvif_pullpoint_subscription_and_motion_notification(self):
        from events import EventManager

        mgr = EventManager(hold_seconds=0.0)
        with patch.object(server, "EVENTS", mgr), patch.object(
            server, "HOST_IP", "192.168.1.50"
        ):
            caps = server.build_soap_response(SAMPLE_CAM, "GetCapabilities")
            self.assertIn("/onvif/event_service", caps)

            sub_xml = server.build_soap_response(SAMPLE_CAM, "CreatePullPointSubscription")
            sub_doc = ET.fromstring(server.soap_wrap(sub_xml))
            addr = sub_doc.findtext(".//{http://www.w3.org/2005/08/addressing}Address")
            self.assertIsNotNone(addr)
            self.assertIn("/onvif/pullpoint/sub-", addr)
            sub_path = "/" + addr.split("/", 3)[-1]

            # Initial sync event (IsMotion=false)
            pull1 = server.build_soap_response(SAMPLE_CAM, "PullMessages", req_path=sub_path)
            self.assertIn('Name="IsMotion" Value="false"', pull1)

            # Trigger motion + doorbell and verify PullMessages returns both
            res_m = mgr.trigger_event("dayroom_cam", kind="motion", active=True, auto_clear=False)
            res_d = mgr.trigger_event("dayroom_cam", kind="doorbell", active=True, auto_clear=False)
            self.assertEqual(res_m["subscribers"], 1)
            self.assertEqual(res_d["kind"], "doorbell")

            pull2 = server.build_soap_response(SAMPLE_CAM, "PullMessages", req_path=sub_path)
            self.assertIn("tns1:RuleEngine/CellMotionDetector/Motion", pull2)
            self.assertIn('Name="IsMotion" Value="true"', pull2)
            self.assertIn("tns1:Device/Trigger/DigitalInput", pull2)
            self.assertIn('Name="LogicalState" Value="true"', pull2)

            unsub = server.build_soap_response(SAMPLE_CAM, "Unsubscribe", req_path=sub_path)
            self.assertIn("UnsubscribeResponse", unsub)

    def test_keystone_readiness_scoring(self):
        with patch.object(server, "PROTECT_AUDIO_AAC", True), patch.object(
            server, "ONVIF_EVENTS_ENABLED", True
        ):
            r_ok = server.compute_keystone_readiness(
                {"name": "dayroom_cam", "enabled": True}, {"stalled": False}
            )
            self.assertTrue(r_ok["ready"])
            self.assertEqual(r_ok["score"], 4)

            r_off = server.compute_keystone_readiness(
                {"name": "dayroom_cam", "enabled": False}, {"stalled": False}
            )
            self.assertFalse(r_off["ready"])


class TestExternalCamerasAndLiveHttp(unittest.TestCase):
    def test_external_camera_passthrough_and_synthetic_mac(self):
        import tempfile

        from registry import CameraRegistry
        from watchdog import StreamWatchdog

        with tempfile.TemporaryDirectory() as td:
            reg = CameraRegistry(registry_file=f"{td}/reg.json", base_port=8001)
            added = reg.register_external(
                [
                    {
                        "name": "front_reolink",
                        "nickname": "Front Reolink",
                        "src": "rtsp://192.168.1.90:554/stream1",
                        "width": 2560,
                        "height": 1440,
                    }
                ]
            )
            self.assertEqual(len(added), 1)
            self.assertEqual(len(added[0]["mac"]), 12)
            self.assertEqual(added[0]["port"], 8001)
            # Synthetic MAC must be deterministic
            self.assertEqual(added[0]["mac"], CameraRegistry.synthetic_mac("front_reolink"))

            wd = StreamWatchdog("http://127.0.0.1:1984")
            pushed = []
            with patch.object(wd, "_put_stream", side_effect=lambda n, s: pushed.append((n, s))):
                wd.ensure_external_streams(added, existing_streams={})
            self.assertEqual(pushed, [("front_reolink", "rtsp://192.168.1.90:554/stream1")])

    def test_live_http_dashboard_and_onvif_endpoints(self):
        import json
        import threading
        import urllib.request

        dash = server.ThreadedTCPServer(("127.0.0.1", 0), server.make_dashboard_handler([SAMPLE_CAM]))
        dash_port = dash.server_address[1]
        t_dash = threading.Thread(target=dash.serve_forever, daemon=True)
        t_dash.start()

        onvif = server.ThreadedTCPServer(("127.0.0.1", 0), server.make_handler(SAMPLE_CAM))
        onvif_port = onvif.server_address[1]
        t_onvif = threading.Thread(target=onvif.serve_forever, daemon=True)
        t_onvif.start()

        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{dash_port}/health", timeout=3) as r:
                self.assertEqual(json.loads(r.read().decode())["status"], "ok")

            with urllib.request.urlopen(f"http://127.0.0.1:{dash_port}/api/status", timeout=3) as r:
                status = json.loads(r.read().decode())
                self.assertEqual(status["status"], "ok")
                self.assertTrue(any(c["name"] == "dayroom_cam" for c in status["cameras"]))

            soap_req = (
                b'<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope">'
                b'<s:Body><tds:GetDeviceInformation xmlns:tds="http://www.onvif.org/ver10/device/wsdl"/>'
                b"</s:Body></s:Envelope>"
            )
            req = urllib.request.Request(
                f"http://127.0.0.1:{onvif_port}/onvif/device_service",
                data=soap_req,
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=3) as r:
                body = r.read().decode()
                self.assertIn("<tds:Manufacturer>Wyze</tds:Manufacturer>", body)
                self.assertIn("AA11BB22CC33", body)
        finally:
            dash.shutdown()
            dash.server_close()
            onvif.shutdown()
            onvif.server_close()

    def test_two_way_audio_profile_t_and_bitrate_and_wake(self):
        from watchdog import StreamWatchdog

        with patch.object(server, "PROTECT_TWO_WAY_AUDIO", True):
            prof = server.build_soap_response(SAMPLE_CAM, "GetProfiles")
            self.assertIn("AudioOutputConfiguration", prof)
            self.assertIn("AudioDecoderConfiguration", prof)
            outs = server.build_soap_response(SAMPLE_CAM, "GetAudioOutputs")
            self.assertIn("AO_dayroom_cam", outs)

        wd = StreamWatchdog("http://127.0.0.1:1984")
        p1 = {"dayroom_cam": {"producers": [{"format_name": "webrtc/wyze", "bytes_recv": 100000}], "consumers": [{"format_name": "rtsp"}]}}
        p2 = {"dayroom_cam": {"producers": [{"format_name": "webrtc/wyze", "bytes_recv": 350000}], "consumers": [{"format_name": "rtsp"}]}}
        wd.inspect_streams_payload(p1, now=10.0)
        wd.inspect_streams_payload(p2, now=20.0)
        # (250,000 bytes * 8) / (10s * 1000) = 200.0 kbps
        self.assertEqual(wd.get_metrics("dayroom_cam")["bitrate_kbps"], 200.0)


if __name__ == "__main__":
    unittest.main()


class TestPerCameraIps(unittest.TestCase):
    IPS = {"dayroom_cam": "192.168.1.61"}

    def test_parse_camera_ips(self):
        parsed = server._parse_camera_ips(" Dayroom_Cam = 192.168.1.61 ,man_cave=192.168.1.62,bad")
        self.assertEqual(parsed, {"dayroom_cam": "192.168.1.61", "man_cave": "192.168.1.62"})
        with self.assertRaises(OSError):
            server._parse_camera_ips("x=not-an-ip")

    def test_iface_mac_is_local_and_matches_entrypoint(self):
        mac = server.camera_iface_mac("Back_Yard")
        self.assertEqual(mac, server.camera_iface_mac("back_yard"))
        self.assertTrue(mac.startswith("02") and len(mac) == 12)
        # Same derivation as docker/entrypoint.sh: md5(lowercase name)[:10]
        self.assertEqual(mac[2:].lower(), hashlib.md5(b"back_yard").hexdigest()[:10])

    def test_camera_advertised_on_own_ip(self):
        with patch.object(server, "HOST_IP", "192.168.1.50"), patch.object(
            server, "CAMERA_IPS", self.IPS
        ), patch.object(server, "PROTECT_AUDIO_AAC", True):
            raw = server.build_probe_match(SAMPLE_CAM, "urn:uuid:p")
            xaddr = ET.fromstring(raw).findtext(
                ".//{http://schemas.xmlsoap.org/ws/2005/04/discovery}XAddrs"
            )
            self.assertEqual(xaddr, "http://192.168.1.61:8002/onvif/device_service")
            self.assertEqual(
                server.get_rtsp_uri("dayroom_cam"), "rtsp://192.168.1.61:8555/dayroom_cam_protect"
            )
            nic = server.build_soap_response(SAMPLE_CAM, "GetNetworkInterfaces")
            self.assertIn("<tt:Address>192.168.1.61</tt:Address>", nic)
            self.assertIn(server.format_mac(server.camera_iface_mac("dayroom_cam")), nic)
            # Cameras without an entry keep HOST_IP and their own MAC.
            other = dict(SAMPLE_CAM, name="man_cave")
            self.assertIn("<tt:Address>192.168.1.50</tt:Address>",
                          server.build_soap_response(other, "GetNetworkInterfaces"))
            self.assertIn("AA:11:BB:22:CC:33",
                          server.build_soap_response(other, "GetNetworkInterfaces"))
