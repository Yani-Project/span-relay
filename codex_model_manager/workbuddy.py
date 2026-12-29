from __future__ import annotations

import json
import os
import secrets
import shutil
import socket
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


WORKBUDDY_PROVIDER_ID = "workbuddy"
WORKBUDDY_PROVIDER_NAME = "WorkBuddy"
DEFAULT_BRIDGE_PORT = 51124

_REGION_APPS = {
    "cn": "/Applications/WorkBuddy.app",
    "intl": "/Applications/WorkBuddy AI.app",
}
_REGION_LABELS = {
    "cn": "国内版",
    "intl": "国际版",
}
_REGION_PREFIXES = {
    "cn": "workbuddy-cn",
    "intl": "workbuddy-intl",
}


def _bridge_port() -> int:
    raw = os.environ.get("SPAN_RELAY_WORKBUDDY_PORT") or str(
        DEFAULT_BRIDGE_PORT
    )
    try:
        port = int(raw)
    except ValueError:
        port = DEFAULT_BRIDGE_PORT
    if not 1 <= port <= 65535:
        port = DEFAULT_BRIDGE_PORT
    return port


def find_workbuddy_electron(region: str) -> Optional[Path]:
    app = _REGION_APPS.get(region)
    if not app:
        return None
    if os.name == "nt":
        local = Path(
            os.environ.get("LOCALAPPDATA")
            or str(Path.home() / "AppData" / "Local")
        )
        if region == "cn":
            binary = local / "Programs" / "WorkBuddy" / "workbuddy.exe"
        else:
            binary = (
                local / "Programs" / "WorkBuddy AI" / "workbuddyai.exe"
            )
        return binary if binary.is_file() else None
    binary = Path(app) / "Contents" / "MacOS" / "Electron"
    return binary if binary.is_file() else None


def available_workbuddy_regions() -> List[str]:
    return [
        region
        for region in ("cn", "intl")
        if find_workbuddy_electron(region) is not None
    ]


def workbuddy_client_version(region: str) -> str:
    if os.name != "nt":
        app = _REGION_APPS.get(region)
        if app:
            plist = Path(app) / "Contents" / "Info.plist"
            if plist.is_file():
                try:
                    output = subprocess.run(
                        [
                            "/usr/libexec/PlistBuddy",
                            "-c",
                            "Print :CFBundleShortVersionString",
                            str(plist),
                        ],
                        check=False,
                        capture_output=True,
                        text=True,
                        timeout=5,
                    )
                    version = output.stdout.strip()
                    if version:
                        return version
                except (OSError, subprocess.SubprocessError):
                    pass
    return ""


def _node_runtime() -> Tuple[List[str], Dict[str, str]]:
    node = shutil.which("node")
    if node:
        return [node], {}
    electron = find_workbuddy_electron("cn")
    if electron:
        return [str(electron)], {"ELECTRON_RUN_AS_NODE": "1"}
    raise RuntimeError(
        "没有找到 Node.js，也没有找到 WorkBuddy 客户端，无法启动 WorkBuddy 桥接器"
    )


