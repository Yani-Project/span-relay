from __future__ import annotations

import http.client
import json
import socket
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable, Dict, List, Optional, Tuple, Type
from urllib import error as urlerror
from urllib import request as urlrequest
from urllib.parse import urlsplit, urlunsplit

from . import __version__
from .core import (
    AUTO_DISPATCH_ID,
    ManagerError,
    ModelManager,
    _auto_dispatch_routes,
    auto_dispatch_model,
    codex_model_identifier,
)
from .usage import UsageCapture, UsageStore, extract_request_messages


RELAY_MAX_REQUEST_BYTES = 64 * 1024 * 1024
UPSTREAM_TIMEOUT_SECONDS = 600
PROBE_TIMEOUT_SECONDS = 20
CONNECT_ADDRESS_TIMEOUT_SECONDS = 3.0


def _preferred_upstream_addresses(
    host: str, port: int
) -> List[Tuple[int, int, int, Tuple[Any, ...]]]:
    """Prefer IPv4 because broken IPv6 routes otherwise stall Codex calls."""
    infos = socket.getaddrinfo(host, port, 0, socket.SOCK_STREAM)
    ipv4 = [info for info in infos if info[0] == socket.AF_INET]
    ipv6 = [info for info in infos if info[0] == socket.AF_INET6]
    ordered: List[Tuple[int, int, int, Tuple[Any, ...]]] = []
    seen = set()
    for family, socktype, proto, _canonname, sockaddr in ipv4 + ipv6:
        key = (family, sockaddr)
        if key in seen:
            continue
        seen.add(key)
        ordered.append((family, socktype, proto, sockaddr))
    return ordered


def _open_upstream_socket(
    host: str,
    port: int,
    timeout: float,
    source_address: Optional[Tuple[str, int]] = None,
) -> socket.socket:
    addresses = _preferred_upstream_addresses(host, port)
    if not addresses:
        raise OSError(f"无法解析上游地址：{host}")
    per_address_timeout = min(
        float(timeout), CONNECT_ADDRESS_TIMEOUT_SECONDS
    )
    last_error: Optional[OSError] = None
    for family, socktype, proto, sockaddr in addresses:
        candidate = socket.socket(family, socktype, proto)
        try:
            candidate.settimeout(per_address_timeout)
            if source_address:
                candidate.bind(source_address)
            candidate.connect(sockaddr)
            candidate.settimeout(float(timeout))
            return candidate
        except OSError as error:
            last_error = error
            candidate.close()
    if last_error is not None:
        raise last_error
    raise OSError(f"无法连接上游地址：{host}")


class _IPv4FirstHTTPConnection(http.client.HTTPConnection):
    def connect(self) -> None:
        self.sock = _open_upstream_socket(
            self.host,
            self.port,
            self.timeout,
            getattr(self, "source_address", None),
        )
        if self._tunnel_host:
            self._tunnel()


class _IPv4FirstHTTPSConnection(http.client.HTTPSConnection):
    def connect(self) -> None:
        sock = _open_upstream_socket(
            self.host,
            self.port,
            self.timeout,
            getattr(self, "source_address", None),
        )
        self.sock = sock
        if self._tunnel_host:
            self._tunnel()
        server_hostname = self._tunnel_host or self.host
        self.sock = self._context.wrap_socket(
            sock, server_hostname=server_hostname
        )


class RelayServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        address: Tuple[str, int],
        handler: Type[BaseHTTPRequestHandler],
        manager: ModelManager,
        usage_store: Optional[UsageStore] = None,
    ) -> None:
        self.manager = manager
        self.usage_store = usage_store or UsageStore(
            manager.data_dir / "usage.sqlite3"
        )
        super().__init__(address, handler)


def _route_for_model(
    state: Dict[str, Any], codex_model_id: str
) -> Optional[Tuple[Dict[str, Any], Dict[str, Any]]]:
    matches = []
    for provider in state.get("providers", []):
        for model in provider.get("models", []):
            if (
                codex_model_identifier(provider, model) == codex_model_id
                and model.get("enabled") is True
                and model.get("verification", {}).get("status") == "passed"
            ):
                matches.append((provider, model))
    return matches[0] if len(matches) == 1 else None


