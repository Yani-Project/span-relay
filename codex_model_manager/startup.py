from __future__ import annotations

import fcntl
import os
import plistlib
import sys
import tempfile
from pathlib import Path
from typing import Optional


AUTO_START_LABEL = "com.spanrelay.desktop.startup"
AUTO_START_PLIST_NAME = AUTO_START_LABEL + ".plist"


class SingleInstanceLock:
    """Process-lifetime advisory lock shared by every Span Relay app copy."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._descriptor: Optional[int] = None

    def acquire(self) -> bool:
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        descriptor = os.open(
            str(self.path), os.O_CREAT | os.O_RDWR, 0o600
        )
        try:
            fcntl.flock(
                descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB
            )
        except OSError:
            os.close(descriptor)
            return False
        try:
            os.ftruncate(descriptor, 0)
            os.write(descriptor, f"{os.getpid()}\n".encode("ascii"))
            os.fchmod(descriptor, 0o600)
        except OSError:
            pass
        self._descriptor = descriptor
        return True

    def release(self) -> None:
        if self._descriptor is None:
            return
        try:
            fcntl.flock(self._descriptor, fcntl.LOCK_UN)
        except OSError:
            pass
        try:
            os.close(self._descriptor)
        except OSError:
            pass
        self._descriptor = None


class AutoStartManager:
    """Manage the per-user macOS LaunchAgent used for login auto-start."""

    def __init__(
        self,
        executable: Optional[str] = None,
        plist_path: Optional[Path] = None,
        platform_name: Optional[str] = None,
    ) -> None:
        self.executable = (
            str(Path(executable).expanduser().resolve()) if executable else ""
        )
        self.plist_path = Path(
            plist_path
            or Path.home()
            / "Library"
            / "LaunchAgents"
            / AUTO_START_PLIST_NAME
        )
        self.platform_name = platform_name or sys.platform

    def supported(self) -> bool:
        return (
            self.platform_name == "darwin"
            and bool(self.executable)
            and Path(self.executable).is_file()
        )

    def is_enabled(self) -> bool:
        return self.plist_path.is_file()

    def set_enabled(self, enabled: bool) -> bool:
        if not enabled:
            try:
                self.plist_path.unlink()
            except FileNotFoundError:
                pass
            return False
        if not self.supported():
            raise OSError("当前环境不支持开机自启动")
        payload = {
            "Label": AUTO_START_LABEL,
            "ProgramArguments": [self.executable],
            "RunAtLoad": True,
            "KeepAlive": False,
            "ProcessType": "Interactive",
            "LimitLoadToSessionType": "Aqua",
        }
        data = plistlib.dumps(payload, fmt=plistlib.FMT_XML)
        parent = self.plist_path.parent
        parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        descriptor, temporary = tempfile.mkstemp(
            prefix=".span-relay-startup.", dir=str(parent)
        )
        temporary_path = Path(temporary)
        try:
            os.fchmod(descriptor, 0o644)
            with os.fdopen(descriptor, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(str(temporary_path), str(self.plist_path))
            os.chmod(str(self.plist_path), 0o644)
        except Exception:
            try:
                os.close(descriptor)
            except OSError:
                pass
            try:
                temporary_path.unlink()
            except OSError:
                pass
            raise
        return True
