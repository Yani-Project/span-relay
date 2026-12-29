"""Native-desktop export support with no GUI framework dependency."""

from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path
from typing import Any, Callable, Optional, Sequence, Union


MAX_EXPORT_BYTES = 64 * 1024 * 1024
DEFAULT_EXPORT_FILENAME = "span-relay-config.json"
Chooser = Callable[[str], Optional[Union[str, Sequence[str]]]]


def safe_export_filename(filename: Any) -> str:
    leaf = Path(str(filename or "")).name.strip()
    base = leaf[:-5] if leaf.lower().endswith(".json") else leaf
    base = re.sub(r"[^A-Za-z0-9._-]+", "-", base).strip(".-")
    if not base or base.lower() == "json":
        base = DEFAULT_EXPORT_FILENAME[:-5]
    base = base[:115].rstrip(".-") or DEFAULT_EXPORT_FILENAME[:-5]
    return base + ".json"


def _write_private_export(path: Path, data: bytes) -> None:
    """Atomically replace a chosen export path with a mode-0600 file."""
    parent = path.parent
    fd, temporary = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=str(parent)
    )
    temporary_path = Path(temporary)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(str(temporary_path), str(path))
        os.chmod(str(path), 0o600)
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


class ExportFileService:
    """Ask the desktop host for a destination and write the exported JSON."""

    def __init__(self, choose_path: Chooser) -> None:
        self._choose_path = choose_path

    def save_model_config(self, filename: Any, content: Any) -> dict:
        if not isinstance(content, str):
            return {"saved": False, "error": "invalid_content"}
        data = content.encode("utf-8")
        if len(data) > MAX_EXPORT_BYTES:
            return {"saved": False, "error": "content_too_large"}
        suggested = safe_export_filename(filename)
        try:
            selected = self._choose_path(suggested)
        except Exception:
            return {"saved": False, "error": "dialog_failed"}
        if not selected:
            return {"saved": False, "cancelled": True}
        if isinstance(selected, (list, tuple)):
            if not selected:
                return {"saved": False, "cancelled": True}
            selected = selected[0]
        try:
            destination = Path(str(selected)).expanduser()
        except (TypeError, ValueError):
            return {"saved": False, "error": "invalid_destination"}
        if not destination.is_absolute():
            return {"saved": False, "error": "invalid_destination"}
        try:
            _write_private_export(destination, data)
        except OSError:
            return {"saved": False, "error": "write_failed"}
        return {"saved": True, "filename": destination.name}
