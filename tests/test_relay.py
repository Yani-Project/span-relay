import http.client
import json
import socket
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import MagicMock, patch

from codex_model_manager.core import AUTO_DISPATCH_ID, ModelManager
from codex_model_manager.health import check_relay_health
from codex_model_manager.relay import _open_upstream_socket, create_relay_server


UPSTREAM_ONE_ID = "upstream-one"
UPSTREAM_STREAM_ID = "upstream-stream"
UPSTREAM_FAIL_ID = "upstream-fail"
UPSTREAM_PAYMENT_ID = "upstream-payment"
UPSTREAM_RATE_QUOTA_ID = "upstream-ratequota"
UPSTREAM_ONE_CODEX_ID = "「Test Third Party」Upstream One(纯文本)"
UPSTREAM_STREAM_CODEX_ID = "「Test Third Party」Upstream Stream(纯文本)"
UPSTREAM_FAIL_CODEX_ID = "「Test Third Party」Upstream Fail(纯文本)"
AUTO_CODEX_ID = "「系统默认服务商」自动调度(纯文本)"


class UpstreamHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    calls = []

    def log_message(self, fmt, *args):
        return

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        payload = json.loads(self.rfile.read(length))
        type(self).calls.append(
            {
                "path": self.path,
                "authorization": self.headers.get("Authorization"),
                "payload": payload,
            }
        )
        if payload["model"] == "upstream-fail":
            error_body = json.dumps(
                {"error": {"message": "upstream rejected test", "type": "auth_error"}}
            ).encode("utf-8")
            self.send_response(401)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(error_body)))
            self.end_headers()
            self.wfile.write(error_body)
            return
        if payload["model"] == "upstream-payment":
            error_body = json.dumps(
                {
                    "error": {
                        "message_zh": "服务免费额度已耗尽",
                        "message": "quota exhausted",
                        "type": "insufficient_quota",
                    }
                },
                ensure_ascii=False,
            ).encode("utf-8")
            self.send_response(402)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(error_body)))
            self.end_headers()
            self.wfile.write(error_body)
            return
        if payload["model"] == "upstream-ratequota":
            error_body = json.dumps(
                {
                    "error": {
                        "message": "You exceeded your current quota",
                        "type": "insufficient_quota",
                    }
                }
            ).encode("utf-8")
            self.send_response(429)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(error_body)))
            self.end_headers()
            self.wfile.write(error_body)
            return
        if payload["model"] == "upstream-adaptive" and "reasoning" in payload:
            error_body = json.dumps(
                {
                    "error": {
                        "message": (
                            "Model does not support disabling thinking "
                            "(thinking.type=disabled). Please use a supported thinking type."
                        ),
                        "type": "invalid_request_error",
                    }
                }
            ).encode("utf-8")
            self.send_response(400)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(error_body)))
            self.end_headers()
            self.wfile.write(error_body)
            return
        if payload["model"] == "upstream-slow":
            time.sleep(2)
            return
        if payload["model"] == "upstream-stream":
            events = [
                b"data: one\n\n",
                b"data: two\n\n",
                (
                    b"event: response.completed\n"
                    b'data: {"type":"response.completed","response":{"usage":'
                    b'{"input_tokens":4,"output_tokens":2,"total_tokens":6}}}\n\n'
                ),
                b"data: [DONE]\n\n",
            ]
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            for event in events:
                self.wfile.write(f"{len(event):x}\r\n".encode("ascii"))
                self.wfile.write(event + b"\r\n")
                self.wfile.flush()
            self.wfile.write(b"0\r\n\r\n")
            self.wfile.flush()
            return

        response = json.dumps(
            {
                "id": "resp_test",
                "object": "response",
                "echo_model": payload["model"],
                "output": [
                    {
                        "type": "message",
                        "role": "assistant",
                        "content": [
                            {"type": "output_text", "text": "上游回复"}
                        ],
                    }
                ],
                "usage": {
                    "input_tokens": 11,
                    "input_tokens_details": {"cached_tokens": 2},
                    "output_tokens": 7,
                    "output_tokens_details": {"reasoning_tokens": 3},
                    "total_tokens": 18,
                },
            }
        ).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(response)))
        self.end_headers()
        self.wfile.write(response)


