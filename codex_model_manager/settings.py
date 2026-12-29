from __future__ import annotations

import json
import os
import tempfile
import threading
from pathlib import Path
from typing import Any, Dict


SUPPORTED_LANGUAGES = ("zh-CN", "zh-TW", "en", "ja")
DEFAULT_SETTINGS = {"language": "zh-CN", "auto_start": False}


class SettingsStore:
    def __init__(self, data_dir: Path) -> None:
        self.path = Path(data_dir) / "settings.json"
        self._lock = threading.RLock()

    def load(self) -> Dict[str, Any]:
        settings = dict(DEFAULT_SETTINGS)
        if self.path.is_file():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                language = raw.get("language") if isinstance(raw, dict) else None
                if language in SUPPORTED_LANGUAGES:
                    settings["language"] = language
                auto_start = (
                    raw.get("auto_start") if isinstance(raw, dict) else None
                )
                if isinstance(auto_start, bool):
                    settings["auto_start"] = auto_start
            except (OSError, ValueError, TypeError):
                pass
        return settings

    def save(self, raw: Any) -> Dict[str, Any]:
        if not isinstance(raw, dict):
            raise ValueError("系统设置格式无效")
        language = raw.get("language")
        if language not in SUPPORTED_LANGUAGES:
            raise ValueError("不支持的语言")
        current = self.load()
        auto_start = raw.get("auto_start", current.get("auto_start", False))
        if not isinstance(auto_start, bool):
            raise ValueError("开机自启动设置格式无效")
        settings = {"language": language, "auto_start": auto_start}
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            fd, temporary = tempfile.mkstemp(
                prefix=".settings.", dir=str(self.path.parent)
            )
            temporary_path = Path(temporary)
            try:
                os.fchmod(fd, 0o600)
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    json.dump(settings, handle, ensure_ascii=False, indent=2)
                    handle.write("\n")
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(str(temporary_path), str(self.path))
                os.chmod(str(self.path), 0o600)
            except Exception:
                try:
                    os.close(fd)
                except OSError:
                    pass
                try:
                    temporary_path.unlink()
                except OSError:
                    pass
                raise
        return settings
