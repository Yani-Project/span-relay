from __future__ import annotations

import json
import os
import plistlib
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, List, Optional


DESKTOP_BUNDLE_ID = "com.openai.codex"


def _read_bundle_info(app_path: Path) -> Dict[str, Any]:
    info_path = app_path / "Contents" / "Info.plist"
    try:
        with info_path.open("rb") as handle:
            return plistlib.load(handle)
    except (OSError, ValueError, TypeError):
        return {}


def _desktop_app_candidates() -> List[Path]:
    candidates: List[Path] = []
    override = os.environ.get("SPAN_RELAY_CODEX_APP")
    if override:
        candidates.append(Path(override).expanduser())
    candidates.extend(
        [
            Path("/Applications/ChatGPT.app"),
            Path("/Applications/Codex.app"),
            Path.home() / "Applications" / "ChatGPT.app",
            Path.home() / "Applications" / "Codex.app",
        ]
    )
    seen = set()
    unique = []
    for candidate in candidates:
        key = str(candidate)
        if key not in seen:
            seen.add(key)
            unique.append(candidate)
    return unique


def _is_desktop_running(app_path: str, executable: str) -> bool:
    try:
        from AppKit import NSRunningApplication

        if NSRunningApplication.runningApplicationsWithBundleIdentifier_(
            DESKTOP_BUNDLE_ID
        ):
            return True
    except Exception:
        pass
    marker = str(Path(app_path) / "Contents" / "MacOS" / executable)
    try:
        result = subprocess.run(
            ["pgrep", "-f", marker],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=1.5,
            check=False,
        )
        return result.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _command_version(command: str) -> str:
    try:
        result = subprocess.run(
            [command, "--version"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=2,
            check=False,
            text=True,
        )
        first_line = (result.stdout or "").strip().splitlines()
        return first_line[0][:120] if result.returncode == 0 and first_line else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def _workbuddy_auth_paths(region: str) -> List[Path]:
    filename = (
        "workbuddy-desktop.info"
        if region == "cn"
        else "workbuddy-desktop-ai.info"
    )
    tail = ["CodeBuddyExtension", "Data", "Public", "auth", filename]
    if os.name == "nt":
        bases = [
            Path(
                os.environ.get("LOCALAPPDATA")
                or str(Path.home() / "AppData" / "Local")
            ),
            Path(
                os.environ.get("APPDATA")
                or str(Path.home() / "AppData" / "Roaming")
            ),
        ]
    else:
        bases = [Path.home() / "Library" / "Application Support"]
    return [base.joinpath(*tail) for base in bases]


def _workbuddy_logged_in(paths: List[Path]) -> bool:
    for path in paths:
        try:
            raw = json.loads(
                path.read_text(encoding="utf-8").lstrip("\ufeff")
            )
        except (OSError, ValueError):
            continue
        if not isinstance(raw, dict):
            continue
        auth = raw.get("auth") if isinstance(raw.get("auth"), dict) else raw
        if not auth.get("accessToken"):
            continue
        expires = auth.get("expiresAt")
        if isinstance(expires, (int, float)) and expires > 0:
            expires_seconds = expires / 1000 if expires > 10**12 else expires
            if expires_seconds <= time.time():
                continue
        return True
    return False


def _is_workbuddy_running(binary: Path) -> bool:
    try:
        result = subprocess.run(
            ["pgrep", "-f", str(binary)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=1.5,
            check=False,
        )
        return result.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def detect_workbuddy_environment() -> Dict[str, Any]:
    from .workbuddy import (
        find_workbuddy_electron,
        workbuddy_client_version,
    )

    regions: List[Dict[str, Any]] = []
    for region, label in (("cn", "国内版"), ("intl", "国际版")):
        binary = find_workbuddy_electron(region)
        if binary is None:
            continue
        if os.name == "nt":
            app_path = binary.parent
        else:
            app_path = binary.parent.parent.parent
        logged_in = _workbuddy_logged_in(_workbuddy_auth_paths(region))
        regions.append(
            {
                "region": region,
                "name": label,
                "installed": True,
                "logged_in": logged_in,
                "path": str(app_path),
                "executable": str(binary),
                "version": workbuddy_client_version(region),
                "running": _is_workbuddy_running(binary),
            }
        )
    if not regions:
        return {
            "installed": False,
            "logged_in": False,
            "running": False,
            "name": "WorkBuddy",
            "path": "",
            "version": "",
            "regions": [],
        }
    first = regions[0]
    return {
        "installed": True,
        "logged_in": any(region["logged_in"] for region in regions),
        "running": any(region["running"] for region in regions),
        "name": "WorkBuddy",
        "path": first["path"],
        "version": first["version"],
        "regions": regions,
    }


def detect_vpn_environment() -> Dict[str, Any]:
    try:
        from .vpn_gateway import LanHaiGateway

        gateway = LanHaiGateway()
        return {
            "name": "蓝海加速 VPN 核心",
            **gateway.runtime_info(),
            "path": str(gateway.helper_dir),
        }
    except Exception:
        return {
            "name": "蓝海加速 VPN 核心",
            "installed": False,
            "compatible": False,
            "running": False,
            "version": "",
            "source": "",
            "path": "",
        }


def detect_codex_environment() -> Dict[str, Any]:
    desktop: Optional[Dict[str, Any]] = None
    for candidate in _desktop_app_candidates():
        if not candidate.is_dir():
            continue
        info = _read_bundle_info(candidate)
        bundle_id = str(info.get("CFBundleIdentifier") or "")
        name = str(info.get("CFBundleName") or candidate.stem)
        if candidate.name not in ("ChatGPT.app", "Codex.app") and bundle_id != DESKTOP_BUNDLE_ID:
            continue
        executable = str(info.get("CFBundleExecutable") or candidate.stem)
        desktop = {
            "installed": True,
            "name": name,
            "path": str(candidate),
            "bundle_id": bundle_id,
            "version": str(info.get("CFBundleShortVersionString") or ""),
            "running": _is_desktop_running(str(candidate), executable),
            "executable": executable,
        }
        if bundle_id == DESKTOP_BUNDLE_ID:
            break

    cli_path = shutil.which("codex")
    if not cli_path and desktop is not None:
        bundled = (
            Path(desktop["path"])
            / "Contents"
            / "Resources"
            / "codex-cli"
            / "CodexCLI.app"
            / "Contents"
            / "MacOS"
            / "codex"
        )
        if bundled.is_file():
            cli_path = str(bundled)
    cli = {
        "installed": bool(cli_path),
        "path": cli_path or "",
        "version": _command_version(cli_path) if cli_path else "",
    }
    installed = bool(desktop and desktop.get("installed")) or cli["installed"]
    try:
        workbuddy = detect_workbuddy_environment()
    except Exception:
        workbuddy = {
            "installed": False,
            "logged_in": False,
            "running": False,
            "name": "WorkBuddy",
            "path": "",
            "version": "",
            "regions": [],
        }
    vpn = detect_vpn_environment()
    return {
        "installed": installed,
        "desktop": desktop
        or {
            "installed": False,
            "name": "",
            "path": "",
            "bundle_id": "",
            "version": "",
            "running": False,
            "executable": "",
        },
        "cli": cli,
        "workbuddy": workbuddy,
        "vpn": vpn,
    }


def restart_codex_desktop(
    environment: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    environment = environment or detect_codex_environment()
    desktop = environment.get("desktop") or {}
    if not desktop.get("installed"):
        return {
            "restarted": False,
            "reason": "codex_not_installed",
            "message": "未检测到 Codex 桌面端，配置已保存，请手动重新打开 Codex",
        }
    bundle_id = str(desktop.get("bundle_id") or "")
    app_path = str(desktop.get("path") or "")
    try:
        from AppKit import NSRunningApplication, NSWorkspace
    except Exception:
        NSRunningApplication = None
        NSWorkspace = None

    running_apps = []
    if NSRunningApplication is not None and bundle_id:
        try:
            running_apps = list(
                NSRunningApplication.runningApplicationsWithBundleIdentifier_(
                    bundle_id
                )
            )
        except Exception:
            running_apps = []

    if not running_apps and not desktop.get("running"):
        try:
            if NSWorkspace is not None and app_path:
                launched = bool(
                    NSWorkspace.sharedWorkspace().launchApplication_(app_path)
                )
            else:
                subprocess.Popen(["open", "-a", app_path])
                launched = True
        except Exception as error:
            return {
                "restarted": False,
                "reason": "launch_failed",
                "message": f"配置已保存，但启动 Codex 失败：{error.__class__.__name__}",
            }
        return {
            "restarted": launched,
            "reason": "codex_started" if launched else "launch_failed",
            "message": "Codex 已启动" if launched else "启动 Codex 失败",
        }

    for app in running_apps:
        try:
            app.terminate()
        except Exception:
            pass
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        still_running = False
        if NSRunningApplication is not None and bundle_id:
            try:
                still_running = bool(
                    NSRunningApplication.runningApplicationsWithBundleIdentifier_(
                        bundle_id
                    )
                )
            except Exception:
                still_running = False
        if not still_running:
            break
        time.sleep(0.2)
    else:
        return {
            "restarted": False,
            "reason": "quit_timeout",
            "message": "配置已保存，但 Codex 未能及时退出；请手动重新打开 Codex",
        }

    try:
        if NSWorkspace is not None and app_path:
            launched = bool(
                NSWorkspace.sharedWorkspace().launchApplication_(app_path)
            )
        else:
            subprocess.Popen(["open", "-a", app_path])
            launched = True
    except Exception as error:
        return {
            "restarted": False,
            "reason": "launch_failed",
            "message": f"Codex 已退出，但自动启动失败：{error.__class__.__name__}",
        }
    return {
        "restarted": launched,
        "reason": "restarted" if launched else "launch_failed",
        "message": "Codex 已自动重启" if launched else "Codex 自动重启失败",
    }