class RelayConnectionTests(unittest.TestCase):
    @patch("codex_model_manager.relay.socket.socket")
    @patch("codex_model_manager.relay.socket.getaddrinfo")
    def test_connects_ipv4_before_ipv6_when_both_exist(
        self, getaddrinfo, socket_factory
    ):
        getaddrinfo.return_value = [
            (
                socket.AF_INET6,
                socket.SOCK_STREAM,
                socket.IPPROTO_TCP,
                "",
                ("2400:cb00::1", 443, 0, 0),
            ),
            (
                socket.AF_INET,
                socket.SOCK_STREAM,
                socket.IPPROTO_TCP,
                "",
                ("104.18.0.1", 443),
            ),
        ]
        connected = MagicMock()
        socket_factory.return_value = connected
        result = _open_upstream_socket("api.example.com", 443, 600)
        self.assertIs(result, connected)
        socket_factory.assert_called_once_with(
            socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP
        )
        connected.connect.assert_called_once_with(("104.18.0.1", 443))
        self.assertEqual(
            [call.args[0] for call in connected.settimeout.call_args_list],
            [3.0, 600.0],
        )

    @patch("codex_model_manager.relay.socket.socket")
    @patch("codex_model_manager.relay.socket.getaddrinfo")
    def test_falls_back_to_next_address_after_failed_connect(
        self, getaddrinfo, socket_factory
    ):
        getaddrinfo.return_value = [
            (
                socket.AF_INET,
                socket.SOCK_STREAM,
                socket.IPPROTO_TCP,
                "",
                ("192.0.2.1", 443),
            ),
            (
                socket.AF_INET6,
                socket.SOCK_STREAM,
                socket.IPPROTO_TCP,
                "",
                ("2001:db8::1", 443, 0, 0),
            ),
        ]
        failed = MagicMock()
        failed.connect.side_effect = OSError("network unreachable")
        connected = MagicMock()
        socket_factory.side_effect = [failed, connected]
        result = _open_upstream_socket("api.example.com", 443, 600)
        self.assertIs(result, connected)
        failed.close.assert_called_once()
        connected.connect.assert_called_once_with(("2001:db8::1", 443, 0, 0))


class SpanRelayForwarderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.codex_home = root / "codex"
        self.data_dir = root / "manager"

        UpstreamHandler.calls = []
        self.upstream = ThreadingHTTPServer(("127.0.0.1", 0), UpstreamHandler)
        self.upstream_port = self.upstream.server_address[1]
        self.upstream_thread = threading.Thread(
            target=self.upstream.serve_forever, daemon=True
        )
        self.upstream_thread.start()

        self.manager = ModelManager(self.codex_home, self.data_dir)
        provider = {
            "name": "Test Third Party",
            "base_url": f"http://127.0.0.1:{self.upstream_port}/v1/responses",
            "api_key": "upstream-secret-1234",
            "models": [
                {
                    "id": UPSTREAM_ONE_ID,
                    "display_name": "Upstream One",
                    "context_window": 128000,
                    "modality": "text",
                },
                {
                    "id": UPSTREAM_STREAM_ID,
                    "display_name": "Upstream Stream",
                    "context_window": 128000,
                    "modality": "text",
                },
                {
                    "id": UPSTREAM_FAIL_ID,
                    "display_name": "Upstream Fail",
                    "context_window": 128000,
                    "modality": "text",
                },
                {
                    "id": UPSTREAM_PAYMENT_ID,
                    "display_name": "Upstream Payment",
                    "context_window": 128000,
                    "modality": "text",
                },
                {
                    "id": UPSTREAM_RATE_QUOTA_ID,
                    "display_name": "Upstream Rate Quota",
                    "context_window": 128000,
                    "modality": "text",
                },
            ],
        }
        for model in provider["models"]:
            _, verification_token = self.manager.issue_verification_token(
                provider, model
            )
            model["enabled"] = True
            model["verification_token"] = verification_token
        self.manager.save_state(
            {
                "active_model": "upstream-one",
                "providers": [provider],
            }
        )
        self.relay = create_relay_server(self.manager, port=0)
        self.relay_port = self.relay.server_address[1]
        self.manager.set_relay_base_url(
            f"http://127.0.0.1:{self.relay_port}/v1"
        )
        self.relay_thread = threading.Thread(
            target=self.relay.serve_forever,
            kwargs={"poll_interval": 0.02},
            daemon=True,
        )
        self.relay_thread.start()

    def tearDown(self):
        self.relay.shutdown()
        self.relay.server_close()
        self.relay_thread.join(timeout=2)
        self.upstream.shutdown()
        self.upstream.server_close()
        self.upstream_thread.join(timeout=2)
        self.temp.cleanup()

    def relay_request(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection(
            "127.0.0.1", self.relay_port, timeout=3
        )
        request_headers = dict(headers or {})
        encoded = None
        if body is not None:
            encoded = json.dumps(body).encode("utf-8")
            request_headers.setdefault("Content-Type", "application/json")
        connection.request(method, path, body=encoded, headers=request_headers)
        response = connection.getresponse()
        raw = response.read()
        result = response.status, dict(response.getheaders()), raw
        connection.close()
        return result

    def test_relay_rewrites_model_and_uses_selected_upstream_credentials(self):
        status, headers, raw = self.relay_request(
            "POST",
            "/v1/responses",
            {"model": UPSTREAM_ONE_CODEX_ID, "input": "hello"},
            {"Authorization": "Bearer client-token-must-not-be-forwarded"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(headers["X-Span-Relay"], "1")
        self.assertEqual(json.loads(raw)["echo_model"], UPSTREAM_ONE_ID)
        self.assertEqual(len(UpstreamHandler.calls), 1)
        call = UpstreamHandler.calls[0]
        self.assertEqual(call["path"], "/v1/responses")
        self.assertEqual(call["authorization"], "Bearer upstream-secret-1234")
        self.assertEqual(call["payload"]["model"], UPSTREAM_ONE_ID)
        self.assertEqual(call["payload"]["input"], "hello")
        summary = self.relay.usage_store.summary()
        self.assertEqual(summary["totals"]["requests"], 1)
        self.assertEqual(summary["totals"]["successful_requests"], 1)
        self.assertEqual(summary["totals"]["input_tokens"], 11)
        self.assertEqual(summary["totals"]["cached_input_tokens"], 2)
        self.assertEqual(summary["totals"]["output_tokens"], 7)
        self.assertEqual(summary["totals"]["reasoning_tokens"], 3)
        self.assertEqual(summary["totals"]["total_tokens"], 18)
        self.assertEqual(summary["models"][0]["model_id"], UPSTREAM_ONE_ID)
        self.assertEqual(summary["models"][0]["requests"], 1)
        recent_record = summary["recent"][0]
        self.assertTrue(recent_record["has_conversation"])
        conversation = self.relay.usage_store.conversation(
            recent_record["id"]
        )
        self.assertEqual(
            conversation["request_messages"],
            [{"role": "user", "content": "hello"}],
        )
        self.assertEqual(conversation["response_text"], "上游回复")
        request_body = json.loads(conversation["request_body"])
        response_body = json.loads(conversation["response_body"])
        self.assertEqual(request_body["model"], UPSTREAM_ONE_ID)
        self.assertEqual(request_body["input"], "hello")
        self.assertEqual(
            response_body["output"][0]["content"][0]["text"], "上游回复"
        )
        self.assertEqual(
            conversation["response_content_type"], "application/json"
        )

        self.manager.apply()
        config = (self.codex_home / "config.toml").read_text(encoding="utf-8")
        self.assertIn(
            f'base_url = "http://127.0.0.1:{self.relay_port}/v1"', config
        )
        self.assertIn('model_provider = "span_relay"', config)
        self.assertNotIn("upstream-secret-1234", config)
        self.assertNotIn(f"127.0.0.1:{self.upstream_port}", config)

    def test_relay_streams_sse_and_lists_only_public_model_aliases(self):
        status, headers, raw = self.relay_request(
            "POST",
            "/v1/responses",
            {
                "model": UPSTREAM_STREAM_CODEX_ID,
                "input": "stream",
                "stream": True,
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "text/event-stream")
        self.assertEqual(
            raw,
            b"data: one\n\n"
            b"data: two\n\n"
            b"event: response.completed\n"
            b'data: {"type":"response.completed","response":{"usage":'
            b'{"input_tokens":4,"output_tokens":2,"total_tokens":6}}}\n\n'
            b"data: [DONE]\n\n",
        )
        self.assertEqual(
            UpstreamHandler.calls[-1]["payload"]["model"], UPSTREAM_STREAM_ID
        )

        status, _, raw = self.relay_request("GET", "/v1/models")
        self.assertEqual(status, 200)
        self.assertEqual(
            [model["id"] for model in json.loads(raw)["data"]],
            [
                UPSTREAM_ONE_CODEX_ID,
                UPSTREAM_STREAM_CODEX_ID,
                UPSTREAM_FAIL_CODEX_ID,
                "「Test Third Party」Upstream Payment(纯文本)",
                "「Test Third Party」Upstream Rate Quota(纯文本)",
            ],
        )
        summary = self.relay.usage_store.summary()
        self.assertEqual(summary["totals"]["requests"], 1)
        self.assertEqual(summary["totals"]["input_tokens"], 4)
        self.assertEqual(summary["totals"]["output_tokens"], 2)
        self.assertEqual(summary["totals"]["total_tokens"], 6)
        self.assertTrue(summary["recent"][0]["stream"])
        self.assertTrue(summary["recent"][0]["usage_found"])

    def test_health_check_confirms_local_service_without_calling_upstream(self):
        status, _, raw = self.relay_request("GET", "/healthz")
        self.assertEqual(status, 200)
        payload = json.loads(raw)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["service"], "Span Relay")
        self.assertEqual(payload["checks"], {"relay": "ok"})
        result = check_relay_health(
            f"http://127.0.0.1:{self.relay_port}/v1"
        )
        self.assertTrue(result["healthy"])
        self.assertEqual(result["status_code"], 200)
        self.assertEqual(result["version"], payload["version"])
        self.assertEqual(UpstreamHandler.calls, [])
        self.assertEqual(
            self.relay.usage_store.summary()["totals"]["requests"], 0
        )

    def test_upstream_error_is_counted_without_inventing_tokens(self):
        status, _, raw = self.relay_request(
            "POST",
            "/v1/responses",
            {"model": UPSTREAM_FAIL_CODEX_ID, "input": "hello"},
        )
        self.assertEqual(status, 401)
        self.assertIn("upstream rejected test", raw.decode("utf-8"))
        summary = self.relay.usage_store.summary()
        self.assertEqual(summary["totals"]["requests"], 1)
        self.assertEqual(summary["totals"]["successful_requests"], 0)
        self.assertEqual(summary["totals"]["failed_requests"], 1)
        self.assertEqual(summary["totals"]["usage_requests"], 0)
        self.assertEqual(summary["totals"]["total_tokens"], 0)
        self.assertEqual(summary["recent"][0]["outcome"], "upstream_error")
        self.assertEqual(summary["recent"][0]["http_status"], 401)

    def test_auto_dispatch_skips_model_when_token_quota_reaches_zero(self):
        public = self.manager.public_state()
        provider = public["providers"][0]
        model = next(
            item for item in provider["models"] if item["id"] == UPSTREAM_ONE_ID
        )
        model["token_quota"] = 18
        public["auto_dispatch"] = [
            {"provider_id": provider["id"], "model_id": UPSTREAM_ONE_ID},
            {"provider_id": provider["id"], "model_id": UPSTREAM_STREAM_ID},
        ]
        public["active_model"] = AUTO_DISPATCH_ID
        self.manager.save_state(public)

        status, _, raw = self.relay_request(
            "POST",
            "/v1/responses",
            {"model": AUTO_CODEX_ID, "input": "first"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(raw)["echo_model"], UPSTREAM_ONE_ID)
        summary = self.relay.usage_store.summary()
        self.assertEqual(summary["totals"]["total_tokens"], 18)

        status, _, raw = self.relay_request(
            "POST",
            "/v1/responses",
            {"model": AUTO_CODEX_ID, "input": "second"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(
            [call["payload"]["model"] for call in UpstreamHandler.calls],
            [UPSTREAM_ONE_ID, UPSTREAM_STREAM_ID],
        )
        summary = self.relay.usage_store.summary()
        self.assertEqual(summary["recent"][0]["model_id"], UPSTREAM_STREAM_ID)
        self.assertEqual(summary["recent"][0]["total_tokens"], 6)

        status, _, raw = self.relay_request(
            "POST",
            "/v1/responses",
            {"model": UPSTREAM_ONE_CODEX_ID, "input": "direct"},
        )
        self.assertEqual(status, 503)
        self.assertEqual(
            json.loads(raw)["error"]["type"], "model_closed"
        )
        self.assertIn("已关闭", json.loads(raw)["error"]["message"])
        self.assertEqual(len(UpstreamHandler.calls), 2)
        disabled = self.manager.load_state()["providers"][0]["models"][0]
        self.assertFalse(disabled["enabled"])
        self.assertTrue(disabled["auto_disabled"])
        self.assertIn("额度", disabled["auto_disabled_reason"])

    def test_auto_dispatch_switches_on_upstream_402_and_remembers_block(self):
        public = self.manager.public_state()
        provider = public["providers"][0]
        public["auto_dispatch"] = [
            {"provider_id": provider["id"], "model_id": UPSTREAM_PAYMENT_ID},
            {"provider_id": provider["id"], "model_id": UPSTREAM_RATE_QUOTA_ID},
            {"provider_id": provider["id"], "model_id": UPSTREAM_ONE_ID},
        ]
        public["active_model"] = AUTO_DISPATCH_ID
        self.manager.save_state(public)

        status, _, raw = self.relay_request(
            "POST",
            "/v1/responses",
            {"model": AUTO_CODEX_ID, "input": "first"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(raw)["echo_model"], UPSTREAM_ONE_ID)
        self.assertEqual(
            [call["payload"]["model"] for call in UpstreamHandler.calls],
            [UPSTREAM_PAYMENT_ID, UPSTREAM_RATE_QUOTA_ID, UPSTREAM_ONE_ID],
        )
        blocks = self.relay.usage_store.model_blocks()
        self.assertEqual(len(blocks), 2)
        reasons = " ".join(item["reason"] for item in blocks.values())
        self.assertIn("免费额度已耗尽", reasons)
        self.assertIn("current quota", reasons)
        summary = self.relay.usage_store.summary()
        self.assertEqual(summary["totals"]["requests"], 3)
        self.assertEqual(summary["totals"]["failed_requests"], 2)
        self.assertEqual(summary["totals"]["successful_requests"], 1)

        status, _, raw = self.relay_request(
            "POST",
            "/v1/responses",
            {"model": AUTO_CODEX_ID, "input": "second"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(raw)["echo_model"], UPSTREAM_ONE_ID)
        self.assertEqual(
            [call["payload"]["model"] for call in UpstreamHandler.calls],
            [
                UPSTREAM_PAYMENT_ID,
                UPSTREAM_RATE_QUOTA_ID,
                UPSTREAM_ONE_ID,
                UPSTREAM_ONE_ID,
            ],
        )

    def test_auto_dispatch_stops_when_every_model_has_no_quota(self):
        public = self.manager.public_state()
        provider = public["providers"][0]
        for model in provider["models"]:
            if model["id"] in (UPSTREAM_ONE_ID, UPSTREAM_STREAM_ID):
                model["token_quota"] = 0
        public["auto_dispatch"] = [
            {"provider_id": provider["id"], "model_id": UPSTREAM_ONE_ID},
            {"provider_id": provider["id"], "model_id": UPSTREAM_STREAM_ID},
        ]
        public["active_model"] = AUTO_DISPATCH_ID
        self.manager.save_state(public)
        status, _, raw = self.relay_request(
            "POST",
            "/v1/responses",
            {"model": AUTO_CODEX_ID, "input": "none"},
        )
        self.assertEqual(status, 429)
        error = json.loads(raw)["error"]
        self.assertEqual(error["type"], "model_quota_exhausted")
        self.assertIn("所有模型均无可用额度", error["message"])
        self.assertEqual(UpstreamHandler.calls, [])

    def test_unknown_model_is_rejected_without_contacting_upstream(self):
        status, _, raw = self.relay_request(
            "POST",
            "/v1/responses",
            {"model": UPSTREAM_ONE_ID, "input": "hello"},
        )
        self.assertEqual(status, 404)
        self.assertEqual(json.loads(raw)["error"]["type"], "model_not_found")
        self.assertEqual(UpstreamHandler.calls, [])

    def test_live_probe_requires_success_and_issues_signed_verification(self):
        result = self.manager.test_model(
            {
                "name": "Test Third Party",
                "base_url": f"http://127.0.0.1:{self.upstream_port}/v1/responses",
                "api_key": "upstream-secret-1234",
            },
            {"id": "upstream-one"},
        )
        self.assertEqual(result["status"], "passed")
        self.assertIn("verification_token", result)
        self.assertEqual(result["request"]["model"], "upstream-one")
        self.assertEqual(result["response"]["status_code"], 200)
        self.assertIn("resp_test", result["response"]["body"])
        self.assertEqual(UpstreamHandler.calls[-1]["payload"]["max_output_tokens"], 1)
        self.assertEqual(
            UpstreamHandler.calls[-1]["payload"]["reasoning"], {"effort": "none"}
        )
        self.assertEqual(
            UpstreamHandler.calls[-1]["authorization"],
            "Bearer upstream-secret-1234",
        )

        custom = self.manager.test_model(
            {
                "name": "Test Third Party",
                "base_url": f"http://127.0.0.1:{self.upstream_port}/v1/responses",
                "api_key": "upstream-secret-1234",
            },
            {"id": "upstream-one"},
            {"model": "upstream-one", "input": "hello from modal", "max_output_tokens": 8},
        )
        self.assertEqual(custom["status"], "passed")
        self.assertEqual(custom["request"]["input"], "hello from modal")
        self.assertEqual(custom["request"]["max_output_tokens"], 8)

        adaptive = self.manager.test_model(
            {
                "name": "Test Third Party",
                "base_url": f"http://127.0.0.1:{self.upstream_port}/v1/responses",
                "api_key": "upstream-secret-1234",
            },
            {"id": "upstream-adaptive"},
            {
                "model": "upstream-adaptive",
                "input": "OK",
                "max_output_tokens": 1,
                "reasoning": {"effort": "none"},
                "stream": False,
            },
        )
        self.assertEqual(adaptive["status"], "passed")
        self.assertEqual(len(adaptive["attempts"]), 2)
        self.assertNotIn("reasoning", adaptive["request"])
        self.assertIn("自动移除 reasoning", adaptive["fallback_note"])

        failed = self.manager.test_model(
            {
                "name": "Test Third Party",
                "base_url": f"http://127.0.0.1:{self.upstream_port}/v1/responses",
                "api_key": "upstream-secret-1234",
            },
            {"id": "upstream-fail"},
        )
        self.assertEqual(failed["status"], "failed")
        self.assertNotIn("verification_token", failed)
        self.assertIn("rejected", failed["message"])
        self.assertEqual(failed["response"]["status_code"], 401)
        self.assertIn("upstream rejected test", failed["response"]["body"])

        started = time.monotonic()
        with patch("codex_model_manager.relay.PROBE_TIMEOUT_SECONDS", 0.2):
            timed_out = self.manager.test_model(
                {
                    "name": "Test Third Party",
                    "base_url": f"http://127.0.0.1:{self.upstream_port}/v1/responses",
                    "api_key": "upstream-secret-1234",
                },
                {"id": "upstream-slow"},
            )
        self.assertEqual(timed_out["status"], "failed")
        self.assertIn("已停止等待", timed_out["message"])
        self.assertLess(time.monotonic() - started, 1.5)
        self.assertEqual(
            self.relay.usage_store.summary()["totals"]["requests"], 0
        )


if __name__ == "__main__":
    unittest.main()
