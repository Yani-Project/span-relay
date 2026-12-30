from __future__ import annotations

import argparse
import errno
import json
import secrets
import threading
import webbrowser
from datetime import datetime, timedelta, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Optional, Type
from urllib.parse import parse_qs, urlsplit

from . import __version__
from .core import (
    DEFAULT_RELAY_URL,
    MAX_CONFIG_IMPORT_BYTES,
    MAX_REQUEST_BYTES,
    ManagerError,
    ModelManager,
)
from .environment import detect_codex_environment, restart_codex_desktop
from .health import check_relay_health
from .relay import RelayServer, create_relay_server
from .settings import SettingsStore
from .usage import MAX_RECENT_PAGE_SIZE, UsageStore, attach_quota_status
from .vpn_gateway import LanHaiGateway, VPNGatewayError
from .workbuddy import stop_workbuddy_bridge


STATIC_DIR = Path(__file__).resolve().parent / "static"
CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".png": "image/png",
    ".jpg": "image/jpeg",
}
VPN_OFFICIAL_SITE_URL = "https://app.lanhai.in:7779/"


def _settings_for_response(
    server: Any, settings: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    result = dict(
        settings if settings is not None else server.settings_store.load()
    )
    manager = getattr(server, "auto_start_manager", None)
    supported = bool(manager and manager.supported())
    if supported:
        result["auto_start"] = manager.is_enabled()
    result["auto_start_supported"] = supported
    return result


def _extract_probe_usage(result: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    response = result.get("response")
    if not isinstance(response, dict):
        return None
    body = str(response.get("body") or "")
    if not body:
        return None
    try:
        payload = json.loads(body)
    except ValueError:
        return None
    candidates = [payload]
    if isinstance(payload, dict) and isinstance(payload.get("response"), dict):
        candidates.append(payload["response"])
    for candidate in candidates:
        if isinstance(candidate, dict) and isinstance(
            candidate.get("usage"), dict
        ):
            return candidate["usage"]
    return None


def _record_model_test_usage(
    usage_store: UsageStore,
    provider_input: Dict[str, Any],
    model_input: Dict[str, Any],
    result: Dict[str, Any],
) -> None:
    provider_name = str(provider_input.get("name") or "").strip() or "测试服务商"
    provider_id = str(provider_input.get("id") or "").strip() or f"adhoc:{provider_name}"
    model_id = str(model_input.get("id") or "").strip()
    model_name = str(model_input.get("display_name") or model_id).strip() or model_id
    response = result.get("response")
    if not isinstance(response, dict):
        response = {}
    usage = _extract_probe_usage(result)
    status_code = response.get("status_code")
    if result.get("status") == "passed":
        outcome = "completed" if usage is not None else "usage_missing"
    elif status_code is not None:
        outcome = "upstream_error"
    else:
        outcome = "connection_error"
    usage_store.record(
        provider_id=provider_id,
        provider_name=provider_name,
        model_id=model_id,
        model_name=model_name,
        codex_model_id=f"模型检测 · {model_name}",
        outcome=outcome,
        http_status=status_code if isinstance(status_code, int) else None,
        usage=usage,
        duration_ms=int(result.get("latency_ms") or 0),
        stream=False,
        request_body=json.dumps(
            result.get("request") or {},
            ensure_ascii=False,
            separators=(",", ":"),
        ),
        response_body=str(response.get("body") or ""),
        response_content_type=str(response.get("content_type") or ""),
    )


class ManagerHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        address: tuple,
        handler: Type[BaseHTTPRequestHandler],
        manager: ModelManager,
        usage_store: Optional[UsageStore] = None,
        settings_store: Optional[SettingsStore] = None,
        vpn_gateway: Optional[LanHaiGateway] = None,
    ) -> None:
        self.manager = manager
        self.usage_store = usage_store or UsageStore(
            manager.data_dir / "usage.sqlite3"
        )
        self.settings_store = settings_store or SettingsStore(manager.data_dir)
        self.vpn_gateway = vpn_gateway or LanHaiGateway()
        self.manager_lock = manager.state_lock
        self.csrf_token = secrets.token_urlsafe(32)
        super().__init__(address, handler)


class ManagerHandler(BaseHTTPRequestHandler):
    server: ManagerHTTPServer
    server_version = "SpanRelay/" + __version__

    def log_message(self, fmt: str, *args: Any) -> None:
        # Request lines contain paths only; never log bodies or API keys.
        print(f"[{self.log_date_time_string()}] {fmt % args}")

    def _host_names(self) -> set:
        port = self.server.server_address[1]
        return {
            f"127.0.0.1:{port}",
            f"localhost:{port}",
            f"[::1]:{port}",
        }

    def _valid_host(self) -> bool:
        return self.headers.get("Host", "") in self._host_names()

    def _valid_mutation_request(self) -> bool:
        if not self._valid_host():
            return False
        if self.headers.get("X-Manager-Token", "") != self.server.csrf_token:
            return False
        origin = self.headers.get("Origin")
        if origin:
            parsed = urlsplit(origin)
            authority = parsed.netloc
            if (
                parsed.scheme != "http"
                or authority not in self._host_names()
                or parsed.path not in ("", "/")
            ):
                return False
        return True

    def _send_bytes(
        self,
        status: int,
        body: bytes,
        content_type: str,
        cache: str = "no-store",
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "img-src 'self' data:; connect-src 'self'; "
            "frame-src https://docs.qq.com; object-src 'none'; "
            "base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
        )
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, status: int, payload: Dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send_bytes(status, body, "application/json; charset=utf-8")

    def _ok(
        self,
        state: Dict[str, Any],
        message: Optional[str] = None,
        extra: Optional[Dict[str, Any]] = None,
    ) -> None:
        public_state = attach_quota_status(
            self.server.manager.public_state(state),
            self.server.usage_store,
        )
        payload: Dict[str, Any] = {
            "ok": True,
            "state": public_state,
        }
        if message:
            payload["message"] = message
        if extra:
            payload.update(extra)
        self._send_json(HTTPStatus.OK, payload)

    def _error(self, status: int, message: str) -> None:
        self._send_json(status, {"ok": False, "error": message})

    def _serve_static(self, name: str) -> None:
        path = STATIC_DIR / name
        if not path.is_file():
            self._error(HTTPStatus.NOT_FOUND, "页面资源不存在")
            return
        data = path.read_bytes()
        suffix = path.suffix
        if name == "index.html":
            # The token is URL-safe and is embedded in a quoted meta attribute.
            token = self.server.csrf_token.replace("&", "&amp;").replace('"', "&quot;")
            data = data.replace(b"__MANAGER_TOKEN__", token.encode("utf-8"))
        self._send_bytes(
            HTTPStatus.OK,
            data,
            CONTENT_TYPES.get(suffix, "application/octet-stream"),
            "no-store" if name == "index.html" else "public, max-age=300",
        )

    def _read_json_body(self, max_bytes: int = MAX_REQUEST_BYTES) -> Any:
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
        if length < 0 or length > max_bytes:
            raise ManagerError("请求体过大")
        raw = self.rfile.read(length)
        try:
            return json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise ManagerError("请求体不是合法的 JSON")

    def do_GET(self) -> None:
        if not self._valid_host():
            self._error(HTTPStatus.FORBIDDEN, "Host 不在本机允许列表中")
            return
        path = urlsplit(self.path).path
        if path == "/":
            self._serve_static("index.html")
            return
        if path == "/static/app.css":
            self._serve_static("app.css")
            return
        if path == "/static/app.js":
            self._serve_static("app.js")
            return
        if path == "/static/i18n.js":
            self._serve_static("i18n.js")
            return
        if path == "/static/logo.png":
            self._serve_static("logo.png")
            return
        if path == "/static/codex-logo.png":
            self._serve_static("codex-logo.png")
            return
        if path == "/static/workbuddy-logo.png":
            self._serve_static("workbuddy-logo.png")
            return
        if path == "/static/sponsor-code.jpg":
            self._serve_static("sponsor-code.jpg")
            return
        if path == "/api/state":
            try:
                with self.server.manager_lock:
                    state = self.server.manager.load_state()
                    payload = attach_quota_status(
                        self.server.manager.public_state(state),
                        self.server.usage_store,
                    )
            except ManagerError as error:
                self._error(HTTPStatus.BAD_REQUEST, str(error))
                return
            except Exception:
                self._error(HTTPStatus.INTERNAL_SERVER_ERROR, "读取配置时发生内部错误")
                return
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "state": payload,
                    "csrf_token": self.server.csrf_token,
                },
            )
            return
        if path == "/api/health":
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "version": __version__,
                    "relay_base_url": self.server.manager.relay_base_url,
                },
            )
            return
        if path == "/api/settings":
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "settings": _settings_for_response(self.server),
                    "version": __version__,
                },
            )
            return
        if path == "/api/config/export":
            try:
                with self.server.manager_lock:
                    config = self.server.manager.export_configuration()
            except ManagerError as error:
                self._error(HTTPStatus.BAD_REQUEST, str(error))
                return
            except Exception:
                self._error(
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    "导出模型配置时发生内部错误",
                )
                return
            filename = (
                "span-relay-config-"
                + datetime.now().strftime("%Y%m%d-%H%M%S")
                + ".json"
            )
            self._send_json(
                HTTPStatus.OK,
                {"ok": True, "filename": filename, "config": config},
            )
            return
        if path == "/api/relay-health":
            result = check_relay_health(self.server.manager.relay_base_url)
            self._send_json(
                HTTPStatus.OK,
                {"ok": True, "relay": result},
            )
            return
        if path == "/api/environment":
            try:
                environment = detect_codex_environment()
            except Exception:
                self._error(
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    "检测 Codex 环境时发生内部错误",
                )
                return
            self._send_json(
                HTTPStatus.OK,
                {"ok": True, "environment": environment},
            )
            return
        if path == "/api/vpn/status":
            try:
                gateway = self.server.vpn_gateway.snapshot()
            except VPNGatewayError as error:
                self._error(HTTPStatus(error.status), str(error))
                return
            except Exception:
                self._error(
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    "读取蓝海加速状态时发生内部错误",
                )
                return
            self._send_json(
                HTTPStatus.OK,
                {"ok": True, "gateway": gateway},
            )
            return
        if path == "/api/vpn/connections":
            try:
                connections = self.server.vpn_gateway.connections()
            except VPNGatewayError as error:
                self._error(HTTPStatus(error.status), str(error))
                return
            except Exception:
                self._error(
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    "读取蓝海加速连接活动时发生内部错误",
                )
                return
            self._send_json(
                HTTPStatus.OK,
                {"ok": True, "connections": connections},
            )
            return
        if path == "/api/vpn/settings":
            try:
                vpn_settings = self.server.vpn_gateway.settings()
            except VPNGatewayError as error:
                self._error(HTTPStatus(error.status), str(error))
                return
            except Exception:
                self._error(
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    "读取 VPN 设置时发生内部错误",
                )
                return
            self._send_json(
                HTTPStatus.OK,
                {"ok": True, "vpn_settings": vpn_settings},
            )
            return
        if path == "/api/usage":
            try:
                query = parse_qs(urlsplit(self.path).query)
                raw_tz_offset = (query.get("tz_offset") or ["0"])[0]
                try:
                    timezone_offset = int(raw_tz_offset)
                except ValueError:
                    raise ManagerError("时区偏移无效")
                if not -840 <= timezone_offset <= 840:
                    raise ManagerError("时区偏移超出有效范围")
                raw_model_name = (
                    query.get("model_name") or query.get("model") or [""]
                )[0]
                raw_model_name = str(raw_model_name).strip()
                if len(raw_model_name) > 200:
                    raise ManagerError("模型名称筛选条件不能超过 200 个字符")
                raw_page = (query.get("page") or ["1"])[0]
                try:
                    page = int(raw_page)
                except (TypeError, ValueError):
                    raise ManagerError("页码必须是正整数")
                if page < 1:
                    raise ManagerError("页码必须是正整数")
                raw_page_size = (
                    query.get("page_size") or [str(MAX_RECENT_PAGE_SIZE)]
                )[0]
                try:
                    page_size = int(raw_page_size)
                except (TypeError, ValueError):
                    raise ManagerError("每页记录数必须是正整数")
                if page_size < 1:
                    raise ManagerError("每页记录数必须是正整数")
                page_size = min(page_size, MAX_RECENT_PAGE_SIZE)
                summary_options = {
                    "timezone_offset_minutes": timezone_offset,
                    "model_name": raw_model_name,
                    "page": page,
                    "page_size": page_size,
                }
                raw_start = (query.get("start") or [""])[0]
                raw_end = (query.get("end") or [""])[0]
                if raw_start or raw_end:
                    if not raw_start or not raw_end:
                        raise ManagerError("开始日期和结束日期必须同时选择")
                    try:
                        start_day = datetime.strptime(
                            raw_start, "%Y-%m-%d"
                        ).date()
                        end_day = datetime.strptime(
                            raw_end, "%Y-%m-%d"
                        ).date()
                    except ValueError:
                        raise ManagerError("日期格式必须为 YYYY-MM-DD")
                    if start_day > end_day:
                        raise ManagerError("开始日期不能晚于结束日期")
                    if (end_day - start_day).days > 3660:
                        raise ManagerError("日期范围不能超过 3660 天")
                    summary = self.server.usage_store.summary(
                        days=None,
                        start_date=raw_start,
                        end_date=raw_end,
                        **summary_options,
                    )
                else:
                    raw_days = (query.get("days") or ["0"])[0]
                    if raw_days not in ("0", "1", "7", "30"):
                        raise ManagerError(
                            "用量统计时间范围只支持全部、今天、近 7 天或近 30 天"
                        )
                    if raw_days == "1":
                        local_today = (
                            datetime.now(timezone.utc)
                            + timedelta(minutes=timezone_offset)
                        ).date().isoformat()
                        summary = self.server.usage_store.summary(
                            days=None,
                            start_date=local_today,
                            end_date=local_today,
                            **summary_options,
                        )
                    else:
                        days = None if raw_days == "0" else int(raw_days)
                        summary = self.server.usage_store.summary(
                            days,
                            **summary_options,
                        )
            except ManagerError as error:
                self._error(HTTPStatus.BAD_REQUEST, str(error))
                return
            except Exception:
                self._error(
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    "读取用量统计时发生内部错误",
                )
                return
            self._send_json(HTTPStatus.OK, {"ok": True, "usage": summary})
            return
        if path == "/api/usage/conversation":
            try:
                query = parse_qs(urlsplit(self.path).query)
                raw_id = (query.get("id") or [""])[0]
                try:
                    record_id = int(raw_id)
                except ValueError:
                    raise ManagerError("调用记录编号无效")
                if record_id <= 0:
                    raise ManagerError("调用记录编号无效")
                conversation = self.server.usage_store.conversation(record_id)
                if conversation is None:
                    self._error(HTTPStatus.NOT_FOUND, "调用记录不存在或已被清空")
                    return
            except ManagerError as error:
                self._error(HTTPStatus.BAD_REQUEST, str(error))
                return
            except Exception:
                self._error(
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    "读取对话内容时发生内部错误",
                )
                return
            self._send_json(
                HTTPStatus.OK,
                {"ok": True, "conversation": conversation},
            )
            return
        self._error(HTTPStatus.NOT_FOUND, "页面不存在")

    def do_PUT(self) -> None:
        if not self._valid_mutation_request():
            self._error(HTTPStatus.FORBIDDEN, "请求来源或管理令牌无效")
            return
        path = urlsplit(self.path).path
        if path not in ("/api/state", "/api/settings"):
            self._error(HTTPStatus.NOT_FOUND, "接口不存在")
            return
        try:
            body = self._read_json_body()
            if path == "/api/settings":
                previous_settings = self.server.settings_store.load()
                try:
                    settings = self.server.settings_store.save(body)
                except ValueError as error:
                    raise ManagerError(str(error))
                manager = getattr(self.server, "auto_start_manager", None)
                if (
                    "auto_start" in body
                    and manager is not None
                    and manager.supported()
                ):
                    try:
                        manager.set_enabled(bool(settings["auto_start"]))
                    except OSError as error:
                        try:
                            self.server.settings_store.save(
                                previous_settings
                            )
                        except Exception:
                            pass
                        raise ManagerError(
                            f"设置开机自启动失败：{error}"
                        )
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "ok": True,
                        "settings": _settings_for_response(
                            self.server, settings
                        ),
                        "version": __version__,
                    },
                )
                return
            if not isinstance(body, dict) or "state" not in body:
                raise ManagerError("缺少 state 字段")
            with self.server.manager_lock:
                state = self.server.manager.save_state(body["state"])
            self._ok(state, "草稿已保存")
        except ManagerError as error:
            self._error(HTTPStatus.BAD_REQUEST, str(error))
        except Exception:
            self._error(HTTPStatus.INTERNAL_SERVER_ERROR, "保存配置时发生内部错误")

    def do_POST(self) -> None:
        if not self._valid_mutation_request():
            self._error(HTTPStatus.FORBIDDEN, "请求来源或管理令牌无效")
            return
        path = urlsplit(self.path).path
        if path not in (
            "/api/apply",
            "/api/restore",
            "/api/test-model",
            "/api/workbuddy/import",
            "/api/usage/clear",
            "/api/config/import",
            "/api/desktop/export",
            "/api/vpn/login",
            "/api/vpn/nodes/refresh",
            "/api/vpn/latency",
            "/api/vpn/connect",
            "/api/vpn/disconnect",
            "/api/vpn/logout",
            "/api/vpn/connections/close",
            "/api/vpn/connections/close-all",
            "/api/vpn/open-registration",
            "/api/vpn/settings",
            "/api/vpn/open-official-site",
        ):
            self._error(HTTPStatus.NOT_FOUND, "接口不存在")
            return
        # Requiring this header also prevents accidental cross-site form POSTs.
        content_type = self.headers.get("Content-Type", "")
        if content_type.split(";", 1)[0].strip().lower() != "application/json":
            self._error(HTTPStatus.BAD_REQUEST, "请求必须使用 application/json")
            return
        try:
            body = self._read_json_body(
                MAX_CONFIG_IMPORT_BYTES
                if path == "/api/config/import"
                else MAX_REQUEST_BYTES
            )
            if not isinstance(body, dict):
                raise ManagerError("请求体格式无效")
            if path == "/api/desktop/export":
                exporter = getattr(self.server, "native_exporter", None)
                if exporter is None:
                    self._error(
                        HTTPStatus.NOT_IMPLEMENTED,
                        "当前环境不支持系统保存对话框",
                    )
                    return
                with self.server.manager_lock:
                    config = self.server.manager.export_configuration()
                filename = (
                    "span-relay-config-"
                    + datetime.now().strftime("%Y%m%d-%H%M%S")
                    + ".json"
                )
                text = (
                    json.dumps(config, ensure_ascii=False, indent=2) + "\n"
                )
                result = exporter.save_model_config(filename, text)
                if result.get("cancelled") is True:
                    self._send_json(
                        HTTPStatus.OK,
                        {"ok": True, "saved": False, "cancelled": True},
                    )
                    return
                if result.get("saved") is True:
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "ok": True,
                            "saved": True,
                            "cancelled": False,
                            "filename": result.get("filename", filename),
                        },
                    )
                    return
                self._error(HTTPStatus.INTERNAL_SERVER_ERROR, "无法保存导出文件")
                return
            if path == "/api/vpn/login":
                try:
                    gateway = self.server.vpn_gateway.login(
                        body.get("email"), body.get("password")
                    )
                except VPNGatewayError as error:
                    self._error(HTTPStatus(error.status), str(error))
                    return
                except Exception:
                    self._error(
                        HTTPStatus.INTERNAL_SERVER_ERROR,
                        "登录蓝海加速时发生内部错误",
                    )
                    return
                self._send_json(
                    HTTPStatus.OK,
                    {"ok": True, "gateway": gateway},
                )
                return
            if path == "/api/vpn/nodes/refresh":
                try:
                    gateway = self.server.vpn_gateway.refresh_nodes()
                except VPNGatewayError as error:
                    self._error(HTTPStatus(error.status), str(error))
                    return
                except Exception:
                    self._error(
                        HTTPStatus.INTERNAL_SERVER_ERROR,
                        "更新蓝海加速节点时发生内部错误",
                    )
                    return
                self._send_json(
                    HTTPStatus.OK,
                    {"ok": True, "gateway": gateway},
                )
                return
            if path == "/api/vpn/connect":
                try:
                    gateway = self.server.vpn_gateway.connect(
                        body.get("node"),
                        body.get("mode", "rule"),
                        body.get("tun", True),
                    )
                except VPNGatewayError as error:
                    self._error(HTTPStatus(error.status), str(error))
                    return
                except Exception:
                    self._error(
                        HTTPStatus.INTERNAL_SERVER_ERROR,
                        "连接蓝海加速时发生内部错误",
                    )
                    return
                self._send_json(
                    HTTPStatus.OK,
                    {"ok": True, "gateway": gateway},
                )
                return
            if path == "/api/vpn/disconnect":
                try:
                    gateway = self.server.vpn_gateway.disconnect()
                except VPNGatewayError as error:
                    self._error(HTTPStatus(error.status), str(error))
                    return
                except Exception:
                    self._error(
                        HTTPStatus.INTERNAL_SERVER_ERROR,
                        "断开蓝海加速时发生内部错误",
                    )
                    return
                self._send_json(
                    HTTPStatus.OK,
                    {"ok": True, "gateway": gateway},
                )
                return
            if path in ("/api/vpn/latency", "/api/vpn/logout"):
                try:
                    if path == "/api/vpn/latency":
                        gateway = self.server.vpn_gateway.test_latency()
                    else:
                        gateway = self.server.vpn_gateway.logout()
                except VPNGatewayError as error:
                    self._error(HTTPStatus(error.status), str(error))
                    return
                except Exception:
                    self._error(
                        HTTPStatus.INTERNAL_SERVER_ERROR,
                        "执行蓝海加速操作时发生内部错误",
                    )
                    return
                self._send_json(
                    HTTPStatus.OK,
                    {"ok": True, "gateway": gateway},
                )
                return
            if path in (
                "/api/vpn/connections/close",
                "/api/vpn/connections/close-all",
            ):
                try:
                    if path == "/api/vpn/connections/close":
                        connections = (
                            self.server.vpn_gateway.close_connection(
                                body.get("id")
                            )
                        )
                    else:
                        connections = (
                            self.server.vpn_gateway.close_all_connections()
                        )
                except VPNGatewayError as error:
                    self._error(HTTPStatus(error.status), str(error))
                    return
                except Exception:
                    self._error(
                        HTTPStatus.INTERNAL_SERVER_ERROR,
                        "关闭蓝海加速连接时发生内部错误",
                    )
                    return
                self._send_json(
                    HTTPStatus.OK,
                    {"ok": True, "connections": connections},
                )
                return
            if path == "/api/vpn/open-registration":
                exporter = getattr(self.server, "native_exporter", None)
                opener = getattr(
                    exporter, "open_vpn_registration", None
                )
                if not callable(opener):
                    self._error(
                        HTTPStatus.NOT_IMPLEMENTED,
                        "请在 Span Relay 桌面应用内打开此页面",
                    )
                    return
                try:
                    result = opener()
                except Exception:
                    self._error(
                        HTTPStatus.INTERNAL_SERVER_ERROR,
                        "无法打开蓝海加速账号注册页面",
                    )
                    return
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "ok": True,
                        "opened": bool(
                            isinstance(result, dict)
                            and result.get("opened")
                        ),
                    },
                )
                return
            if path == "/api/vpn/settings":
                try:
                    vpn_settings = self.server.vpn_gateway.save_settings(
                        body.get("settings")
                    )
                except VPNGatewayError as error:
                    self._error(HTTPStatus(error.status), str(error))
                    return
                except Exception:
                    self._error(
                        HTTPStatus.INTERNAL_SERVER_ERROR,
                        "保存 VPN 设置时发生内部错误",
                    )
                    return
                self._send_json(
                    HTTPStatus.OK,
                    {"ok": True, "vpn_settings": vpn_settings},
                )
                return
            if path == "/api/vpn/open-official-site":
                threading.Timer(
                    0.2,
                    lambda: webbrowser.open(VPN_OFFICIAL_SITE_URL),
                ).start()
                self._send_json(
                    HTTPStatus.OK,
                    {"ok": True, "opened": True},
                )
                return
            if path == "/api/test-model":
                result = self.server.manager.test_model(
                    body.get("provider"),
                    body.get("model"),
                    body.get("request"),
                )
                try:
                    _record_model_test_usage(
                        self.server.usage_store,
                        body.get("provider") or {},
                        body.get("model") or {},
                        result,
                    )
                except Exception as error:
                    print(
                        "[Span Relay] 无法写入测试用量统计："
                        f"{error.__class__.__name__}: {error}",
                        flush=True,
                    )
                self._send_json(HTTPStatus.OK, {"ok": True, "verification": result})
                return
            if path == "/api/workbuddy/import":
                regions = body.get("regions")
                if regions is not None and not isinstance(regions, list):
                    raise ManagerError("regions 必须是数组")
                normalized = None
                if regions is not None:
                    normalized = []
                    for region in regions:
                        if region not in ("cn", "intl"):
                            raise ManagerError("regions 只支持 cn 或 intl")
                        if region not in normalized:
                            normalized.append(region)
                with self.server.manager_lock:
                    self.server.manager.import_workbuddy(normalized)
                    state = self.server.manager.load_state()
                self._ok(
                    state,
                    "WorkBuddy 模型已同步，请在模型列表开启模型并完成检测",
                )
                return
            if path == "/api/usage/clear":
                cleared = self.server.usage_store.clear()
                self._send_json(
                    HTTPStatus.OK,
                    {"ok": True, "cleared": cleared},
                )
                return
            if path == "/api/config/import":
                with self.server.manager_lock:
                    state = self.server.manager.import_configuration(
                        body.get("config")
                    )
                self._ok(
                    state,
                    "模型配置已导入，请在模型列表开启模型并完成检测",
                )
                return
            with self.server.manager_lock:
                if path == "/api/apply":
                    state = self.server.manager.apply()
                    restart_result = None
                    if body.get("restart_codex") is True:
                        restart_result = restart_codex_desktop()
                    self._ok(
                        state,
                        "已写入 Codex 配置"
                        + (
                            "，并已自动重启 Codex"
                            if restart_result
                            and restart_result.get("restarted")
                            else ""
                        ),
                        {"codex_restart": restart_result}
                        if restart_result is not None
                        else None,
                    )
                else:
                    state = self.server.manager.restore()
                    self._ok(state, "已恢复 ChatGPT 原生配置")
        except ManagerError as error:
            self._error(HTTPStatus.BAD_REQUEST, str(error))
        except Exception:
            self._error(HTTPStatus.INTERNAL_SERVER_ERROR, "执行配置操作时发生内部错误")


