"""Native macOS application entry point for Span Relay."""

from __future__ import annotations

import html
import json
import os
import sys
import threading
import time
from pathlib import Path
from typing import Optional
from urllib import request as urlrequest

import AppKit
import Foundation
import objc
import webview
from PyObjCTools import AppHelper

from codex_model_manager.core import ModelManager
from codex_model_manager.desktop_export import ExportFileService
from codex_model_manager.server import (
    _make_relay_with_fallback,
    _make_server_with_fallback,
)
from codex_model_manager.settings import SettingsStore
from codex_model_manager.startup import AutoStartManager, SingleInstanceLock
from codex_model_manager.usage import UsageStore
from codex_model_manager.workbuddy import stop_workbuddy_bridge


DEFAULT_MANAGER_URL = "http://127.0.0.1:8765/"
APP_BUNDLE_ID = "com.spanrelay.desktop"
ACTIVATE_NOTIFICATION = "com.spanrelay.desktop.activate"


def _app_data_dir() -> Path:
    override = os.environ.get("SPAN_RELAY_HOME") or os.environ.get(
        "CODEX_MODEL_MANAGER_HOME"
    )
    if override:
        return Path(override).expanduser()
    return Path.home() / ".config" / "codex-model-manager"


def _activate_existing_instance() -> None:
    try:
        center = Foundation.NSDistributedNotificationCenter.defaultCenter()
        for _ in range(3):
            center.postNotificationName_object_(
                ACTIVATE_NOTIFICATION, None
            )
            time.sleep(0.08)
    except Exception:
        pass


def _terminate_other_instances() -> None:
    current_pid = os.getpid()
    try:
        running = (
            AppKit.NSRunningApplication
            .runningApplicationsWithBundleIdentifier_(APP_BUNDLE_ID)
        )
        others = [
            app
            for app in running
            if app.processIdentifier() != current_pid
        ]
        for app in others:
            app.terminate()
        for _ in range(20):
            if all(bool(app.isTerminated()) for app in others):
                break
            time.sleep(0.05)
    except Exception:
        pass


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
        self.server.auto_start_manager = AutoStartManager(
            executable=sys.executable if getattr(sys, "frozen", False) else None
        )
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


def _compact_token_count(value: int) -> str:
    number = max(0, int(value))
    if number >= 1_000_000_000:
        return f"{number / 1_000_000_000:.1f}B"
    if number >= 1_000_000:
        return f"{number / 1_000_000:.1f}M"
    if number >= 10_000:
        return f"{number / 1_000:.1f}K"
    return f"{number:,}"


def _status_strings(language: str) -> dict:
    catalogs = {
        "zh-TW": {
            "title": "今日 {requests} 次 · {tokens} Tokens",
            "summary": "今日模型呼叫：{requests} 次",
            "tokens": "今日 Tokens 消耗：{tokens}",
            "tooltip": "Span Relay 今日模型呼叫 {requests} 次，消耗 {tokens} Tokens",
            "open": "開啟 Span Relay",
            "quit": "結束 Span Relay",
        },
        "en": {
            "title": "Today {requests} calls · {tokens} Tokens",
            "summary": "Today's model calls: {requests}",
            "tokens": "Today's Tokens usage: {tokens}",
            "tooltip": "Span Relay today: {requests} model calls, {tokens} Tokens",
            "open": "Open Span Relay",
            "quit": "Quit Span Relay",
        },
        "ja": {
            "title": "本日 {requests} 回 · {tokens} Tokens",
            "summary": "本日のモデル呼び出し：{requests} 回",
            "tokens": "本日の Tokens 消費：{tokens}",
            "tooltip": "Span Relay 本日：{requests} 回の呼び出し、{tokens} Tokens",
            "open": "Span Relay を開く",
            "quit": "Span Relay を終了",
        },
        "zh-CN": {
            "title": "今日 {requests} 次 · {tokens} Tokens",
            "summary": "今日模型调用：{requests} 次",
            "tokens": "今日 Tokens 消耗：{tokens}",
            "tooltip": "Span Relay 今日模型调用 {requests} 次，消耗 {tokens} Tokens",
            "open": "打开 Span Relay",
            "quit": "退出 Span Relay",
        },
    }
    return catalogs.get(language, catalogs["zh-CN"])


