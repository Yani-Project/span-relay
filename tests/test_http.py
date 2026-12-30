import http.client
import json
import stat
import tempfile
import threading
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlencode

from codex_model_manager import __version__
from codex_model_manager.core import ModelManager
from codex_model_manager.desktop_export import ExportFileService
from codex_model_manager.server import create_server


class ManagerHTTPTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.codex_home = root / "codex"
        self.manager = ModelManager(self.codex_home, root / "manager")
        provider = {
            "name": "HTTP Test",
            "base_url": "https://example.invalid/v1/responses",
            "api_key": "http-secret-key-2468",
            "models": [
                {
                    "id": "http-model",
                    "display_name": "HTTP Model",
                    "context_window": 64000,
                    "modality": "text",
                }
            ],
        }
        record, verification_token = self.manager.issue_verification_token(
            provider, provider["models"][0]
        )
        provider["models"][0].update(
            {
                "enabled": True,
                "verification_token": verification_token,
            }
        )
        self.manager.save_state(
            {
                "active_model": "http-model",
                "providers": [provider],
            }
        )
        self.server = create_server(self.manager, port=0)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(
            target=self.server.serve_forever,
            kwargs={"poll_interval": 0.02},
            daemon=True,
        )
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.temp.cleanup()

    def request(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        request_headers = dict(headers or {})
        encoded = None
        if body is not None:
            encoded = json.dumps(body).encode("utf-8")
            request_headers.setdefault("Content-Type", "application/json")
        connection.request(method, path, body=encoded, headers=request_headers)
        response = connection.getresponse()
        raw = response.read()
        result = {
            "status": response.status,
            "headers": dict(response.getheaders()),
            "raw": raw,
        }
        connection.close()
        return result

    def test_page_security_headers_and_csp_safe_token_embedding(self):
        response = self.request("GET", "/")
        html = response["raw"].decode("utf-8")
        self.assertEqual(response["status"], 200)
        self.assertIn("default-src 'self'", response["headers"]["Content-Security-Policy"])
        self.assertIn(
            "frame-src https://docs.qq.com",
            response["headers"]["Content-Security-Policy"],
        )
        self.assertNotIn("__MANAGER_TOKEN__", html)
        self.assertNotIn("<script>", html)
        self.assertIn('<meta name="manager-token"', html)
        self.assertIn("<title>Span Relay</title>", html)
        self.assertNotIn("唯一模型入口", html)
        self.assertNotIn("<small>span_relay</small>", html)
        self.assertNotIn('id="defaultModelLabel"', html)
        self.assertIn('id="modelModal"', html)
        self.assertIn('id="modelCheckModal"', html)
        self.assertNotIn('id="saveBtn"', html)
        self.assertNotIn("保存草稿", html)
        self.assertIn("开启模型时检测", html)
        self.assertNotIn("启动时自动强制测试", html)
        self.assertIn('id="sendTestBtn"', html)
        self.assertIn('id="usagePage"', html)
        self.assertIn('id="vpnPage"', html)
        self.assertIn('data-page="vpn"', html)
        self.assertIn('id="vpnLoginForm"', html)
        self.assertIn("登录蓝海加速账号", html)
        self.assertIn(
            "这里登录的是蓝海加速账号，不是 Span Relay 账号。", html
        )
        self.assertIn("注册蓝海加速账号", html)
        self.assertIn('id="vpnDashboard"', html)
        self.assertIn('id="vpnPowerBtn"', html)
        self.assertIn('id="vpnSettingsBtn"', html)
        self.assertIn('id="vpnSettingsModal"', html)
        self.assertIn('id="vpnSettingAutoConnect"', html)
        self.assertIn('id="vpnSettingKeepConnected"', html)
        self.assertIn('id="vpnSettingLanShare"', html)
        self.assertIn('id="vpnSettingRules"', html)
        self.assertIn('id="vpnSettingChains"', html)
        self.assertIn('id="vpnActivityPage"', html)
        self.assertIn('data-page="vpn-activity"', html)
        self.assertIn('id="vpnActivitySearch"', html)
        self.assertNotIn('id="vpnRefreshBtn"', html)
        self.assertNotIn('id="vpnDashboardMessage"', html)
        self.assertNotIn("Span Relay 内置核心", html)
        self.assertIn('sidebar-group-label">网关</span>', html)
        self.assertLess(
            html.index('data-page="usage"'),
            html.index('aria-label="网关设置"'),
        )
        self.assertIn('id="settingsPage"', html)
        self.assertIn('id="sponsorPage"', html)
        self.assertIn('data-page="sponsor"', html)
        self.assertIn('/static/sponsor-code.jpg?v=0.18.14', html)
        self.assertLess(
            html.index('data-page="sponsor"'),
            html.index('data-page="help"'),
        )
        self.assertLess(
            html.index('data-page="help"'),
            html.index('data-page="settings"'),
        )
        self.assertIn('id="helpPage"', html)
        self.assertIn('data-page="help"', html)
        self.assertIn('data-help-panel="docs"', html)
        self.assertIn('data-help-panel="feedback"', html)
        self.assertIn('id="helpDocsFrame"', html)
        self.assertIn('id="reloadHelpDocsBtn"', html)
        self.assertIn('title="Span Relay 使用说明在线预览"', html)
        self.assertNotIn('target="_blank"', html)
        self.assertIn("https://docs.qq.com/aio/DVEpzd1J2UndkZ2NO", html)
        self.assertIn("xuyaning10041@outlook.com", html)
        self.assertIn("SpanRelay问题反馈", html)
        self.assertIn(
            "mailto:xuyaning10041@outlook.com"
            "?subject=SpanRelay%E9%97%AE%E9%A2%98%E5%8F%8D%E9%A6%88",
            html,
        )
        self.assertIn('id="languageSelect"', html)
        self.assertIn('id="autoStartToggle"', html)
        self.assertIn("开机自启动", html)
        self.assertIn('id="systemVersionLabel"', html)
        self.assertIn('data-settings-panel="language"', html)
        self.assertIn('data-settings-panel="config-transfer"', html)
        self.assertIn("系统设置", html)
        self.assertIn('id="languageSettingsPanel"', html)
        self.assertIn('id="configTransferSettingsPanel"', html)
        for language in ("zh-CN", "zh-TW", "en", "ja"):
            self.assertIn(f'<option value="{language}"', html)
        self.assertIn("/static/i18n.js", html)
        self.assertIn("本地 AI 模型桥接", html)
        self.assertIn('id="environmentCheckBtn"', html)
        self.assertNotIn('class="action-dock"', html)
        self.assertNotIn('id="applyPage"', html)
        self.assertIn('class="codex-publish-panel"', html)
        self.assertIn("保存并应用桥配置至 Codex", html)
        self.assertIn('id="deleteModelBtn"', html)
        self.assertNotIn('id="modelStats"', html)
        self.assertNotIn('id="checkRelayBtn"', html)
        self.assertIn('id="autoDispatchModal"', html)
        self.assertIn('id="modelTokenQuota"', html)
        self.assertIn('id="clearUsageBtn"', html)
        self.assertIn('id="clearUsageRecordsBtn"', html)
        self.assertIn('id="usageModelFilter"', html)
        self.assertIn('id="clearUsageModelFilterBtn"', html)
        self.assertIn('id="usagePagination"', html)
        self.assertIn('id="usagePrevPageBtn"', html)
        self.assertIn('id="usageNextPageBtn"', html)
        self.assertIn('data-usage-quick="1"', html)
        self.assertIn(">今天<", html)
        self.assertIn('id="conversationModal"', html)
        self.assertIn('id="exportConfigBtn"', html)
        self.assertIn('id="importConfigBtn"', html)
        self.assertIn('id="configImportInput"', html)
        self.assertIn("/static/logo.png", html)
        logo_response = self.request("GET", "/static/logo.png")
        self.assertEqual(logo_response["status"], 200)
        self.assertEqual(logo_response["headers"]["Content-Type"], "image/png")
        self.assertTrue(logo_response["raw"].startswith(b"\x89PNG"))
        codex_logo_response = self.request("GET", "/static/codex-logo.png")
        self.assertEqual(codex_logo_response["status"], 200)
        self.assertEqual(
            codex_logo_response["headers"]["Content-Type"], "image/png"
        )
        self.assertTrue(codex_logo_response["raw"].startswith(b"\x89PNG"))
        workbuddy_logo_response = self.request(
            "GET", "/static/workbuddy-logo.png"
        )
        self.assertEqual(workbuddy_logo_response["status"], 200)
        self.assertEqual(
            workbuddy_logo_response["headers"]["Content-Type"], "image/png"
        )
        self.assertTrue(
            workbuddy_logo_response["raw"].startswith(b"\x89PNG")
        )
        sponsor_response = self.request("GET", "/static/sponsor-code.jpg")
        self.assertEqual(sponsor_response["status"], 200)
        self.assertEqual(
            sponsor_response["headers"]["Content-Type"], "image/jpeg"
        )
        self.assertTrue(
            sponsor_response["raw"].startswith(b"\xff\xd8\xff")
        )
        i18n_response = self.request("GET", "/static/i18n.js")
        self.assertEqual(i18n_response["status"], 200)
        self.assertIn(
            "text/javascript",
            i18n_response["headers"]["Content-Type"],
        )
        i18n_source = i18n_response["raw"].decode("utf-8")
        self.assertIn("const ZH_TW =", i18n_source)
        self.assertIn("const JA =", i18n_source)
        self.assertIn("zhTW:", i18n_source)
        self.assertIn("ja:", i18n_source)

    def test_system_language_setting_round_trip_and_mutation_token(self):
        initial = self.request("GET", "/api/settings")
        self.assertEqual(initial["status"], 200)
        self.assertEqual(
            json.loads(initial["raw"])["settings"]["language"], "zh-CN"
        )
        self.assertEqual(json.loads(initial["raw"])["version"], __version__)
        denied = self.request(
            "PUT", "/api/settings", {"language": "en"}
        )
        self.assertEqual(denied["status"], 403)

        state_data = json.loads(self.request("GET", "/api/state")["raw"])
        headers = {
            "X-Manager-Token": state_data["csrf_token"],
            "Origin": f"http://127.0.0.1:{self.port}",
        }
        for language in ("en", "zh-TW", "ja", "zh-CN", "en"):
            saved = self.request(
                "PUT", "/api/settings", {"language": language}, headers
            )
            self.assertEqual(saved["status"], 200)
            self.assertEqual(
                json.loads(saved["raw"])["settings"]["language"], language
            )
            self.assertEqual(json.loads(saved["raw"])["version"], __version__)
            self.assertEqual(
                json.loads(self.request("GET", "/api/settings")["raw"])[
                    "settings"
                ]["language"],
                language,
            )
        self.assertEqual(
            self.request(
                "PUT", "/api/settings", {"language": "fr"}, headers
            )["status"],
            400,
        )
        self.assertEqual(
            json.loads(self.request("GET", "/api/settings")["raw"])[
                "settings"
            ]["language"],
            "en",
        )

    def test_auto_start_setting_api_uses_native_manager(self):
        class FakeAutoStartManager:
            def __init__(self):
                self.enabled = False
                self.calls = []

            def supported(self):
                return True

            def is_enabled(self):
                return self.enabled

            def set_enabled(self, enabled):
                self.calls.append(bool(enabled))
                self.enabled = bool(enabled)
                return self.enabled

        fake = FakeAutoStartManager()
        self.server.auto_start_manager = fake
        initial = json.loads(
            self.request("GET", "/api/settings")["raw"]
        )["settings"]
        self.assertTrue(initial["auto_start_supported"])
        self.assertFalse(initial["auto_start"])
        self.assertEqual(initial["appearance"], "system")
        self.assertFalse(initial["vpn_auto_connect"])

        state_data = json.loads(self.request("GET", "/api/state")["raw"])
        headers = {
            "X-Manager-Token": state_data["csrf_token"],
            "Origin": f"http://127.0.0.1:{self.port}",
        }
        enabled = self.request(
            "PUT",
            "/api/settings",
            {"language": "zh-CN", "auto_start": True},
            headers,
        )
        self.assertEqual(enabled["status"], 200)
        enabled_settings = json.loads(enabled["raw"])["settings"]
        self.assertTrue(enabled_settings["auto_start"])
        self.assertTrue(enabled_settings["auto_start_supported"])
        self.assertEqual(fake.calls, [True])

        refreshed = json.loads(
            self.request("GET", "/api/settings")["raw"]
        )["settings"]
        self.assertTrue(refreshed["auto_start"])

        disabled = self.request(
            "PUT",
            "/api/settings",
            {"language": "zh-CN", "auto_start": False},
            headers,
        )
        self.assertEqual(disabled["status"], 200)
        self.assertFalse(json.loads(disabled["raw"])["settings"]["auto_start"])
        self.assertEqual(fake.calls, [True, False])

        dark = self.request(
            "PUT",
            "/api/settings",
            {"language": "zh-CN", "appearance": "dark"},
            headers,
        )
        self.assertEqual(dark["status"], 200)
        self.assertEqual(
            json.loads(dark["raw"])["settings"]["appearance"], "dark"
        )
        auto_connect = self.request(
            "PUT",
            "/api/settings",
            {"language": "zh-CN", "vpn_auto_connect": True},
            headers,
        )
        self.assertEqual(auto_connect["status"], 200)
        self.assertTrue(
            json.loads(auto_connect["raw"])["settings"][
                "vpn_auto_connect"
            ]
        )

        invalid = self.request(
            "PUT",
            "/api/settings",
            {"language": "zh-CN", "auto_start": "yes"},
            headers,
        )
        self.assertEqual(invalid["status"], 400)
        self.assertFalse(fake.enabled)

    def test_export_and_import_model_configuration_endpoints(self):
        exported_response = self.request("GET", "/api/config/export")
        self.assertEqual(exported_response["status"], 200)
        exported_payload = json.loads(exported_response["raw"])
        self.assertTrue(exported_payload["ok"])
        self.assertIn("span-relay-config-", exported_payload["filename"])
        config = exported_payload["config"]
        self.assertEqual(
            config["providers"][0]["api_key"], "http-secret-key-2468"
        )
        self.assertEqual(config["providers"][0]["models"][0]["id"], "http-model")

        imported_config = json.loads(json.dumps(config))
        imported_config["providers"][0]["name"] = "Imported Provider"
        imported_config["providers"][0]["api_key"] = "imported-secret-9999"
        denied = self.request(
            "POST", "/api/config/import", {"config": imported_config}
        )
        self.assertEqual(denied["status"], 403)

        state_data = json.loads(self.request("GET", "/api/state")["raw"])
        headers = {
            "X-Manager-Token": state_data["csrf_token"],
            "Origin": f"http://127.0.0.1:{self.port}",
        }
        imported = self.request(
            "POST",
            "/api/config/import",
            {"config": imported_config},
            headers,
        )
        self.assertEqual(imported["status"], 200)
        self.assertNotIn("imported-secret-9999", imported["raw"].decode("utf-8"))
        internal = self.manager.load_state()
        self.assertEqual(internal["providers"][0]["name"], "Imported Provider")
        self.assertEqual(
            internal["providers"][0]["api_key"], "imported-secret-9999"
        )
        self.assertEqual(
            internal["providers"][0]["models"][0]["verification"]["status"],
            "pending",
        )
        self.assertEqual(
            self.request(
                "POST",
                "/api/config/import",
                {"config": {"format": "invalid"}},
                headers,
            )["status"],
            400,
        )
        # A valid export with many models and long keys can exceed the normal
        # management request limit; import has its own, larger transport limit.
        large_config = json.loads(json.dumps(imported_config))
        large_config["padding"] = "x" * (1024 * 1024)
        large_import = self.request(
            "POST",
            "/api/config/import",
            {"config": large_config},
            headers,
        )
        self.assertEqual(large_import["status"], 200)
        self.assertTrue(json.loads(large_import["raw"])["ok"])

    def test_desktop_native_export_endpoint_writes_file_or_reports_cancel(self):
        state_data = json.loads(self.request("GET", "/api/state")["raw"])
        headers = {
            "X-Manager-Token": state_data["csrf_token"],
            "Origin": f"http://127.0.0.1:{self.port}",
        }
        unavailable = self.request(
            "POST", "/api/desktop/export", {}, headers
        )
        self.assertEqual(unavailable["status"], 501)

        output = Path(self.temp.name) / "chosen-export.json"
        suggested = []

        def choose(filename):
            suggested.append(filename)
            return (str(output),)

        self.server.native_exporter = ExportFileService(choose)
        saved = self.request(
            "POST", "/api/desktop/export", {}, headers
        )
        self.assertEqual(saved["status"], 200)
        saved_payload = json.loads(saved["raw"])
        self.assertTrue(saved_payload["saved"])
        self.assertFalse(saved_payload["cancelled"])
        self.assertEqual(saved_payload["filename"], "chosen-export.json")
        self.assertTrue(suggested[0].startswith("span-relay-config-"))
        self.assertEqual(
            json.loads(output.read_text(encoding="utf-8"))["providers"][0][
                "api_key"
            ],
            "http-secret-key-2468",
        )
        self.assertEqual(stat.S_IMODE(output.stat().st_mode), 0o600)

        self.server.native_exporter = ExportFileService(lambda _name: None)
        cancelled = self.request(
            "POST", "/api/desktop/export", {}, headers
        )
        self.assertEqual(cancelled["status"], 200)
        self.assertEqual(
            json.loads(cancelled["raw"]),
            {"ok": True, "saved": False, "cancelled": True},
        )
        denied = self.request("POST", "/api/desktop/export", {})
        self.assertEqual(denied["status"], 403)

    def test_relay_health_check_only_reports_local_service_result(self):
        with patch(
            "codex_model_manager.server.check_relay_health",
            return_value={
                "reachable": True,
                "healthy": True,
                "status_code": 200,
                "latency_ms": 3,
                "version": "test",
                "message": "Span Relay 本机转发服务正常",
            },
        ) as checker:
            response = self.request("GET", "/api/relay-health")
        self.assertEqual(response["status"], 200)
        payload = json.loads(response["raw"])
        self.assertTrue(payload["relay"]["healthy"])
        self.assertEqual(payload["relay"]["latency_ms"], 3)
        checker.assert_called_once_with(self.manager.relay_base_url)

    def test_environment_endpoint_reports_codex_installation(self):
        detected = {
            "installed": True,
            "desktop": {
                "installed": True,
                "name": "ChatGPT",
                "path": "/Applications/ChatGPT.app",
                "bundle_id": "com.openai.codex",
                "version": "26.1",
                "running": True,
            },
            "cli": {
                "installed": True,
                "path": "/usr/local/bin/codex",
                "version": "codex-cli 1.0",
            },
        }
        with patch(
            "codex_model_manager.server.detect_codex_environment",
            return_value=detected,
        ) as detector:
            response = self.request("GET", "/api/environment")
        self.assertEqual(response["status"], 200)
        payload = json.loads(response["raw"])
        self.assertTrue(payload["environment"]["installed"])
        self.assertEqual(
            payload["environment"]["desktop"]["bundle_id"],
            "com.openai.codex",
        )
        detector.assert_called_once_with()

    def test_usage_api_returns_aggregated_tokens(self):
        self.server.usage_store.record(
            provider_id="provider-http",
            provider_name="HTTP Test",
            model_id="http-model",
            model_name="HTTP Model",
            codex_model_id="「HTTP Test」HTTP Model(纯文本)",
            outcome="completed",
            http_status=200,
            usage={
                "input_tokens": 21,
                "cached_input_tokens": 4,
                "output_tokens": 9,
                "reasoning_tokens": 3,
                "total_tokens": 30,
            },
            duration_ms=88,
            stream=False,
            request_id="req_usage",
            request_messages=[
                {"role": "user", "content": "HTTP 对话测试"}
            ],
            response_text="HTTP 模型回复",
            request_body='{"model":"http-model","input":"HTTP 对话测试"}',
            response_body='{"output_text":"HTTP 模型回复"}',
            response_content_type="application/json",
        )
        response = self.request("GET", "/api/usage?days=7")
        self.assertEqual(response["status"], 200)
        payload = json.loads(response["raw"])
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["usage"]["totals"]["requests"], 1)
        self.assertEqual(payload["usage"]["totals"]["total_tokens"], 30)
        self.assertEqual(payload["usage"]["models"][0]["model_id"], "http-model")
        recent_record = payload["usage"]["recent"][0]
        self.assertTrue(recent_record["has_conversation"])
        today_payload = json.loads(
            self.request("GET", "/api/usage?days=1&tz_offset=0")["raw"]
        )
        self.assertEqual(today_payload["usage"]["totals"]["requests"], 1)
        self.assertEqual(
            today_payload["usage"]["totals"]["total_tokens"], 30
        )
        conversation_response = self.request(
            "GET",
            f"/api/usage/conversation?id={recent_record['id']}",
        )
        self.assertEqual(conversation_response["status"], 200)
        conversation = json.loads(conversation_response["raw"])["conversation"]
        self.assertEqual(
            conversation["request_messages"],
            [{"role": "user", "content": "HTTP 对话测试"}],
        )
        self.assertEqual(conversation["response_text"], "HTTP 模型回复")
        self.assertEqual(
            conversation["request_body"],
            '{"model":"http-model","input":"HTTP 对话测试"}',
        )
        self.assertEqual(
            conversation["response_body"],
            '{"output_text":"HTTP 模型回复"}',
        )
        self.assertEqual(
            self.request("GET", "/api/usage/conversation?id=bad")["status"],
            400,
        )
        self.assertEqual(
            self.request("GET", "/api/usage?days=bad")["status"], 400
        )
        today = datetime.now(timezone.utc).date().isoformat()
        query = urlencode(
            {"start": today, "end": today, "tz_offset": "0"}
        )
        daily_response = self.request("GET", f"/api/usage?{query}")
        self.assertEqual(daily_response["status"], 200)
        daily = json.loads(daily_response["raw"])["usage"]["daily"]
        self.assertEqual(
            daily,
            [
                {
                    "date": today,
                    "requests": 1,
                    "successful_requests": 1,
                    "failed_requests": 0,
                    "input_tokens": 21,
                    "output_tokens": 9,
                    "total_tokens": 30,
                }
            ],
        )
        invalid_range = self.request(
            "GET", "/api/usage?start=2026-12-28&end=2026-12-27"
        )
        self.assertEqual(invalid_range["status"], 400)

        denied = self.request("POST", "/api/usage/clear", {})
        self.assertEqual(denied["status"], 403)
        state_data = json.loads(self.request("GET", "/api/state")["raw"])
        clear_headers = {
            "X-Manager-Token": state_data["csrf_token"],
            "Origin": f"http://127.0.0.1:{self.port}",
        }
        cleared = self.request(
            "POST",
            "/api/usage/clear",
            {},
            clear_headers,
        )
        self.assertEqual(cleared["status"], 200)
        self.assertEqual(json.loads(cleared["raw"])["cleared"], 1)
        empty = json.loads(self.request("GET", "/api/usage?days=0")["raw"])
        self.assertEqual(empty["usage"]["totals"]["requests"], 0)
        self.assertEqual(empty["usage"]["totals"]["total_tokens"], 0)
        self.assertEqual(empty["usage"]["models"], [])
        self.assertEqual(empty["usage"]["recent"], [])
        self.assertEqual(
            self.request(
                "GET",
                f"/api/usage/conversation?id={recent_record['id']}",
            )["status"],
            404,
        )

    def test_usage_api_filters_by_model_and_paginates_recent_calls(self):
        for _index in range(60):
            self.server.usage_store.record(
                provider_id="provider-http",
                provider_name="HTTP Test",
                model_id="alpha-model",
                model_name="Alpha Model",
                codex_model_id="「HTTP Test」Alpha Model(纯文本)",
                outcome="completed",
                http_status=200,
                usage={
                    "input_tokens": 1,
                    "cached_input_tokens": 0,
                    "output_tokens": 1,
                    "reasoning_tokens": 0,
                    "total_tokens": 2,
                },
                duration_ms=10,
                stream=False,
                request_id="req-alpha",
            )
        for _index in range(3):
            self.server.usage_store.record(
                provider_id="provider-http",
                provider_name="HTTP Test",
                model_id="beta-model",
                model_name="Beta Model",
                codex_model_id="「HTTP Test」Beta Model(纯文本)",
                outcome="completed",
                http_status=200,
                usage={
                    "input_tokens": 2,
                    "cached_input_tokens": 0,
                    "output_tokens": 3,
                    "reasoning_tokens": 0,
                    "total_tokens": 5,
                },
                duration_ms=10,
                stream=False,
                request_id="req-beta",
            )

        query = urlencode(
            {"days": "0", "model_name": "alpha", "page": "2"}
        )
        response = self.request("GET", f"/api/usage?{query}")
        self.assertEqual(response["status"], 200)
        usage = json.loads(response["raw"])["usage"]
        self.assertEqual(usage["filters"]["model_name"], "alpha")
        self.assertEqual(usage["totals"]["requests"], 60)
        self.assertEqual(usage["totals"]["total_tokens"], 120)
        self.assertEqual(len(usage["models"]), 1)
        self.assertEqual(usage["models"][0]["model_id"], "alpha-model")
        self.assertEqual(len(usage["recent"]), 10)
        self.assertEqual(
            usage["recent_pagination"],
            {
                "page": 2,
                "page_size": 50,
                "total": 60,
                "total_pages": 2,
                "has_previous": True,
                "has_next": False,
            },
        )
        self.assertTrue(
            all(item["model_id"] == "alpha-model" for item in usage["recent"])
        )

        capped = json.loads(
            self.request(
                "GET",
                "/api/usage?days=0&model_name=Alpha&page=1&page_size=100",
            )["raw"]
        )["usage"]
        self.assertEqual(capped["recent_pagination"]["page_size"], 50)
        self.assertEqual(len(capped["recent"]), 50)

        unfiltered = json.loads(
            self.request("GET", "/api/usage?days=0")["raw"]
        )["usage"]
        self.assertEqual(unfiltered["totals"]["requests"], 63)
        self.assertEqual(unfiltered["recent_pagination"]["total"], 63)
        self.assertEqual(unfiltered["recent_pagination"]["total_pages"], 2)
        self.assertEqual(len(unfiltered["recent"]), 50)

        for invalid_query in (
            "days=0&page=0",
            "days=0&page=bad",
            "days=0&page_size=0",
            "days=0&page_size=bad",
            f"days=0&model_name={'x' * 201}",
        ):
            self.assertEqual(
                self.request("GET", f"/api/usage?{invalid_query}")["status"],
                400,
                invalid_query,
            )

    def test_model_test_endpoint_records_usage_and_recent_call(self):
        state_data = json.loads(self.request("GET", "/api/state")["raw"])
        provider = state_data["state"]["providers"][0]
        headers = {
            "X-Manager-Token": state_data["csrf_token"],
            "Origin": f"http://127.0.0.1:{self.port}",
        }
        payload = {
            "provider": {
                "id": provider["id"],
                "name": provider["name"],
                "base_url": provider["base_url"],
            },
            "model": {
                "id": "http-model",
                "display_name": "HTTP Model",
                "context_window": 64000,
                "modality": "text",
            },
            "request": {
                "model": "http-model",
                "input": "OK",
                "max_output_tokens": 1,
            },
        }
        passed = {
            "status": "passed",
            "tested_at": datetime.now(timezone.utc).isoformat(),
            "latency_ms": 432,
            "message": "连接成功",
            "request": payload["request"],
            "response": {
                "status_code": 200,
                "content_type": "application/json",
                "body": json.dumps(
                    {
                        "output_text": "OK",
                        "usage": {
                            "input_tokens": 40,
                            "output_tokens": 5,
                            "total_tokens": 45,
                        },
                    }
                ),
            },
            "verification_token": "v1.test.token",
        }
        with patch.object(self.manager, "test_model", return_value=passed):
            response = self.request(
                "POST", "/api/test-model", payload, headers
            )
        self.assertEqual(response["status"], 200)
        usage = json.loads(
            self.request("GET", "/api/usage?days=0")["raw"]
        )["usage"]
        self.assertEqual(usage["totals"]["requests"], 1)
        self.assertEqual(usage["totals"]["successful_requests"], 1)
        self.assertEqual(usage["totals"]["usage_requests"], 1)
        self.assertEqual(usage["totals"]["total_tokens"], 45)
        self.assertEqual(usage["models"][0]["model_id"], "http-model")
        recent = usage["recent"][0]
        self.assertEqual(recent["outcome"], "completed")
        self.assertEqual(recent["total_tokens"], 45)
        self.assertEqual(recent["duration_ms"], 432)
        self.assertTrue(recent["has_conversation"])
        conversation = json.loads(
            self.request(
                "GET",
                f"/api/usage/conversation?id={recent['id']}",
            )["raw"]
        )["conversation"]
        self.assertIn('"input":"OK"', conversation["request_body"])
        self.assertIn('"total_tokens": 45', conversation["response_body"])

        failed = {
            "status": "failed",
            "tested_at": datetime.now(timezone.utc).isoformat(),
            "latency_ms": 120,
            "message": "HTTP 401 invalid key",
            "request": payload["request"],
            "response": {
                "status_code": 401,
                "content_type": "application/json",
                "body": json.dumps({"error": {"message": "invalid key"}}),
            },
        }
        with patch.object(self.manager, "test_model", return_value=failed):
            response = self.request(
                "POST", "/api/test-model", payload, headers
            )
        self.assertEqual(response["status"], 200)
        usage = json.loads(
            self.request("GET", "/api/usage?days=0")["raw"]
        )["usage"]
        self.assertEqual(usage["totals"]["requests"], 2)
        self.assertEqual(usage["totals"]["failed_requests"], 1)
        self.assertEqual(usage["recent"][0]["outcome"], "upstream_error")
        self.assertEqual(usage["recent"][0]["http_status"], 401)
        self.assertEqual(usage["recent"][0]["total_tokens"], 0)

    def test_state_never_returns_raw_key_and_mutations_require_token(self):
        response = self.request("GET", "/api/state")
        data = json.loads(response["raw"])
        token = data["csrf_token"]
        self.assertNotIn("http-secret-key-2468", response["raw"].decode("utf-8"))
        self.assertNotIn("api_key", data["state"]["relay"])
        self.assertEqual(data["state"]["relay"]["name"], "Span Relay")
        self.assertNotIn("api_key", data["state"]["providers"][0])
        self.assertEqual(
            data["state"]["providers"][0]["key_hint"], "••••2468"
        )
        model_state = data["state"]["providers"][0]["models"][0]
        self.assertEqual(model_state["quota_status"], "unlimited")
        self.assertIsNone(model_state["token_quota"])
        self.assertEqual(data["state"]["auto_dispatch"], [])

        payload = {"state": data["state"]}
        denied = self.request("PUT", "/api/state", payload)
        self.assertEqual(denied["status"], 403)
        bad_origin = self.request(
            "PUT",
            "/api/state",
            payload,
            {
                "X-Manager-Token": token,
                "Origin": "http://attacker.example",
            },
        )
        self.assertEqual(bad_origin["status"], 403)
        bad_host = self.request(
            "GET", "/api/state", headers={"Host": "attacker.example"}
        )
        self.assertEqual(bad_host["status"], 403)

    def test_authenticated_save_and_apply_round_trip(self):
        state_response = json.loads(self.request("GET", "/api/state")["raw"])
        token = state_response["csrf_token"]
        public = state_response["state"]
        public["providers"][0]["models"][0]["display_name"] = "HTTP Model Edited"
        public["providers"][0]["models"][0]["token_quota"] = 1000
        headers = {
            "X-Manager-Token": token,
            "Origin": f"http://127.0.0.1:{self.port}",
        }
        saved = self.request(
            "PUT",
            "/api/state",
            {"state": public},
            headers,
        )
        self.assertEqual(saved["status"], 200)
        self.assertNotIn("http-secret-key-2468", saved["raw"].decode("utf-8"))
        saved_model = json.loads(saved["raw"])["state"]["providers"][0]["models"][0]
        self.assertEqual(saved_model["quota_status"], "available")
        self.assertEqual(saved_model["quota_remaining_tokens"], 1000)
        with patch(
            "codex_model_manager.server.restart_codex_desktop",
            return_value={
                "restarted": True,
                "reason": "restarted",
                "message": "Codex 已自动重启",
            },
        ) as restart_codex:
            applied = self.request(
                "POST",
                "/api/apply",
                {"restart_codex": True},
                headers,
            )
        self.assertEqual(applied["status"], 200)
        restart_codex.assert_called_once_with()
        self.assertTrue(
            json.loads(applied["raw"])["codex_restart"]["restarted"]
        )
        config = (self.codex_home / "config.toml").read_text(encoding="utf-8")
        self.assertIn('name = "Span Relay"', config)
        self.assertIn('base_url = "http://127.0.0.1:8787/v1"', config)
        self.assertNotIn("example.invalid", config)
        self.assertIn('model_provider = "span_relay"', config)
        self.assertNotIn("experimental_bearer_token", config)
        self.assertIn('model = "「HTTP Test」HTTP Model Edited(纯文本)"', config)
        catalog = json.loads(
            (self.codex_home / "models.json").read_text(encoding="utf-8")
        )
        self.assertEqual(
            catalog["models"][0]["slug"],
            "「HTTP Test」HTTP Model Edited(纯文本)",
        )
        self.assertEqual(
            catalog["models"][0]["display_name"],
            catalog["models"][0]["slug"],
        )

    def test_vpn_gateway_endpoints_require_csrf_and_delegate(self):
        class FakeGateway:
            def __init__(self):
                self.login_args = None
                self.connected = None

            def snapshot(self):
                return {
                    "installed": True,
                    "running": True,
                    "authenticated": True,
                    "nodes": [{"id": "hk-01", "name": "香港一区"}],
                }

            def login(self, email, password):
                self.login_args = (email, password)
                return self.snapshot()

            def connect(self, node, mode, tun):
                self.connected = (node, mode, tun)
                return self.snapshot()

            def disconnect(self):
                self.connected = None
                return self.snapshot()

            def refresh_nodes(self):
                return self.snapshot()

            def test_latency(self):
                return self.snapshot()

            def logout(self):
                self.connected = None
                return self.snapshot()

            def connections(self):
                return [
                    {
                        "id": "conn-1",
                        "host": "api.example.com:443",
                    }
                ]

            def close_connection(self, connection_id):
                self.closed_connection = connection_id
                return []

            def close_all_connections(self):
                return []

            def settings(self):
                return {
                    "keep_connected": False,
                    "keep_connected_supported": True,
                    "advanced": {
                        "lan_share": False,
                        "lan_port": 7890,
                        "custom_rules": [],
                        "chain_enabled": False,
                        "chains": [],
                    },
                }

            def save_settings(self, settings):
                self.saved_settings = settings
                return self.settings()

        fake = FakeGateway()
        self.server.vpn_gateway = fake
        status = self.request("GET", "/api/vpn/status")
        self.assertEqual(status["status"], 200)
        self.assertTrue(
            json.loads(status["raw"])["gateway"]["installed"]
        )

        denied = self.request(
            "POST",
            "/api/vpn/login",
            {"email": "owner@example.com", "password": "pw"},
        )
        self.assertEqual(denied["status"], 403)
        self.assertIsNone(fake.login_args)

        token = json.loads(self.request("GET", "/api/state")["raw"])[
            "csrf_token"
        ]
        headers = {"X-Manager-Token": token}
        login = self.request(
            "POST",
            "/api/vpn/login",
            {"email": "owner@example.com", "password": "pw"},
            headers,
        )
        self.assertEqual(login["status"], 200)
        self.assertEqual(
            fake.login_args, ("owner@example.com", "pw")
        )
        self.assertNotIn("pw", login["raw"].decode("utf-8"))

        connected = self.request(
            "POST",
            "/api/vpn/connect",
            {"node": "hk-01", "mode": "global", "tun": True},
            headers,
        )
        self.assertEqual(connected["status"], 200)
        self.assertEqual(
            fake.connected, ("hk-01", "global", True)
        )
        latency = self.request("POST", "/api/vpn/latency", {}, headers)
        self.assertEqual(latency["status"], 200)
        logout = self.request("POST", "/api/vpn/logout", {}, headers)
        self.assertEqual(logout["status"], 200)
        self.assertIsNone(fake.connected)
        connections = self.request("GET", "/api/vpn/connections")
        self.assertEqual(connections["status"], 200)
        self.assertEqual(
            json.loads(connections["raw"])["connections"][0]["id"],
            "conn-1",
        )
        closed = self.request(
            "POST",
            "/api/vpn/connections/close",
            {"id": "conn-1"},
            headers,
        )
        self.assertEqual(closed["status"], 200)
        self.assertEqual(fake.closed_connection, "conn-1")
        vpn_settings = self.request("GET", "/api/vpn/settings")
        self.assertEqual(vpn_settings["status"], 200)
        saved_settings = self.request(
            "POST",
            "/api/vpn/settings",
            {
                "settings": {
                    "keep_connected": True,
                    "lan_share": False,
                }
            },
            headers,
        )
        self.assertEqual(saved_settings["status"], 200)
        self.assertEqual(
            fake.saved_settings,
            {"keep_connected": True, "lan_share": False},
        )

        class NativeOpener:
            def __init__(self):
                self.calls = 0

            def open_vpn_registration(self):
                self.calls += 1
                return {"opened": True}

        opener = NativeOpener()
        self.server.native_exporter = opener
        registration = self.request(
            "POST",
            "/api/vpn/open-registration",
            {},
            headers,
        )
        self.assertEqual(registration["status"], 200)
        self.assertTrue(json.loads(registration["raw"])["opened"])
        self.assertEqual(opener.calls, 1)

        with patch(
            "codex_model_manager.server.threading.Timer"
        ) as timer_class, patch(
            "codex_model_manager.server.webbrowser.open"
        ) as open_browser:
            official = self.request(
                "POST",
                "/api/vpn/open-official-site",
                {},
                headers,
            )
            self.assertEqual(official["status"], 200)
            timer_class.call_args.args[1]()
            open_browser.assert_called_once_with(
                "https://app.lanhai.in:7779/"
            )


if __name__ == "__main__":
    unittest.main()