def create_server(
    manager: ModelManager,
    host: str = "127.0.0.1",
    port: int = 8765,
    usage_store: Optional[UsageStore] = None,
    settings_store: Optional[SettingsStore] = None,
    vpn_gateway: Optional[LanHaiGateway] = None,
) -> ManagerHTTPServer:
    return ManagerHTTPServer(
        (host, port),
        ManagerHandler,
        manager,
        usage_store,
        settings_store,
        vpn_gateway,
    )


def _make_server_with_fallback(
    manager: ModelManager,
    host: str,
    requested_port: int,
    usage_store: Optional[UsageStore] = None,
) -> ManagerHTTPServer:
    if requested_port == 0:
        return create_server(manager, host, 0, usage_store)
    last_error: Optional[OSError] = None
    for port in range(requested_port, requested_port + 20):
        try:
            return create_server(manager, host, port, usage_store)
        except OSError as error:
            if error.errno != errno.EADDRINUSE:
                raise
            last_error = error
    raise OSError(
        f"端口 {requested_port}-{requested_port + 19} 均已被占用"
    ) from last_error


def _make_relay_with_fallback(
    manager: ModelManager,
    host: str,
    requested_port: int,
    usage_store: Optional[UsageStore] = None,
) -> RelayServer:
    if requested_port == 0:
        return create_relay_server(manager, host, 0, usage_store)
    last_error: Optional[OSError] = None
    for port in range(requested_port, requested_port + 20):
        try:
            return create_relay_server(manager, host, port, usage_store)
        except OSError as error:
            if error.errno != errno.EADDRINUSE:
                raise
            last_error = error
    raise OSError(
        f"转发端口 {requested_port}-{requested_port + 19} 均已被占用"
    ) from last_error


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(
        description="启动 Span Relay 本地管理台与模型转发服务（仅监听本机回环地址）"
    )
    parser.add_argument("--port", type=int, default=8765, help="管理台端口，默认 8765")
    parser.add_argument(
        "--relay-port", type=int, default=8787, help="模型转发端口，默认 8787"
    )
    parser.add_argument(
        "--codex-home",
        type=Path,
        default=None,
        help="要管理的 CODEX_HOME，默认读取环境变量或 ~/.codex",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=None,
        help="Span Relay 状态和备份目录，默认沿用 ~/.config/codex-model-manager",
    )
    parser.add_argument("--no-open", action="store_true", help="不自动打开浏览器")
    parser.add_argument(
        "--health-check",
        action="store_true",
        help="只检测 Span Relay 本机转发端口，不调用任何上游模型",
    )
    parser.add_argument(
        "--relay-url",
        default=DEFAULT_RELAY_URL,
        help="配合 --health-check 使用的 Span Relay 地址",
    )
    args = parser.parse_args(argv)
    if (
        args.port < 0
        or args.port > 65535
        or args.relay_port < 0
        or args.relay_port > 65535
    ):
        parser.error("--port 和 --relay-port 必须在 0 到 65535 之间")
    if args.health_check:
        result = check_relay_health(args.relay_url)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result.get("healthy") else 1

    manager = ModelManager(codex_home=args.codex_home, data_dir=args.data_dir)
    usage_store = UsageStore(manager.data_dir / "usage.sqlite3")
    try:
        server = _make_server_with_fallback(
            manager, "127.0.0.1", args.port, usage_store
        )
        relay_server = _make_relay_with_fallback(
            manager, "127.0.0.1", args.relay_port, usage_store
        )
    except OSError as error:
        print(f"启动失败：{error}")
        return 1
    relay_port = relay_server.server_address[1]
    manager.set_relay_base_url(f"http://127.0.0.1:{relay_port}/v1")
    relay_thread = threading.Thread(
        target=relay_server.serve_forever,
        kwargs={"poll_interval": 0.2},
        name="span-relay-forwarder",
        daemon=True,
    )
    relay_thread.start()

    def sync_workbuddy_models() -> None:
        try:
            manager.sync_workbuddy_if_available()
        except Exception as error:
            print(
                "[Span Relay] WorkBuddy 自动同步失败："
                f"{error.__class__.__name__}: {error}"
            )

    threading.Thread(
        target=sync_workbuddy_models,
        name="span-relay-workbuddy-sync",
        daemon=True,
    ).start()

    port = server.server_address[1]
    url = f"http://127.0.0.1:{port}/"
    print("Span Relay 已启动")
    print(f"管理台：{url}")
    print(f"Codex 模型入口：{manager.relay_base_url}")
    print(f"Codex 配置：{manager.config_path}")
    print("按 Ctrl+C 停止。")
    if not args.no_open:
        threading.Timer(0.35, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        print("\n正在停止 Span Relay…")
    finally:
        relay_server.shutdown()
        relay_server.server_close()
        relay_thread.join(timeout=2)
        stop_workbuddy_bridge()
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
