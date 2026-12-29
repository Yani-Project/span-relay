"""Native macOS application entry point for Span Relay."""

from __future__ import annotations

import html
import json
import sys
import threading
import time
from typing import Optional
from urllib import request as urlrequest

import webview

from codex_model_manager.core import ModelManager
from codex_model_manager.desktop_export import ExportFileService
from codex_model_manager.server import (
    _make_relay_with_fallback,
    _make_server_with_fallback,
)
from codex_model_manager.usage import UsageStore
from codex_model_manager.workbuddy import stop_workbuddy_bridge


DEFAULT_MANAGER_URL = "http://127.0.0.1:8765/"


class DesktopBridgeApi:
    """Small, explicit bridge for actions that need native macOS UI."""

    def __init__(self) -> None:
        self._exports = ExportFileService(self._choose_export_path)

    @staticmethod
    def _choose_export_path(filename: str):
        if not webview.windows:
            raise RuntimeError("no active window")
        try:
            return webview.windows[0].create_file_dialog(
                webview.FileDialog.SAVE,
                save_filename=filename,
                file_types=("JSON (*.json)",),
            )
        except Exception as error:
            print(
                "[Span Relay] 保存面板失败："
                f"{error.__class__.__name__}: {error}",
                flush=True,
            )
            raise

    def save_model_config(self, filename: str, content: str) -> dict:
        try:
            return self._exports.save_model_config(filename, content)
        except Exception as error:
            print(
                "[Span Relay] 原生导出失败："
                f"{error.__class__.__name__}: {error}",
                flush=True,
            )
            raise


def _existing_span_relay() -> Optional[str]:
    try:
        response = urlrequest.urlopen(
            DEFAULT_MANAGER_URL + "api/health", timeout=0.6
        )
        payload = json.loads(response.read(64 * 1024).decode("utf-8"))
        response.close()
        if (
            isinstance(payload, dict)
            and payload.get("ok") is True
            and payload.get("version")
            and str(payload.get("relay_base_url", "")).startswith(
                "http://127.0.0.1:"
            )
        ):
            return DEFAULT_MANAGER_URL
    except Exception:
        pass
    return None


class PackagedRuntime:
    def __init__(self, native_exporter: Optional[DesktopBridgeApi] = None) -> None:
        self.manager = ModelManager()
        self.usage_store = UsageStore(
            self.manager.data_dir / "usage.sqlite3"
        )
        self.server = _make_server_with_fallback(
            self.manager, "127.0.0.1", 8765, self.usage_store
        )
        self.server.native_exporter = native_exporter
        try:
            self.relay_server = _make_relay_with_fallback(
                self.manager, "127.0.0.1", 8787, self.usage_store
            )
        except Exception:
            self.server.server_close()
            raise
        relay_port = self.relay_server.server_address[1]
        self.manager.set_relay_base_url(
            f"http://127.0.0.1:{relay_port}/v1"
        )
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/"
        self._threads = []

    def start(self) -> None:
        relay_thread = threading.Thread(
            target=self.relay_server.serve_forever,
            kwargs={"poll_interval": 0.2},
            name="span-relay-forwarder",
            daemon=True,
        )
        manager_thread = threading.Thread(
            target=self.server.serve_forever,
            kwargs={"poll_interval": 0.25},
            name="span-relay-manager",
            daemon=True,
        )

        def sync_workbuddy_models() -> None:
            try:
                self.manager.sync_workbuddy_if_available()
            except Exception as error:
                print(
                    "[Span Relay] WorkBuddy 自动同步失败："
                    f"{error.__class__.__name__}: {error}"
                )

        sync_thread = threading.Thread(
            target=sync_workbuddy_models,
            name="span-relay-workbuddy-sync",
            daemon=True,
        )
        relay_thread.start()
        manager_thread.start()
        sync_thread.start()
        self._threads = [manager_thread, relay_thread, sync_thread]
        for _ in range(40):
            try:
                response = urlrequest.urlopen(
                    self.url + "api/health", timeout=0.3
                )
                if response.status == 200:
                    response.close()
                    return
            except Exception:
                time.sleep(0.05)

    def stop(self) -> None:
        for server in (self.server, self.relay_server):
            try:
                server.shutdown()
            except Exception:
                pass
            try:
                server.server_close()
            except Exception:
                pass
        for thread in self._threads:
            thread.join(timeout=1.5)
        stop_workbuddy_bridge()


def _show_error(message: str) -> None:
    safe_message = html.escape(message)
    webview.create_window(
        "Span Relay",
        html=(
            "<!doctype html><meta charset='utf-8'>"
            "<style>body{font:14px -apple-system;padding:36px;color:#202020}"
            "h1{font-size:20px}p{line-height:1.6;color:#666}</style>"
            "<h1>Span Relay 启动失败</h1>"
            f"<p>{safe_message}</p>"
        ),
        width=560,
        height=320,
    )
    webview.start(gui="cocoa")


def main() -> int:
    existing_url = _existing_span_relay()
    runtime: Optional[PackagedRuntime] = None
    native_exporter = DesktopBridgeApi()
    if existing_url:
        url = existing_url
    else:
        try:
            runtime = PackagedRuntime(native_exporter)
            runtime.start()
            url = runtime.url
        except Exception as error:
            _show_error(f"{error.__class__.__name__}: {error}")
            return 1

    webview.create_window(
        "Span Relay",
        url,
        width=1280,
        height=860,
        min_size=(920, 620),
        background_color="#ffffff",
    )
    try:
        webview.start(gui="cocoa")
    finally:
        if runtime is not None:
            runtime.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
