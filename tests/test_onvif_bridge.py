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

    def test_get_stream_uri_uses_h264_query(self):
        with patch.object(server, "HOST_IP", "192.168.1.50"), patch.object(
            server, "RTSP_PORT", 8555
        ):
            xml_body = server.build_soap_response(SAMPLE_CAM, "GetStreamUri")
            doc = ET.fromstring(server.soap_wrap(xml_body))
            uri = doc.findtext(".//{http://www.onvif.org/ver10/schema}Uri")
            self.assertEqual(uri, "rtsp://192.168.1.50:8555/dayroom_cam?video=h264")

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


if __name__ == "__main__":
    unittest.main()