class WorkBuddyBridge:
    def __init__(
        self,
        data_dir: Path,
        token: str,
        regions: List[str],
        port: Optional[int] = None,
    ) -> None:
        self.data_dir = Path(data_dir)
        self.token = token
        self.regions = list(regions)
        self.port = int(port or _bridge_port())
        self.process: Optional[subprocess.Popen] = None
        self.log_path = self.data_dir / "workbuddy-bridge.log"
        self.bridge_dir = Path(__file__).resolve().parent / "workbuddy_bridge"

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}/responses"

    def _health_url(self) -> str:
        return f"http://127.0.0.1:{self.port}/healthz"

    def healthy(self) -> bool:
        if self.process is not None and self.process.poll() is not None:
            return False
        try:
            request = urllib.request.Request(
                self._health_url(), method="GET"
            )
            with urllib.request.urlopen(request, timeout=0.5) as response:
                return response.status == 200
        except (OSError, urllib.error.URLError):
            return False

    def authorized(self) -> bool:
        try:
            request = urllib.request.Request(
                f"http://127.0.0.1:{self.port}/auth-check",
                headers={"Authorization": "Bearer " + self.token},
                method="GET",
            )
            with urllib.request.urlopen(request, timeout=0.5) as response:
                return response.status == 200
        except (OSError, urllib.error.URLError):
            return False

    @staticmethod
    def _free_port() -> int:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind(("127.0.0.1", 0))
            return int(sock.getsockname()[1])

    def start(self) -> "WorkBuddyBridge":
        if self.healthy():
            if self.authorized():
                return self
            if self.process is not None:
                self.stop()
            self.port = self._free_port()
        else:
            try:
                with socket.socket(
                    socket.AF_INET, socket.SOCK_STREAM
                ) as probe:
                    probe.bind(("127.0.0.1", self.port))
            except OSError:
                self.port = self._free_port()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        runtime, runtime_env = _node_runtime()
        bridge_script = self.bridge_dir / "bridge.mjs"
        if not bridge_script.is_file():
            raise RuntimeError("WorkBuddy 桥接器脚本缺失，请重新安装 Span Relay")
        env = dict(os.environ)
        env.update(runtime_env)
        env["WB_TOKEN"] = self.token
        env["WB_REGIONS"] = ",".join(self.regions)
        env["WB_PORT"] = str(self.port)
        cn = find_workbuddy_electron("cn")
        intl = find_workbuddy_electron("intl")
        if cn:
            env["WB_ELECTRON_CN"] = str(cn)
        if intl:
            env["WB_ELECTRON_INTL"] = str(intl)
        cn_version = workbuddy_client_version("cn")
        intl_version = workbuddy_client_version("intl")
        if cn_version:
            env["WB_CLIENT_VERSION_CN"] = cn_version
        if intl_version:
            env["WB_CLIENT_VERSION_INTL"] = intl_version
        with open(self.log_path, "a", encoding="utf-8") as log:
            log.write(
                f"\n[{time.strftime('%Y-%m-%dT%H:%M:%S%z')}] "
                f"starting bridge port={self.port} regions={self.regions}\n"
            )
            self.process = subprocess.Popen(
                runtime + [str(bridge_script)],
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                start_new_session=True,
            )
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                break
            if self.healthy():
                return self
            time.sleep(0.1)
        self.stop()
        try:
            tail = self.log_path.read_text(
                encoding="utf-8", errors="replace"
            ).strip().splitlines()[-10:]
        except OSError:
            tail = []
        raise RuntimeError(
            "WorkBuddy 桥接器启动失败："
            + ("；".join(tail) if tail else "无日志输出")
        )

    def stop(self) -> None:
        if self.process is None:
            if self.healthy() and self.authorized():
                try:
                    request = urllib.request.Request(
                        f"http://127.0.0.1:{self.port}/shutdown",
                        data=b"{}",
                        headers={
                            "Authorization": "Bearer " + self.token,
                            "Content-Type": "application/json",
                        },
                        method="POST",
                    )
                    urllib.request.urlopen(request, timeout=1)
                except (OSError, urllib.error.URLError):
                    pass
            return
        if self.process.poll() is None:
            try:
                request = urllib.request.Request(
                    f"http://127.0.0.1:{self.port}/shutdown",
                    data=b"{}",
                    headers={
                        "Authorization": "Bearer " + self.token,
                        "Content-Type": "application/json",
                    },
                    method="POST",
                )
                urllib.request.urlopen(request, timeout=1)
            except (OSError, urllib.error.URLError):
                pass
            try:
                self.process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.process.terminate()
                try:
                    self.process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    self.process.kill()
        self.process = None

    def request_json(
        self, path: str, timeout: float = 20.0
    ) -> Any:
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}",
            headers={"Authorization": "Bearer " + self.token},
            method="GET",
        )
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))


_bridge: Optional[WorkBuddyBridge] = None


def ensure_workbuddy_bridge(
    data_dir: Path,
    token: str,
    regions: List[str],
    port: Optional[int] = None,
) -> WorkBuddyBridge:
    global _bridge
    if _bridge is not None and (
        _bridge.token != token or _bridge.regions != list(regions)
    ):
        _bridge.stop()
        _bridge = None
    if _bridge is None:
        _bridge = WorkBuddyBridge(
            data_dir, token, list(regions), port
        )
    return _bridge.start()


def stop_workbuddy_bridge() -> None:
    global _bridge
    if _bridge is not None:
        _bridge.stop()
        _bridge = None


def bridge_model_rows(
    bridge: WorkBuddyBridge, region: str
) -> List[Dict[str, Any]]:
    payload = bridge.request_json(f"/models?region={region}")
    rows = payload.get("models")
    if not isinstance(rows, list):
        return []
    return [row for row in rows if isinstance(row, dict)]


def build_workbuddy_provider(
    bridge: WorkBuddyBridge, token: str, regions: List[str]
) -> Dict[str, Any]:
    models: List[Dict[str, Any]] = []
    seen_display_names: set = set()
    failures: List[str] = []
    for region in regions:
        prefix = _REGION_PREFIXES.get(region)
        label = _REGION_LABELS.get(region, region)
        if not prefix:
            continue
        try:
            rows = bridge_model_rows(bridge, region)
        except Exception as error:
            failures.append(f"{label}: {error}")
            continue
        for row in rows:
            model_id = str(row.get("id") or "").strip()
            if not model_id:
                continue
            name = str(row.get("name") or model_id).strip() or model_id
            context_window = row.get("contextWindow")
            if not isinstance(context_window, int):
                context_window = row.get("maxInputTokens")
            if not isinstance(context_window, int):
                context_window = 128000
            supports_images = row.get("supportsImages") is True
            display_name = f"{label} · {name}"
            if display_name in seen_display_names:
                display_name = f"{display_name} ({model_id})"
            seen_display_names.add(display_name)
            models.append(
                {
                    "id": f"{prefix}/{model_id}",
                    "display_name": display_name,
                    "context_window": max(4096, int(context_window)),
                    "modality": "text_image" if supports_images else "text",
                    "enabled": True,
                    "token_quota": None,
                }
            )
    if not models:
        detail = "；".join(failures)
        raise RuntimeError(
            "没有读取到 WorkBuddy 模型，请确认已在官方 WorkBuddy 客户端登录"
            + (f"（{detail}）" if detail else "")
        )
    return {
        "id": WORKBUDDY_PROVIDER_ID,
        "name": WORKBUDDY_PROVIDER_NAME,
        "kind": "workbuddy",
        "base_url": bridge.base_url,
        "api_key": token,
        "models": models,
    }


def new_bridge_token() -> str:
    return secrets.token_urlsafe(32)
