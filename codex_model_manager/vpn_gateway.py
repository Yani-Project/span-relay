from __future__ import annotations

import http.client
import json
import os
import plistlib
import socket
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


DEFAULT_APP_PATH = Path("/Applications/蓝海加速.app")
DEFAULT_SOCKET_PATH = Path(
    "/var/run/com.sivro.mac.sf023af80.sock"
)
DEFAULT_HELPER_DIR = Path(
    "/Library/Application Support/Span Relay/VPN"
)
COMPATIBLE_VERSION = "1.6.5"
COMPATIBLE_BUNDLE_ID = "com.sivro.mac.sf023af80"


class VPNGatewayError(RuntimeError):
    """An error safe to show in the Span Relay management console."""

    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


class _UnixHTTPConnection(http.client.HTTPConnection):
    def __init__(self, socket_path: Path, timeout: float) -> None:
        super().__init__("localhost", timeout=timeout)
        self.socket_path = socket_path

    def connect(self) -> None:
        connection = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        connection.settimeout(self.timeout)
        try:
            connection.connect(str(self.socket_path))
        except OSError:
            connection.close()
            raise
        self.sock = connection


def _value(mapping: Dict[str, Any], *names: str) -> Any:
    for name in names:
        if name in mapping and mapping[name] is not None:
            return mapping[name]
    return None


def _text(mapping: Dict[str, Any], *names: str) -> str:
    value = _value(mapping, *names)
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    return ""


def _truthy(mapping: Dict[str, Any], *names: str) -> Optional[bool]:
    value = _value(mapping, *names)
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"true", "yes", "1", "on"}:
            return True
        if normalized in {"false", "no", "0", "off"}:
            return False
    return None


def _number(mapping: Dict[str, Any], *names: str) -> Optional[float]:
    value = _value(mapping, *names)
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError:
            return None
    return None


def _object(value: Any) -> Dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _find_items(raw: Any, keys: Tuple[str, ...]) -> List[Dict[str, Any]]:
    if isinstance(raw, list):
        return [item for item in raw if isinstance(item, dict)]
    mapping = _object(raw)
    for key in keys:
        value = mapping.get(key)
        if isinstance(value, list):
            result = []
            for item in value:
                if isinstance(item, dict):
                    result.append(item)
                elif isinstance(item, str) and item.strip():
                    result.append({"id": item.strip(), "name": item.strip()})
            return result
        if isinstance(value, dict):
            for nested_key in keys:
                nested = value.get(nested_key)
                if isinstance(nested, list):
                    return [
                        item for item in nested if isinstance(item, dict)
                    ]
            mapped = []
            for child_key, child in value.items():
                if isinstance(child, dict):
                    mapped.append({**child, "_map_key": str(child_key)})
            if mapped:
                return mapped
    return []