class MacStatusController(AppKit.NSObject):
    """Menu bar usage summary and background window lifecycle."""

    def initWithWindow_usageStore_settingsStore_(
        self, window, usage_store, settings_store
    ):
        self = objc.super(MacStatusController, self).init()
        if self is None:
            return None
        self._window = window
        self._usage_store = usage_store
        self._settings_store = settings_store
        self._status_item = None
        self._menu = None
        self._button = None
        self._summary_item = None
        self._token_item = None
        self._open_item = None
        self._quit_item = None
        self._app_delegate = None
        self.quitting = False
        self._activation_observer = False
        return self

    def register_activation_observer(self) -> None:
        if self._activation_observer:
            return
        try:
            center = Foundation.NSDistributedNotificationCenter.defaultCenter()
            center.addObserver_selector_name_object_(
                self,
                "handleActivateNotification:",
                ACTIVATE_NOTIFICATION,
                None,
            )
            self._activation_observer = True
        except Exception as error:
            print(
                "[Span Relay] 无法注册单实例唤醒通知："
                f"{error.__class__.__name__}: {error}",
                flush=True,
            )

    def install(self) -> None:
        try:
            self._install_app_delegate()
            self._install_status_item()
            self._refresh_status()
            self._schedule_refresh()
        except Exception as error:
            print(
                "[Span Relay] macOS 状态栏初始化失败："
                f"{error.__class__.__name__}: {error}",
                flush=True,
            )

    def _install_app_delegate(self) -> None:
        controller = self

        class RelayAppDelegate(AppKit.NSObject):
            def applicationShouldTerminate_(self, app):
                controller.quitting = True
                return Foundation.YES

            def applicationSupportsSecureRestorableState_(self, app):
                return Foundation.YES

            def applicationShouldHandleReopen_hasVisibleWindows_(
                self, app, has_visible_windows
            ):
                controller.show_main_window()
                return Foundation.YES

        delegate = RelayAppDelegate.alloc().init()
        self._app_delegate = delegate
        AppKit.NSApplication.sharedApplication().setDelegate_(delegate)

    def _install_status_item(self) -> None:
        status_item = (
            AppKit.NSStatusBar.systemStatusBar()
            .statusItemWithLength_(AppKit.NSVariableStatusItemLength)
        )
        button = status_item.button()
        image = None
        for symbol_name in (
            "sparkles",
            "wand.and.stars",
            "chart.bar.fill",
        ):
            image = (
                AppKit.NSImage
                .imageWithSystemSymbolName_accessibilityDescription_(
                    symbol_name, "Span Relay"
                )
            )
            if image is not None:
                break
        if image is not None:
            image.setSize_(Foundation.NSMakeSize(16.0, 16.0))
            image.setTemplate_(True)
            button.setImage_(image)
            button.setImagePosition_(AppKit.NSImageLeading)
        button.setFont_(AppKit.NSFont.menuBarFontOfSize_(0))

        menu = AppKit.NSMenu.alloc().init()
        menu.setAutoenablesItems_(False)
        summary_item = AppKit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            "今日模型调用：0 次", None, ""
        )
        summary_item.setEnabled_(False)
        menu.addItem_(summary_item)
        token_item = AppKit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            "今日 Token 消耗：0", None, ""
        )
        token_item.setEnabled_(False)
        menu.addItem_(token_item)
        menu.addItem_(AppKit.NSMenuItem.separatorItem())
        open_item = AppKit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            "打开 Span Relay", "openMainWindow:", ""
        )
        open_item.setTarget_(self)
        open_item.setEnabled_(True)
        menu.addItem_(open_item)
        quit_item = AppKit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            "退出 Span Relay", "quitApplication:", ""
        )
        quit_item.setTarget_(self)
        quit_item.setEnabled_(True)
        menu.addItem_(quit_item)
        status_item.setMenu_(menu)
        self._status_item = status_item
        self._menu = menu
        self._button = button
        self._summary_item = summary_item
        self._token_item = token_item
        self._open_item = open_item
        self._quit_item = quit_item

    def _schedule_refresh(self) -> None:
        if self.quitting:
            return

        def refresh() -> None:
            self._refresh_status()
            self._schedule_refresh()

        AppHelper.callLater(2.0, refresh)

    def _refresh_status(self) -> None:
        if self._button is None:
            return
        try:
            totals = self._usage_store.today_totals()
            settings = self._settings_store.load()
        except Exception:
            return
        requests = int(totals.get("requests") or 0)
        tokens = int(totals.get("total_tokens") or 0)
        strings = _status_strings(str(settings.get("language") or "zh-CN"))
        requests_text = f"{requests:,}"
        compact_tokens = _compact_token_count(tokens)
        exact_tokens = f"{tokens:,}"
        values = {
            "requests": requests_text,
            "tokens": compact_tokens,
            "exact_tokens": exact_tokens,
        }
        self._button.setTitle_(
            " " + strings["title"].format(**values)
        )
        self._button.setToolTip_(
            strings["tooltip"].format(
                requests=requests_text, tokens=exact_tokens
            )
        )
        self._summary_item.setTitle_(
            strings["summary"].format(requests=requests_text)
        )
        self._token_item.setTitle_(
            strings["tokens"].format(tokens=exact_tokens)
        )
        self._open_item.setTitle_(strings["open"])
        self._quit_item.setTitle_(strings["quit"])

    def show_main_window(self) -> None:
        native = getattr(self._window, "native", None)
        if native is None:
            return
        native.makeKeyAndOrderFront_(None)
        AppKit.NSRunningApplication.currentApplication().activateWithOptions_(
            AppKit.NSApplicationActivateIgnoringOtherApps
        )

    def should_hide_on_close(self) -> bool:
        if self.quitting:
            return True
        native = getattr(self._window, "native", None)
        if native is not None:
            native.orderOut_(None)
        return False

    def openMainWindow_(self, sender) -> None:
        self.show_main_window()

    def handleActivateNotification_(self, notification) -> None:
        AppHelper.callAfter(self.show_main_window)

    def quitApplication_(self, sender) -> None:
        self.quitting = True
        self._window.destroy()

    def cleanup(self) -> None:
        if self._activation_observer:
            try:
                Foundation.NSDistributedNotificationCenter.defaultCenter().removeObserver_(
                    self
                )
            except Exception:
                pass
            self._activation_observer = False
        if self._status_item is not None:
            try:
                AppKit.NSStatusBar.systemStatusBar().removeStatusItem_(
                    self._status_item
                )
            except Exception:
                pass
            self._status_item = None
        self._button = None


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