def _route_for_active_model(
    state: Dict[str, Any],
) -> Optional[Tuple[Dict[str, Any], Dict[str, Any]]]:
    active_model = state.get("active_model")
    for provider in state.get("providers", []):
        for model in provider.get("models", []):
            if (
                model.get("id") == active_model
                and model.get("enabled") is True
                and model.get("verification", {}).get("status") == "passed"
            ):
                return provider, model
    return None


def _closed_model_reason(
    state: Dict[str, Any], codex_model_id: str
) -> Optional[Tuple[Dict[str, Any], Dict[str, Any], str]]:
    for provider in state.get("providers", []):
        for model in provider.get("models", []):
            if codex_model_identifier(provider, model) != codex_model_id:
                continue
            verification = model.get("verification") or {}
            status = verification.get("status")
            if model.get("enabled") is True and status == "passed":
                return None
            if model.get("auto_disabled") is True:
                reason = str(
                    model.get("auto_disabled_reason")
                    or verification.get("message")
                    or "检测未通过"
                )
            elif status == "pending":
                reason = "模型尚未通过开启检测，请在 Span Relay 中开启模型并完成检测"
            else:
                reason = str(
                    verification.get("message") or "模型已被关闭"
                )
            return provider, model, reason
    return None


def _quota_key(
    provider: Dict[str, Any], model: Dict[str, Any]
) -> Tuple[str, str, str]:
    return (
        str(provider.get("id") or ""),
        str(model.get("id") or ""),
        str(model.get("quota_epoch") or ""),
    )


def _quota_available(
    provider: Dict[str, Any],
    model: Dict[str, Any],
    used_by_epoch: Dict[tuple, int],
    model_blocks: Dict[tuple, Dict[str, str]],
) -> Tuple[bool, str]:
    key = _quota_key(provider, model)
    block = model_blocks.get(key)
    if block:
        return False, str(block.get("reason") or "上游无可用额度")
    limit = model.get("token_quota")
    if isinstance(limit, int):
        used = int(used_by_epoch.get(key, 0))
        if used >= limit:
            return False, "Token 可用额度已归零"
    return True, ""


def _request_has_image(value: Any) -> bool:
    if isinstance(value, list):
        return any(_request_has_image(item) for item in value)
    if not isinstance(value, dict):
        return False
    value_type = value.get("type")
    if isinstance(value_type, str) and "image" in value_type.lower():
        return True
    if "image_url" in value or "input_image" in value:
        return True
    for key, nested in value.items():
        if key in {"instructions", "tools"}:
            continue
        if _request_has_image(nested):
            return True
    return False


def _responses_endpoint(base_url: str) -> Tuple[str, str, int, str]:
    parsed = urlsplit(base_url)
    scheme = parsed.scheme
    host = parsed.hostname or ""
    port = parsed.port or (443 if scheme == "https" else 80)
    path = parsed.path.rstrip("/")
    return scheme, host, port, path


def _workbuddy_environment_error(
    provider: Dict[str, Any],
) -> Optional[Tuple[str, str]]:
    if provider.get("kind") != "workbuddy":
        return None
    try:
        from .environment import detect_workbuddy_environment

        environment = detect_workbuddy_environment()
    except Exception:
        environment = {}
    if not environment.get("installed"):
        return (
            "未找到 WorkBuddy 相关环境：请先安装并登录官方 WorkBuddy 桌面客户端",
            "workbuddy_environment_unavailable",
        )
    if not environment.get("logged_in"):
        return (
            "WorkBuddy 未登录：请先打开官方 WorkBuddy 客户端完成登录",
            "workbuddy_not_logged_in",
        )
    return None


def _safe_upstream_message(value: Any, api_key: str) -> str:
    message = str(value or "").strip().replace("\n", " ")
    if api_key:
        message = message.replace(api_key, "[已隐藏]")
    return message[:300] or "上游未返回错误详情"