class LanHaiGateway:
    """Version-bounded adapter for the privately installed LanHai core.

    Credentials are sent only to LanHai's official Unix-socket service. This
    class deliberately keeps no credential or subscription state of its own.
    """

    def __init__(
        self,
        app_path: Path = DEFAULT_APP_PATH,
        socket_path: Optional[Path] = None,
        helper_dir: Optional[Path] = None,
    ) -> None:
        self.app_path = Path(app_path)
        configured_socket = os.environ.get(
            "SPAN_RELAY_LANHAI_SOCKET", ""
        ).strip()
        self.socket_path = (
            Path(socket_path)
            if socket_path is not None
            else Path(configured_socket)
            if configured_socket
            else DEFAULT_SOCKET_PATH
        )
        configured_helper = os.environ.get(
            "SPAN_RELAY_VPN_HELPER_DIR", ""
        ).strip()
        self.helper_dir = (
            Path(helper_dir)
            if helper_dir is not None
            else Path(configured_helper)
            if configured_helper
            else DEFAULT_HELPER_DIR
        )

    def _info(self) -> Dict[str, Any]:
        try:
            with (self.app_path / "Contents" / "Info.plist").open(
                "rb"
            ) as handle:
                return plistlib.load(handle)
        except (OSError, ValueError, plistlib.InvalidFileException):
            return {}

    def _installed(self) -> Tuple[bool, str, str]:
        helper_binary = self.helper_dir / "LanHaiJiaSu-core"
        if helper_binary.is_file():
            try:
                version = (self.helper_dir / "VERSION").read_text(
                    encoding="utf-8"
                ).strip()
            except OSError:
                version = ""
            return True, version or COMPATIBLE_VERSION, "bundled_helper"
        info = self._info()
        version = str(info.get("CFBundleShortVersionString") or "")
        bundle_id = str(info.get("CFBundleIdentifier") or "")
        installed = (
            self.app_path.is_dir()
            and bundle_id == COMPATIBLE_BUNDLE_ID
        )
        return installed, version, "external_app" if installed else ""

    def _running(self) -> bool:
        try:
            return self.socket_path.is_socket()
        except OSError:
            return False

    def runtime_info(self) -> Dict[str, Any]:
        installed, version, source = self._installed()
        compatible = installed and version == COMPATIBLE_VERSION
        return {
            "installed": installed,
            "compatible": compatible,
            "version": version,
            "source": source,
            "running": compatible and self._running(),
        }

    def _request(
        self,
        method: str,
        path: str,
        payload: Optional[Dict[str, Any]] = None,
        timeout: float = 15.0,
    ) -> Any:
        if not self._running():
            raise VPNGatewayError(
                "蓝海加速后台服务未运行，请先打开一次已安装的蓝海加速",
                503,
            )
        body = None
        headers = {
            "Accept": "application/json",
            "Connection": "close",
        }
        if payload is not None:
            body = json.dumps(
                payload, ensure_ascii=False, separators=(",", ":")
            ).encode("utf-8")
            headers["Content-Type"] = "application/json"
        connection = _UnixHTTPConnection(self.socket_path, timeout)
        try:
            connection.request(method, path, body=body, headers=headers)
            response = connection.getresponse()
            raw = response.read()
        except (OSError, http.client.HTTPException) as error:
            raise VPNGatewayError(
                "无法连接蓝海加速本机核心，请重新打开蓝海加速", 503
            ) from error
        finally:
            connection.close()

        parsed: Any = {}
        if raw:
            try:
                parsed = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, ValueError):
                parsed = {}
        if response.status >= 400:
            data = _object(parsed)
            message = _text(
                data, "message", "error", "msg", "detail", "reason"
            )
            if response.status in (401, 403):
                raise VPNGatewayError(
                    message or "蓝海加速登录状态已失效，请重新登录", 401
                )
            raise VPNGatewayError(
                message or f"蓝海加速核心拒绝了请求（HTTP {response.status}）",
                400 if response.status < 500 else 502,
            )
        return parsed

    @staticmethod
    def _public_connection(raw: Any) -> Dict[str, Any]:
        mapping = _object(raw)
        nested = _object(
            _value(mapping, "connection", "tunnel", "status", "data")
        )
        source = {**mapping, **nested}
        connected = _truthy(
            source,
            "connected",
            "is_connected",
            "active",
            "running",
        )
        state = _text(source, "state", "phase", "status").lower()
        if connected is None and state:
            connected = state in {
                "connected",
                "running",
                "started",
                "active",
            }
        explicit_connecting = _truthy(
            source, "connecting", "starting", "busy"
        )
        return {
            "connected": bool(connected),
            "node": _text(
                source, "node", "node_id", "selected_node", "selected"
            ),
            "node_name": _text(
                source, "node_name", "selected_name", "server_name"
            ),
            "auto_pick": _text(source, "auto_pick"),
            "mode": _text(source, "mode", "routing_mode"),
            "tun": bool(
                _truthy(source, "tun", "tun_mode", "system_tun") or False
            ),
            "state": state,
            "connecting": bool(
                explicit_connecting
                or state
                in {
                    "connecting",
                    "starting",
                    "stopping",
                    "reconnecting",
                }
            ),
        }

    @staticmethod
    def _public_account(raw: Any) -> Optional[Dict[str, Any]]:
        mapping = _object(raw)
        nested = _object(
            _value(mapping, "account", "user", "profile", "data")
        )
        source = {**mapping, **nested}
        email = _text(source, "email", "username", "user_name", "name")
        plan_value = _value(
            source,
            "plan",
            "plan_name",
            "plan_title",
            "package_name",
            "subscription_name",
        )
        if isinstance(plan_value, dict):
            plan = _text(
                plan_value,
                "name",
                "title",
                "plan_name",
                "package_name",
            )
        else:
            plan = _text(
                source,
                "plan",
                "plan_name",
                "plan_title",
                "package_name",
                "subscription_name",
            )
        expires = _text(
            source,
            "expires_at",
            "expire_at",
            "expiration",
            "expired_at",
            "expire_time",
        )
        if not email and not plan and not expires:
            return None
        plan_mapping = plan_value if isinstance(plan_value, dict) else {}
        reset_day = _number(
            {**source, **plan_mapping},
            "reset_day",
            "reset_days",
            "monthly_reset_day",
        )
        return {
            "email": email,
            "plan": plan,
            "expires_at": expires,
            "reset_day": int(reset_day)
            if reset_day is not None and reset_day >= 0
            else None,
        }

    @staticmethod
    def _public_nodes(raw: Any) -> List[Dict[str, Any]]:
        items = _find_items(raw, ("nodes", "items", "list", "data"))
        mapping = _object(raw)
        latency_map = _object(mapping.get("latency"))
        selected_id = _text(
            mapping, "selected", "selected_node", "current_node"
        )
        result: List[Dict[str, Any]] = []
        seen = set()
        for item in items:
            node_id = _text(
                item,
                "_map_key",
                "id",
                "node_id",
                "tag",
                "key",
                "name",
                "title",
                "label",
            )
            if not node_id or node_id in seen:
                continue
            seen.add(node_id)
            name = _text(
                item,
                "name",
                "title",
                "label",
                "display_name",
                "tag",
            ) or node_id
            region = _text(
                item,
                "region",
                "country",
                "group",
                "category",
                "area",
            )
            protocol = _text(
                item,
                "type",
                "protocol",
                "network",
                "transport",
            )
            latency = _value(
                item,
                "latency",
                "latency_ms",
                "delay",
                "delay_ms",
                "ping",
            )
            if latency is None:
                latency = latency_map.get(node_id)
            if latency is None:
                latency = latency_map.get(name)
            if not isinstance(latency, (int, float)) or isinstance(
                latency, bool
            ):
                latency = None
            result.append(
                {
                    "id": node_id,
                    "name": name,
                    "region": region,
                    "protocol": protocol,
                    "latency_ms": latency,
                    "selected": (
                        node_id == selected_id
                        if selected_id
                        else bool(
                            _truthy(
                                item,
                                "selected",
                                "active",
                                "current",
                                "checked",
                            )
                            or False
                        )
                    ),
                }
            )
        return result

    def snapshot(self) -> Dict[str, Any]:
        runtime = self.runtime_info()
        installed = runtime["installed"]
        compatible = runtime["compatible"]
        version = runtime["version"]
        source = runtime["source"]
        running = runtime["running"]
        result: Dict[str, Any] = {
            "compatibility": "personal",
            "compatible_version": COMPATIBLE_VERSION,
            "installed": installed,
            "compatible": compatible,
            "source": source,
            "version": version,
            "running": running,
            "authenticated": False,
            "account": None,
            "connection": {
                "connected": False,
                "connecting": False,
                "node": "",
                "node_name": "",
                "auto_pick": "",
                "mode": "",
                "tun": False,
                "state": "",
            },
            "traffic": {
                "upload": 0,
                "download": 0,
                "total": 0,
                "expires_at": 0,
                "reset_day": None,
            },
            "speed": {
                "upload": 0,
                "download": 0,
            },
            "latency_testing": False,
            "nodes_updating": False,
            "nodes": [],
            "message": "",
        }
        if not installed:
            result["message"] = (
                "此 Span Relay 包未包含 VPN 组件，请安装个人内置版"
            )
            return result
        if not compatible:
            result["message"] = (
                f"当前蓝海加速版本为 {version or '未知'}，个人兼容版只适配 1.6.5"
            )
            return result
        if not running:
            result["message"] = (
                "Span Relay 内置 VPN 核心尚未运行，请重启电脑或重新安装个人内置版"
                if source == "bundled_helper"
                else "蓝海加速 1.6.5 已安装，但后台核心尚未运行"
            )
            return result

        try:
            status_raw = self._request("GET", "/v1/status")
        except VPNGatewayError as error:
            result["message"] = str(error)
            return result
        status_mapping = _object(status_raw)
        logged_in = _truthy(status_mapping, "logged_in")
        nodes_raw: Any = {}
        try:
            nodes_raw = self._request("GET", "/v1/nodes")
            result["nodes"] = self._public_nodes(nodes_raw)
        except VPNGatewayError as error:
            if logged_in is True:
                result["message"] = str(error)
        nodes_mapping = _object(nodes_raw)
        result["latency_testing"] = bool(
            _truthy(nodes_mapping, "testing") or False
        )
        result["nodes_updating"] = bool(
            _truthy(nodes_mapping, "updating") or False
        )
        result["traffic"] = {
            "upload": int(_number(nodes_mapping, "upload") or 0),
            "download": int(_number(nodes_mapping, "download") or 0),
            "total": int(_number(nodes_mapping, "total") or 0),
            "expires_at": int(
                _number(nodes_mapping, "expire", "expires_at") or 0
            ),
            "reset_day": None,
        }
        try:
            speed_mapping = _object(
                self._request("GET", "/v1/traffic", timeout=5.0)
            )
        except VPNGatewayError:
            speed_mapping = {}
        result["speed"] = {
            "upload": max(0, int(_number(speed_mapping, "up", "upload") or 0)),
            "download": max(
                0, int(_number(speed_mapping, "down", "download") or 0)
            ),
        }
        result["connection"] = self._public_connection(
            {**nodes_mapping, **status_mapping}
        )
        if logged_in is False:
            result["message"] = "请登录蓝海加速账号"
            return result

        try:
            account_raw = self._request("GET", "/v1/account")
        except VPNGatewayError as error:
            if error.status in (401, 400):
                result["message"] = "请登录蓝海加速账号"
            else:
                result["message"] = str(error)
            return result
        account = self._public_account(account_raw)
        result["authenticated"] = (
            logged_in is True or account is not None
        )
        result["account"] = account
        if account and account.get("reset_day") is not None:
            result["traffic"]["reset_day"] = account["reset_day"]
        if not result["authenticated"]:
            result["message"] = "请登录蓝海加速账号"
            return result
        if not result["message"]:
            result["message"] = (
                "VPN 已连接，Span Relay 的上游流量将随系统进入蓝海加速"
                if result["connection"]["connected"]
                else "蓝海账号已登录，可以选择节点并连接"
            )
        return result

    def login(self, email: Any, password: Any) -> Dict[str, Any]:
        normalized_email = str(email or "").strip()
        normalized_password = str(password or "")
        if not normalized_email:
            raise VPNGatewayError("请输入蓝海加速账号邮箱")
        if len(normalized_email) > 254 or len(normalized_password) > 1024:
            raise VPNGatewayError("蓝海加速登录信息过长")
        if not normalized_password:
            raise VPNGatewayError("请输入蓝海加速账号密码")
        self._request(
            "POST",
            "/v1/login",
            {
                "email": normalized_email,
                "password": normalized_password,
            },
            timeout=25.0,
        )
        return self.snapshot()

    def refresh_nodes(self) -> Dict[str, Any]:
        self._request("POST", "/v1/nodes/update", {}, timeout=30.0)
        return self.snapshot()

    def test_latency(self) -> Dict[str, Any]:
        self._request(
            "POST", "/v1/latency?force=1", {}, timeout=60.0
        )
        return self.snapshot()

    def settings(self) -> Dict[str, Any]:
        keep = _object(
            self._request("GET", "/v1/keep-connected", timeout=15.0)
        )
        advanced = _object(
            self._request("GET", "/v1/advanced", timeout=15.0)
        )
        try:
            options = _object(
                self._request("GET", "/v1/rules/options", timeout=15.0)
            )
        except VPNGatewayError:
            options = {}
        return {
            "keep_connected": bool(keep.get("enabled")),
            "keep_connected_supported": bool(keep.get("supported")),
            "advanced": _object(advanced.get("settings")),
            "runtime": _object(advanced.get("runtime")),
            "nodes": list(advanced.get("nodes") or []),
            "exits": list(options.get("exits") or []),
            "devices": list(options.get("devices") or []),
            "rule_options": {
                "templates": list(options.get("templates") or []),
                "regions": list(options.get("regions") or []),
            },
        }

    def save_settings(self, payload: Any) -> Dict[str, Any]:
        if not isinstance(payload, dict):
            raise VPNGatewayError("VPN 设置格式无效")
        advanced_raw = _object(
            self._request("GET", "/v1/advanced", timeout=15.0)
        )
        advanced = dict(_object(advanced_raw.get("settings")))

        for name in ("lan_share", "chain_enabled"):
            if name in payload:
                if not isinstance(payload[name], bool):
                    raise VPNGatewayError("VPN 开关设置格式无效")
                advanced[name] = payload[name]
        if "lan_port" in payload:
            try:
                port = int(payload["lan_port"])
            except (TypeError, ValueError):
                raise VPNGatewayError("局域网共享端口无效")
            if port < 1024 or port > 65535:
                raise VPNGatewayError("局域网共享端口必须在 1024 到 65535 之间")
            advanced["lan_port"] = port
        for name in ("custom_rules", "chains"):
            if name in payload:
                if not isinstance(payload[name], list):
                    raise VPNGatewayError("路由规则和链式代理必须是 JSON 数组")
                advanced[name] = payload[name]

        self._request("POST", "/v1/advanced", advanced, timeout=30.0)
        keep_result = None
        if "keep_connected" in payload:
            if not isinstance(payload["keep_connected"], bool):
                raise VPNGatewayError("始终保持连接设置格式无效")
            keep_result = self._request(
                "POST",
                "/v1/keep-connected",
                {"enabled": payload["keep_connected"]},
                timeout=15.0,
            )
        result = self.settings()
        if isinstance(keep_result, dict):
            result["keep_connected"] = bool(keep_result.get("enabled"))
        return result

    def connections(self) -> List[Dict[str, Any]]:
        raw = self._request("GET", "/v1/connections", timeout=15.0)
        if not isinstance(raw, list):
            return []
        result: List[Dict[str, Any]] = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            if item.get("live") is False:
                continue
            connection_id = str(item.get("id") or "").strip()
            if not connection_id:
                continue
            result.append(
                {
                    "id": connection_id,
                    "host": _text(item, "host", "domain", "destination"),
                    "process": _text(item, "process", "app", "process_name"),
                    "protocol": _text(item, "protocol"),
                    "network": _text(item, "network"),
                    "route": _text(item, "route", "outbound", "node"),
                    "upload": max(0, int(_number(item, "up", "upload") or 0)),
                    "download": max(
                        0, int(_number(item, "down", "download") or 0)
                    ),
                    "created_at": int(
                        _number(item, "created_at", "since") or 0
                    ),
                    "live": bool(item.get("live") is True),
                }
            )
        result.sort(
            key=lambda item: (-item["created_at"], item["host"], item["id"])
        )
        return result

    def close_connection(self, connection_id: Any) -> List[Dict[str, Any]]:
        normalized = str(connection_id or "").strip()
        if (
            not normalized
            or len(normalized) > 128
            or any(
                not (character.isalnum() or character in "-_")
                for character in normalized
            )
        ):
            raise VPNGatewayError("连接活动编号无效")
        self._request(
            "POST",
            "/v1/connections/close",
            {"id": normalized},
            timeout=15.0,
        )
        return self.connections()

    def close_all_connections(self) -> List[Dict[str, Any]]:
        for connection in self.connections():
            try:
                self._request(
                    "POST",
                    "/v1/connections/close",
                    {"id": connection["id"]},
                    timeout=15.0,
                )
            except VPNGatewayError:
                continue
        return self.connections()

    def connect(
        self, node: Any, mode: Any = "rule", tun: Any = True
    ) -> Dict[str, Any]:
        node_id = str(node or "").strip()
        routing_mode = str(mode or "rule").strip().lower()
        if not node_id or len(node_id) > 512:
            raise VPNGatewayError("请选择蓝海加速节点")
        if routing_mode not in {"rule", "global"}:
            raise VPNGatewayError("蓝海加速路由模式只支持规则模式或全局模式")
        if not isinstance(tun, bool):
            raise VPNGatewayError("TUN 参数格式无效")
        self._request(
            "POST",
            "/v1/connect",
            {"node": node_id, "mode": routing_mode, "tun": tun},
            timeout=45.0,
        )
        return self.snapshot()

    def disconnect(self) -> Dict[str, Any]:
        self._request("POST", "/v1/disconnect", {}, timeout=30.0)
        return self.snapshot()

    def logout(self) -> Dict[str, Any]:
        self._request("POST", "/v1/logout", {}, timeout=15.0)
        return self.snapshot()