def _run_application() -> int:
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

    window = webview.create_window(
        "Span Relay",
        url,
        width=1280,
        height=860,
        min_size=(920, 620),
        background_color="#ffffff",
    )
    if runtime is not None:
        status_usage_store = runtime.usage_store
        status_settings_store = runtime.server.settings_store
    else:
        fallback_manager = ModelManager()
        status_usage_store = UsageStore(
            fallback_manager.data_dir / "usage.sqlite3"
        )
        status_settings_store = SettingsStore(fallback_manager.data_dir)
    status_controller = (
        MacStatusController.alloc()
        .initWithWindow_usageStore_settingsStore_(
            window, status_usage_store, status_settings_store
        )
    )
    status_controller.register_activation_observer()
    window.events.closing += lambda: status_controller.should_hide_on_close()
    window.events.shown += lambda: AppHelper.callAfter(
        status_controller.install
    )
    try:
        webview.start(gui="cocoa")
    finally:
        try:
            status_controller.cleanup()
        except Exception:
            pass
        if runtime is not None:
            runtime.stop()
    return 0


def main() -> int:
    instance_lock = SingleInstanceLock(
        _app_data_dir() / "span-relay-app.lock"
    )
    if not instance_lock.acquire():
        _activate_existing_instance()
        return 0
    try:
        _terminate_other_instances()
        return _run_application()
    finally:
        instance_lock.release()


if __name__ == "__main__":
    raise SystemExit(main())
