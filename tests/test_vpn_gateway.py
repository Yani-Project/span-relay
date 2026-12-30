import json
import plistlib
import socketserver
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler
from pathlib import Path

from codex_model_manager.vpn_gateway import LanHaiGateway, VPNGatewayError


class _ThreadingUnixServer(
    socketserver.ThreadingMixIn, socketserver.UnixStreamServer
):
    daemon_threads = True
    allow_reuse_address = True


class _CoreHandler(BaseHTTPRequestHandler):
    def log_message(self, _format, *_args):
        return

    def _json(self, status, payload):
        encoded = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def _record(self, body=None):
        self.server.requests.append((self.command, self.path, body))

    def do_GET(self):
        self._record()
        if self.path == "/v1/connections":
            self._json(200, self.server.connections)
            return
        if self.path == "/v1/traffic":
            self._json(200, {"up": 2048, "down": 4096})
            return
        if self.path == "/v1/keep-connected":
            self._json(
                200,
                {
                    "enabled": self.server.keep_connected,
                    "supported": True,
                },
            )
            return
        if self.path == "/v1/advanced":
            self._json(
                200,
                {
                    "settings": self.server.advanced,
                    "runtime": {},
                    "nodes": ["hk-01"],
                },
            )
            return
        if self.path == "/v1/rules/options":
            self._json(
                200,
                {
                    "templates": [],
                    "regions": [],
                    "exits": [],
                    "devices": [],
                },
            )
            return
        if self.path == "/v1/status":
            self._json(
                200,
                {
                    "connected": False,
                    "node": "hk-01",
                    "mode": "rule",
                    "tun": True,
                    "secret": "secret-status",
                },
            )
            return
        if self.path in ("/v1/account", "/v1/account?cached=1"):
            self._json(
                200,
                {
                    "email": "owner@example.com",
                    "plan": "Pro",
                    "session_token": "secret-session",
                },
            )
            return
        if self.path == "/v1/nodes":
            self._json(
                200,
                {
                    "nodes": [
                        {
                            "id": "hk-01",
                            "name": "香港一区",
                            "region": "香港",
                            "latency_ms": 42,
                            "password": "secret-node-password",
                        }
                    ]
                },
            )
            return
        self._json(404, {"message": "not found"})

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length)) if length else {}
        self._record(body)
        if self.path == "/v1/login" and body.get("password") != "pw":
            self._json(400, {"message": "账号或密码错误"})
            return
        if self.path == "/v1/connections/close":
            self.server.connections = [
                item
                for item in self.server.connections
                if item.get("id") != body.get("id")
            ]
        if self.path == "/v1/advanced":
            self.server.advanced = body
            self._json(200, {"ok": True})
            return
        if self.path == "/v1/keep-connected":
            self.server.keep_connected = bool(body.get("enabled"))
            self._json(
                200,
                {
                    "enabled": self.server.keep_connected,
                    "supported": True,
                },
            )
            return
        self._json(200, {})


class LanHaiGatewayTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.app = root / "蓝海加速.app"
        contents = self.app / "Contents"
        contents.mkdir(parents=True)
        with (contents / "Info.plist").open("wb") as handle:
            plistlib.dump(
                {
                    "CFBundleIdentifier": "com.sivro.mac.sf023af80",
                    "CFBundleShortVersionString": "1.6.5",
                },
                handle,
            )
        self.helper_dir = root / "helper"
        self.helper_dir.mkdir()
        (self.helper_dir / "LanHaiJiaSu-core").write_bytes(b"test-core")
        (self.helper_dir / "VERSION").write_text(
            "1.6.5\n", encoding="utf-8"
        )
        self.socket_path = root / "core.sock"
        self.core = _ThreadingUnixServer(
            str(self.socket_path), _CoreHandler
        )
        self.core.requests = []
        self.core.connections = [
            {
                "id": "conn-1",
                "host": "api.example.com:443",
                "process": "Example App",
                "protocol": "tls",
                "network": "tcp",
                "route": "日本 01",
                "up": 2048,
                "down": 4096,
                "created_at": 1798547355198,
                "live": True,
            },
            {
                "id": "conn-2",
                "host": "closed.example.com:443",
                "live": False,
            },
        ]
        self.core.keep_connected = False
        self.core.advanced = {
            "custom_rules": [],
            "chain_enabled": False,
            "chains": [],
            "lan_share": False,
            "lan_port": 7890,
        }
        self.thread = threading.Thread(
            target=self.core.serve_forever, daemon=True
        )
        self.thread.start()
        self.gateway = LanHaiGateway(
            self.app, self.socket_path, self.helper_dir
        )

    def tearDown(self):
        self.core.shutdown()
        self.core.server_close()
        self.thread.join(timeout=2)
        self.temp.cleanup()

    def test_snapshot_projects_only_public_account_and_node_fields(self):
        snapshot = self.gateway.snapshot()

        self.assertTrue(snapshot["installed"])
        self.assertEqual(snapshot["source"], "bundled_helper")
        self.assertTrue(snapshot["running"])
        self.assertTrue(snapshot["authenticated"])
        self.assertEqual(snapshot["account"]["email"], "owner@example.com")
        self.assertEqual(snapshot["nodes"][0]["name"], "香港一区")
        self.assertEqual(
            snapshot["speed"], {"upload": 2048, "download": 4096}
        )
        encoded = json.dumps(snapshot, ensure_ascii=False)
        for secret in (
            "secret-status",
            "secret-session",
            "secret-node-password",
        ):
            self.assertNotIn(secret, encoded)

    def test_login_forwards_credentials_only_to_official_core(self):
        snapshot = self.gateway.login("owner@example.com", "pw")
        login = [
            request
            for request in self.core.requests
            if request[:2] == ("POST", "/v1/login")
        ]

        self.assertEqual(len(login), 1)
        self.assertEqual(
            login[0][2],
            {"email": "owner@example.com", "password": "pw"},
        )
        self.assertTrue(snapshot["authenticated"])
        with self.assertRaises(VPNGatewayError):
            self.gateway.login("owner@example.com", "wrong")

    def test_node_mapping_and_separate_latency_table_are_normalized(self):
        nodes = LanHaiGateway._public_nodes(
            {
                "nodes": {
                    "jp-01": {
                        "name": "东京一区",
                        "password": "must-not-leak",
                    }
                },
                "latency": {"jp-01": 37},
            }
        )
        self.assertEqual(
            nodes,
            [
                {
                    "id": "jp-01",
                    "name": "东京一区",
                    "region": "",
                    "protocol": "",
                    "latency_ms": 37,
                    "selected": False,
                }
            ],
        )

    def test_connect_and_disconnect_use_versioned_core_contract(self):
        self.gateway.connect("hk-01", "global", True)
        self.gateway.disconnect()
        posts = [
            request
            for request in self.core.requests
            if request[0] == "POST"
        ]

        self.assertIn(
            (
                "POST",
                "/v1/connect",
                {"node": "hk-01", "mode": "global", "tun": True},
            ),
            posts,
        )
        self.assertIn(("POST", "/v1/disconnect", {}), posts)

    def test_missing_socket_reports_installed_but_not_running(self):
        self.socket_path.unlink()
        snapshot = self.gateway.snapshot()
        self.assertTrue(snapshot["installed"])
        self.assertFalse(snapshot["running"])
        self.assertEqual(snapshot["nodes"], [])

    def test_refuses_unknown_core_version_before_socket_calls(self):
        (self.helper_dir / "VERSION").write_text(
            "1.6.6\n", encoding="utf-8"
        )
        snapshot = self.gateway.snapshot()

        self.assertTrue(snapshot["installed"])
        self.assertFalse(snapshot["compatible"])
        self.assertFalse(snapshot["running"])
        self.assertEqual(self.core.requests, [])

    def test_connection_activity_and_close_operations(self):
        connections = self.gateway.connections()
        self.assertEqual(len(connections), 1)
        self.assertEqual(connections[0]["host"], "api.example.com:443")
        self.assertEqual(connections[0]["process"], "Example App")
        self.assertEqual(connections[0]["upload"], 2048)
        self.assertEqual(connections[0]["download"], 4096)

        remaining = self.gateway.close_connection("conn-1")
        self.assertEqual(remaining, [])
        close = [
            request
            for request in self.core.requests
            if request[:2] == ("POST", "/v1/connections/close")
        ]
        self.assertEqual(close[-1][2], {"id": "conn-1"})

        self.core.connections = [
            {"id": "a", "host": "a.example", "live": True},
            {"id": "b", "host": "b.example", "live": True},
        ]
        self.assertEqual(self.gateway.close_all_connections(), [])

    def test_vpn_advanced_settings_round_trip(self):
        before = self.gateway.settings()
        self.assertFalse(before["keep_connected"])
        self.assertFalse(before["advanced"]["lan_share"])

        updated = self.gateway.save_settings(
            {
                "keep_connected": True,
                "lan_share": True,
                "lan_port": 8899,
                "custom_rules": [
                    {"kind": "domain", "target": "direct"}
                ],
                "chain_enabled": True,
                "chains": [{"name": "chain-a"}],
            }
        )
        self.assertTrue(updated["keep_connected"])
        self.assertTrue(updated["advanced"]["lan_share"])
        self.assertEqual(updated["advanced"]["lan_port"], 8899)
        self.assertTrue(updated["advanced"]["chain_enabled"])
        self.assertEqual(
            updated["advanced"]["custom_rules"][0]["target"], "direct"
        )


if __name__ == "__main__":
    unittest.main()