def probe_upstream_model(
    provider: Dict[str, Any],
    model: Dict[str, Any],
    request_payload: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    parsed_url = urlsplit(provider["base_url"])
    endpoint = parsed_url.path.rstrip("/")
    endpoint_url = urlunsplit(
        (parsed_url.scheme, parsed_url.netloc, endpoint, "", "")
    )
    payload = (
        dict(request_payload)
        if isinstance(request_payload, dict)
        else {
            "model": model["id"],
            "instructions": "You are a helpful assistant.",
            "input": "OK",
            "max_output_tokens": 1,
            "reasoning": {"effort": "none"},
            "stream": False,
        }
    )
    payload["model"] = model["id"]
    headers = {"Content-Type": "application/json"}
    api_key = str(provider.get("api_key") or "")
    if api_key:
        headers["Authorization"] = "Bearer " + api_key

    def perform_request(
        attempt_payload: Dict[str, Any],
    ) -> Dict[str, Any]:
        probe_request = urlrequest.Request(
            endpoint_url,
            data=json.dumps(
                attempt_payload, separators=(",", ":")
            ).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        response = None
        try:
            try:
                response = urlrequest.urlopen(
                    probe_request, timeout=PROBE_TIMEOUT_SECONDS + 5
                )
            except urlerror.HTTPError as error:
                response = error
            status_code = response.status
            reason = getattr(response, "reason", "")
            content_type = response.headers.get("Content-Type") or ""
            raw = response.read(2 * 1024 * 1024)
            response_text = raw.decode("utf-8", errors="replace")
            if api_key:
                response_text = response_text.replace(api_key, "[已隐藏]")
            detail = ""
            parsed = None
            try:
                parsed = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, ValueError):
                parsed = None
            if isinstance(parsed, dict):
                error = parsed.get("error")
                if isinstance(error, dict):
                    detail = error.get("message") or error.get("type") or ""
                elif error:
                    detail = str(error)
                if not detail and parsed.get("status") == "failed":
                    detail = "上游返回 failed 状态"
            return {
                "ok": 200 <= status_code < 300 and not detail,
                "status_code": status_code,
                "reason": reason,
                "detail": _safe_upstream_message(
                    detail or f"HTTP {status_code} {reason}", api_key
                ),
                "content_type": content_type,
                "body": response_text,
                "request": attempt_payload,
            }
        except (OSError, urlerror.URLError, http.client.HTTPException) as error:
            return {
                "ok": False,
                "status_code": None,
                "reason": "",
                "detail": _safe_upstream_message(
                    f"无法连接上游（{error.__class__.__name__}）", api_key
                ),
                "content_type": "",
                "body": "",
                "request": attempt_payload,
            }
        finally:
            if response is not None:
                response.close()

    def is_reasoning_incompatibility(message: str) -> bool:
        lowered = message.lower()
        direct = (
            "does not support disabling thinking",
            "requires adaptive thinking",
            "supported thinking type",
            "reasoning is not supported",
            "unsupported reasoning",
        )
        if any(fragment in lowered for fragment in direct):
            return True
        return "reasoning" in lowered and any(
            fragment in lowered
            for fragment in ("unknown", "unsupported", "not support")
        )

    attempts = []
    current_payload = dict(payload)
    for attempt_number in range(2):
        attempt = perform_request(current_payload)
        attempts.append(
            {
                "request": attempt["request"],
                "response": {
                    "status_code": attempt["status_code"],
                    "content_type": attempt["content_type"],
                    "body": attempt["body"],
                },
            }
        )
        if attempt["ok"]:
            return {
                "ok": True,
                "status_code": attempt["status_code"],
                "message": "连接成功",
                "request": attempt["request"],
                "response": attempts[-1]["response"],
                "attempts": attempts,
                "fallback_note": (
                    "上游不支持关闭思考，已自动移除 reasoning 参数后重试"
                    if attempt_number > 0
                    else ""
                ),
            }
        if (
            attempt_number == 0
            and "reasoning" in current_payload
            and is_reasoning_incompatibility(attempt["detail"])
        ):
            current_payload = dict(current_payload)
            current_payload.pop("reasoning", None)
            continue
        return {
            "ok": False,
            "status_code": attempt["status_code"],
            "message": attempt["detail"],
            "request": attempt["request"],
            "response": attempts[-1]["response"],
            "attempts": attempts,
        }
    return {
        "ok": False,
        "status_code": None,
        "message": "上游测试失败",
        "request": current_payload,
        "response": {"status_code": None, "content_type": "", "body": ""},
        "attempts": attempts,
    }


class RelayHandler(BaseHTTPRequestHandler):
    server: RelayServer
    protocol_version = "HTTP/1.1"
    server_version = "SpanRelay/" + __version__

    def log_message(self, fmt: str, *args: Any) -> None:
        path = urlsplit(self.path).path
        print(f"[Span Relay {self.log_date_time_string()}] {self.command} {path}")

    def _send_json(self, status: int, payload: Dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _send_error(
        self, status: int, message: str, error_type: str = "relay_error"
    ) -> None:
        self._send_json(
            status,
            {
                "error": {
                    "message": message,
                    "type": error_type,
                    "code": status,
                }
            },
        )

    def _valid_local_host(self) -> bool:
        port = self.server.server_address[1]
        return self.headers.get("Host", "") in {
            f"127.0.0.1:{port}",
            f"localhost:{port}",
            f"[::1]:{port}",
        }

    def do_GET(self) -> None:
        if not self._valid_local_host():
            self._send_error(HTTPStatus.FORBIDDEN, "Host 不在本机允许列表中")
            return
        path = urlsplit(self.path).path
        if path == "/healthz":
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "service": "Span Relay",
                    "version": __version__,
                    "checks": {"relay": "ok"},
                },
            )
            return
        if path in ("/v1/models", "/models"):
            try:
                state = self.server.manager.load_state()
            except ManagerError as error:
                self._send_error(HTTPStatus.SERVICE_UNAVAILABLE, str(error))
                return
            public_models = []
            auto_route = auto_dispatch_model(state)
            if auto_route is not None:
                auto_provider, auto_model = auto_route
                public_models.append(
                    {
                        "id": codex_model_identifier(
                            auto_provider, auto_model
                        ),
                        "object": "model",
                        "owned_by": "span-relay",
                    }
                )
            public_models.extend(
                {
                    "id": codex_model_identifier(provider, model),
                    "object": "model",
                    "owned_by": "span-relay",
                }
                for provider in state.get("providers", [])
                for model in provider.get("models", [])
                if model.get("enabled") is True
                and model.get("verification", {}).get("status") == "passed"
            )
            self._send_json(
                HTTPStatus.OK,
                {
                    "object": "list",
                    "data": public_models,
                },
            )
            return
        self._send_error(HTTPStatus.NOT_FOUND, "接口不存在")

    def _read_request_json(self) -> Dict[str, Any]:
        content_type = self.headers.get("Content-Type", "")
        if content_type.split(";", 1)[0].strip().lower() != "application/json":
            raise ManagerError("请求必须使用 application/json")
        raw_length = self.headers.get("Content-Length")
        if raw_length is None:
            raise ManagerError("请求体长度缺失")
        try:
            length = int(raw_length)
        except ValueError:
            raise ManagerError("请求体长度无效")
        if length < 0 or length > RELAY_MAX_REQUEST_BYTES:
            raise ManagerError("请求体过大")
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise ManagerError("请求体不是合法的 JSON")
        if not isinstance(payload, dict):
            raise ManagerError("请求体必须是 JSON 对象")
        return payload

    def _forward_headers(self, provider: Dict[str, Any]) -> Dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "Accept": self.headers.get("Accept", "application/json, text/event-stream"),
            "Connection": "close",
            "User-Agent": f"SpanRelay/{__version__}",
        }
        for name in (
            "OpenAI-Beta",
            "originator",
            "session_id",
            "conversation_id",
        ):
            value = self.headers.get(name)
            if value:
                headers[name] = value
        if provider.get("api_key"):
            headers["Authorization"] = "Bearer " + provider["api_key"]
        return headers

    def _copy_response(
        self,
        upstream: http.client.HTTPResponse,
        capture: UsageCapture,
        usage_ready: Optional[Callable[[Optional[Dict[str, int]]], None]] = None,
        prefetched_body: Optional[bytes] = None,
    ) -> bool:
        content_type = upstream.getheader("Content-Type")
        content_length = upstream.getheader("Content-Length")
        transfer_encoding = upstream.getheader("Transfer-Encoding")
        no_body = self.command == "HEAD" or upstream.status in (204, 304)
        chunked = not no_body and not (
            content_length and not transfer_encoding
        )
        reader = getattr(upstream, "read1", upstream.read)
        buffered_body: Optional[bytearray] = None
        try:
            if no_body:
                captured = capture.finish()
                if usage_ready:
                    usage_ready(captured.get("usage"))
            elif not capture.streaming:
                # Buffer ordinary JSON responses so the usage ledger is
                # committed before the client receives the completed reply.
                buffered_body = bytearray()
                while True:
                    chunk = reader(64 * 1024)
                    if not chunk:
                        break
                    capture.feed(chunk)
                    buffered_body.extend(chunk)
                captured = capture.finish()
                if usage_ready:
                    usage_ready(captured.get("usage"))

            self.send_response(upstream.status, upstream.reason)
            if content_type:
                self.send_header("Content-Type", content_type)
            for name in ("Cache-Control", "Content-Encoding", "X-Request-Id"):
                value = upstream.getheader(name)
                if value:
                    self.send_header(name, value)
            self.send_header("X-Span-Relay", "1")
            if no_body and content_length:
                self.send_header("Content-Length", content_length)
            elif chunked:
                self.send_header("Transfer-Encoding", "chunked")
            elif content_length:
                self.send_header("Content-Length", content_length)
            self.send_header("Connection", "close")
            self.end_headers()
            if no_body:
                return True

            if prefetched_body is not None:
                capture.feed(prefetched_body)
                self._write_body_chunk(prefetched_body, chunked)
                captured = capture.finish()
                if usage_ready:
                    usage_ready(captured.get("usage"))
                if chunked:
                    self.wfile.write(b"0\r\n\r\n")
                    self.wfile.flush()
                return True

            if buffered_body is not None:
                self._write_body_chunk(bytes(buffered_body), chunked)
            else:
                while True:
                    chunk = reader(64 * 1024)
                    if not chunk:
                        break
                    capture.feed(chunk)
                    if capture.usage is not None and usage_ready:
                        usage_ready(dict(capture.usage))
                        usage_ready = None
                    self._write_body_chunk(chunk, chunked)
                captured = capture.finish()
                if usage_ready:
                    usage_ready(captured.get("usage"))

            if not chunked:
                self.wfile.flush()
            else:
                self.wfile.write(b"0\r\n\r\n")
                self.wfile.flush()
            return True
        except (BrokenPipeError, ConnectionResetError, OSError, http.client.HTTPException):
            return False

    def _write_body_chunk(self, chunk: bytes, chunked: bool) -> None:
        if chunked:
            self.wfile.write(f"{len(chunk):x}\r\n".encode("ascii"))
            self.wfile.write(chunk)
            self.wfile.write(b"\r\n")
        else:
            self.wfile.write(chunk)
        self.wfile.flush()

    def do_POST(self) -> None:
        if not self._valid_local_host():
            self._send_error(HTTPStatus.FORBIDDEN, "Host 不在本机允许列表中")
            return
        path = urlsplit(self.path).path
        if path not in ("/v1/responses", "/responses"):
            self._send_error(HTTPStatus.NOT_FOUND, "接口不存在")
            return
        try:
            payload = self._read_request_json()
            state = self.server.manager.load_state()
        except ManagerError as error:
            self._send_error(HTTPStatus.BAD_REQUEST, str(error))
            return
        request_messages = extract_request_messages(payload)

        requested_model = payload.get("model")
        auto_route = auto_dispatch_model(state)
        auto_codex_id = (
            codex_model_identifier(*auto_route)
            if auto_route is not None
            else ""
        )
        use_auto_dispatch = False
        route: Optional[Tuple[Dict[str, Any], Dict[str, Any]]] = None
        if isinstance(requested_model, str) and requested_model.strip():
            requested_model = requested_model.strip()
            if auto_codex_id and requested_model == auto_codex_id:
                use_auto_dispatch = True
            else:
                route = _route_for_model(state, requested_model)
        else:
            requested_model = state.get("active_model") or ""
            if requested_model == AUTO_DISPATCH_ID:
                use_auto_dispatch = True
                requested_model = auto_codex_id or AUTO_DISPATCH_ID
            else:
                route = _route_for_active_model(state)

        used_by_epoch = self.server.usage_store.quota_usage()
        model_blocks = self.server.usage_store.model_blocks()
        if use_auto_dispatch:
            candidates = (
                auto_route and _auto_dispatch_routes(state) or []
            )
            if _request_has_image(payload.get("input")):
                candidates = [
                    pair
                    for pair in candidates
                    if pair[1].get("modality") == "text_image"
                ]
            if not candidates:
                self._send_error(
                    HTTPStatus.SERVICE_UNAVAILABLE,
                    "自动调度中没有可用于当前请求的模型",
                    "model_not_available",
                )
                return
        elif route is None:
            closed = _closed_model_reason(state, str(requested_model or ""))
            if closed is not None:
                _provider, _model, closed_reason = closed
                self._send_error(
                    HTTPStatus.SERVICE_UNAVAILABLE,
                    f"模型“{requested_model}”已关闭：{closed_reason}。"
                    "如果 Codex 仍显示该模型，说明客户端仍在使用旧模型列表；"
                    "请切换其他可用模型，或恢复额度并重启 Span Relay 重新检测。",
                    "model_closed",
                )
                return
            self._send_error(
                HTTPStatus.NOT_FOUND,
                f"Span Relay 中没有配置模型：{requested_model or '未指定'}",
                "model_not_found",
            )
            return
        else:
            candidates = [route]
            available, reason = _quota_available(
                route[0], route[1], used_by_epoch, model_blocks
            )
            if not available:
                self.server.manager.auto_disable_model(
                    str(route[0].get("id") or ""),
                    str(route[1].get("id") or ""),
                    reason,
                )
                self._send_error(
                    HTTPStatus.SERVICE_UNAVAILABLE,
                    f"模型“{codex_model_identifier(route[0], route[1])}”"
                    f"已关闭：{reason}。请在 Codex 中切换其他可用模型。",
                    "model_closed",
                )
                return

        if not use_auto_dispatch:
            workbuddy_error = _workbuddy_environment_error(
                candidates[0][0]
            )
            if workbuddy_error is not None:
                self._send_error(
                    HTTPStatus.SERVICE_UNAVAILABLE,
                    workbuddy_error[0],
                    workbuddy_error[1],
                )
                return

        def attempt_upstream(
            provider: Dict[str, Any],
            model: Dict[str, Any],
            is_auto: bool,
        ) -> str:
            codex_model_id = codex_model_identifier(provider, model)
            scheme, host, port, upstream_path = _responses_endpoint(
                provider["base_url"]
            )
            relay_port = self.server.server_address[1]
            if (
                host in {"127.0.0.1", "localhost", "::1"}
                and port == relay_port
            ):
                self._send_error(
                    HTTPStatus.LOOP_DETECTED,
                    "第三方服务商地址不能指回 Span Relay 自身",
                    "relay_loop",
                )
                return "finished"

            attempt_payload = dict(payload)
            attempt_payload["model"] = model["id"]
            encoded_text = json.dumps(
                attempt_payload,
                ensure_ascii=False,
                separators=(",", ":"),
            )
            encoded = encoded_text.encode("utf-8")
            headers = self._forward_headers(provider)
            connection_class = (
                _IPv4FirstHTTPSConnection
                if scheme == "https"
                else _IPv4FirstHTTPConnection
            )
            connection = connection_class(
                host, port, timeout=UPSTREAM_TIMEOUT_SECONDS
            )
            started = time.monotonic()
            upstream_status: Optional[int] = None
            request_id = ""
            capture: Optional[UsageCapture] = None
            outcome = "connection_error"
            recorded = False
            quota_epoch = str(model.get("quota_epoch") or "")

            def persist_usage(
                usage: Optional[Dict[str, int]], final_outcome: str
            ) -> None:
                nonlocal recorded
                if recorded:
                    return
                recorded = True
                try:
                    self.server.usage_store.record(
                        provider_id=str(provider.get("id") or ""),
                        provider_name=str(provider.get("name") or ""),
                        model_id=str(model.get("id") or ""),
                        model_name=str(
                            model.get("display_name")
                            or model.get("id")
                            or ""
                        ),
                        codex_model_id=codex_model_id,
                        quota_epoch=quota_epoch,
                        outcome=final_outcome,
                        http_status=upstream_status,
                        usage=usage,
                        duration_ms=int(
                            (time.monotonic() - started) * 1000
                        ),
                        stream=bool(capture.streaming) if capture else False,
                        request_id=request_id,
                        request_messages=request_messages,
                        response_text=(
                            capture.response_text() if capture else ""
                        ),
                        request_body=encoded_text,
                        response_body=(
                            capture.response_body() if capture else ""
                        ),
                        response_content_type=(
                            capture.content_type if capture else ""
                        ),
                        conversation_truncated=(
                            capture.response_body_truncated()
                            if capture
                            else False
                        ),
                    )
                    limit = model.get("token_quota")
                    if isinstance(limit, int) and usage is not None:
                        used_tokens = int(
                            self.server.usage_store.quota_usage().get(
                                _quota_key(provider, model), 0
                            )
                        )
                        if used_tokens >= limit:
                            self.server.manager.auto_disable_model(
                                str(provider.get("id") or ""),
                                str(model.get("id") or ""),
                                (
                                    "Token 可用额度已用完"
                                    f"（{used_tokens} / {limit}）"
                                ),
                            )
                except Exception as error:
                    print(
                        "[Span Relay] 无法写入用量统计："
                        f"{error.__class__.__name__}"
                    )

            def capture_ready(usage: Optional[Dict[str, int]]) -> None:
                if (
                    upstream_status is not None
                    and 200 <= upstream_status < 300
                ):
                    final_outcome = (
                        "completed"
                        if usage is not None
                        else "usage_missing"
                    )
                else:
                    final_outcome = "upstream_error"
                persist_usage(usage, final_outcome)

            try:
                connection.request(
                    "POST",
                    upstream_path,
                    body=encoded,
                    headers=headers,
                )
                upstream = connection.getresponse()
                upstream_status = upstream.status
                request_id = upstream.getheader("X-Request-Id") or ""
                prefetched_body: Optional[bytes] = None
                quota_error = upstream_status == 402
                reason = "上游返回 HTTP 402，无可用额度"
                if is_auto and upstream_status in (402, 403, 429):
                    raw_length = upstream.getheader("Content-Length")
                    can_prefetch = upstream_status == 402
                    if raw_length is not None:
                        try:
                            can_prefetch = int(raw_length) <= 256 * 1024
                        except ValueError:
                            can_prefetch = False
                    elif upstream_status in (403, 429):
                        can_prefetch = "chunked" in (
                            upstream.getheader("Transfer-Encoding") or ""
                        ).lower()
                    if can_prefetch:
                        raw_detail = upstream.read(256 * 1024)
                        prefetched_body = raw_detail
                        detail = ""
                        try:
                            parsed = json.loads(
                                raw_detail.decode("utf-8", errors="replace")
                            )
                            error_value = (
                                parsed.get("error")
                                if isinstance(parsed, dict)
                                else None
                            )
                            if isinstance(error_value, dict):
                                detail = str(
                                    error_value.get("message_zh")
                                    or error_value.get("message")
                                    or error_value.get("type")
                                    or ""
                                )
                            elif isinstance(error_value, str):
                                detail = error_value
                        except (UnicodeError, ValueError):
                            pass
                        haystack = (
                            detail + " " + raw_detail.decode("utf-8", errors="ignore")
                        ).lower()
                        quota_error = upstream_status == 402 or any(
                            keyword in haystack
                            for keyword in (
                                "quota",
                                "insufficient",
                                "exhausted",
                                "billing",
                                "credit",
                                "额度",
                                "余额",
                                "欠费",
                                "后付费",
                            )
                        )
                        if quota_error and detail:
                            reason = _safe_upstream_message(detail, "")
                if quota_error:
                    try:
                        self.server.usage_store.block_model(
                            str(provider.get("id") or ""),
                            str(model.get("id") or ""),
                            quota_epoch,
                            reason,
                        )
                    except Exception as error:
                        print(
                            "[Span Relay] 无法记录上游无额度状态："
                            f"{error.__class__.__name__}"
                        )
                    model_blocks[_quota_key(provider, model)] = {
                        "reason": reason
                    }
                    self.server.manager.auto_disable_model(
                        str(provider.get("id") or ""),
                        str(model.get("id") or ""),
                        reason,
                    )
                    if is_auto:
                        outcome = "upstream_quota_exhausted"
                        return "quota_exhausted"

                capture = UsageCapture(
                    upstream.getheader("Content-Type") or "",
                    streaming=attempt_payload.get("stream") is True,
                )
                forwarded = self._copy_response(
                    upstream,
                    capture,
                    capture_ready,
                    prefetched_body=prefetched_body,
                )
                captured = capture.finish()
                if not recorded:
                    if not forwarded:
                        outcome = "client_disconnected"
                    elif (
                        upstream_status is not None
                        and 200 <= upstream_status < 300
                    ):
                        outcome = (
                            "completed"
                            if captured.get("usage") is not None
                            else "usage_missing"
                        )
                    else:
                        outcome = "upstream_error"
                return "finished"
            except (BrokenPipeError, ConnectionResetError):
                outcome = "client_disconnected"
                return "finished"
            except (OSError, http.client.HTTPException) as error:
                outcome = "connection_error"
                if not self.wfile.closed:
                    try:
                        self._send_error(
                            HTTPStatus.BAD_GATEWAY,
                            "无法连接第三方服务商："
                            f"{provider['name']} "
                            f"({error.__class__.__name__})",
                            "upstream_connection_error",
                        )
                    except (BrokenPipeError, ConnectionResetError):
                        pass
                return "finished"
            finally:
                usage = None
                if capture is not None:
                    captured = capture.finish()
                    usage = captured.get("usage")
                persist_usage(usage, outcome)
                connection.close()

        if not use_auto_dispatch:
            attempt_upstream(candidates[0][0], candidates[0][1], False)
            return

        skipped: List[str] = []
        for provider, model in candidates:
            workbuddy_error = _workbuddy_environment_error(provider)
            if workbuddy_error is not None:
                label = (
                    f"「{provider['name']}」"
                    f"{model.get('display_name') or model['id']}"
                )
                skipped.append(f"{label}：{workbuddy_error[0]}")
                continue
            available, reason = _quota_available(
                provider, model, used_by_epoch, model_blocks
            )
            label = (
                f"「{provider['name']}」"
                f"{model.get('display_name') or model['id']}"
            )
            if not available:
                skipped.append(f"{label}：{reason}")
                continue
            result = attempt_upstream(provider, model, True)
            if result == "quota_exhausted":
                skipped.append(f"{label}：上游无可用额度")
                continue
            return

        detail = "；".join(skipped) if skipped else "没有可尝试的模型"
        self._send_error(
            HTTPStatus.TOO_MANY_REQUESTS,
            f"自动调度已停止：所有模型均无可用额度（{detail}）",
            "model_quota_exhausted",
        )


def create_relay_server(
    manager: ModelManager,
    host: str = "127.0.0.1",
    port: int = 8787,
    usage_store: Optional[UsageStore] = None,
) -> RelayServer:
    return RelayServer((host, port), RelayHandler, manager, usage_store)
