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
from urllib.parse import quote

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
from codex_model_manager.vpn_gateway import LanHaiGateway
from codex_model_manager.workbuddy import stop_workbuddy_bridge


DEFAULT_MANAGER_URL = "http://127.0.0.1:8765/"
APP_BUNDLE_ID = "com.spanrelay.desktop"
ACTIVATE_NOTIFICATION = "com.spanrelay.desktop.activate"
VPN_REGISTER_URL = "https://app.lanhai.in:7779/#/register"
VPN_LOGIN_URL = "https://app.lanhai.in:7779/#/login"
VPN_INVITE_CODE_FILE = Path(
    "/Library/Application Support/Span Relay/VPN/invite-code.txt"
)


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
        self._vpn_windows = []
        self._vpn_window_lock = threading.Lock()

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

    @staticmethod
    def _vpn_invite_code() -> str:
        code = os.environ.get(
            "SPAN_RELAY_LANHAI_INVITE_CODE", ""
        ).strip()
        if not code:
            try:
                code = VPN_INVITE_CODE_FILE.read_text(
                    encoding="utf-8"
                ).strip()
            except OSError:
                code = ""
        if code and (
            len(code) > 80
            or any(
                not (character.isalnum() or character in "_-")
                for character in code
            )
        ):
            raise RuntimeError("蓝海加速注册配置无效")
        return code

    def _forget_vpn_window(self, window) -> None:
        try:
            self._vpn_windows.remove(window)
        except ValueError:
            pass

    @staticmethod
    def _hide_vpn_invite(window, code: str) -> None:
        encoded_code = json.dumps(code)
        encoded_login_url = json.dumps(VPN_LOGIN_URL)
        encoded_register_url = json.dumps(
            f"{VPN_REGISTER_URL}?code={quote(code, safe='')}"
        )
        script = (
            "(() => {"
            f"const code = {encoded_code};"
            f"const loginUrl = {encoded_login_url};"
            f"const registerUrl = {encoded_register_url};"
            "const style = document.createElement('style');"
            "style.id = 'span-relay-registration-cleanup';"
            "style.textContent = "
            "'#crisp-chatbox,.crisp-client,[class^=\"crisp-\"],"
            "[class*=\" crisp-\"],iframe[src*=\"crisp.chat\"]"
            "{display:none!important;}"
            "#span-relay-web-nav{position:fixed;left:14px;top:12px;"
            "z-index:2147483647;display:flex;gap:8px;font:600 12px "
            "-apple-system,BlinkMacSystemFont,\"PingFang SC\",sans-serif;}"
            "#span-relay-web-nav button{height:34px;padding:0 12px;"
            "border:1px solid #d5dbe3;border-radius:9px;color:#34414f;"
            "background:rgba(255,255,255,.96);box-shadow:0 5px 18px "
            "rgba(35,48,68,.14);cursor:pointer;}"
            "#span-relay-web-nav button:hover{border-color:#61a69a;"
            "color:#2e776d;background:#f7fcfb;}';"
            "document.head.appendChild(style);"
            "if (!document.getElementById('span-relay-web-nav')) {"
            "const nav = document.createElement('div');"
            "nav.id = 'span-relay-web-nav';"
            "nav.innerHTML = '<button type=\"button\" data-nav=\"back\">"
            "← 返回</button><button type=\"button\" data-nav=\"login\">"
            "打开登录页</button>';"
            "document.documentElement.appendChild(nav);"
            "nav.querySelector('[data-nav=\"back\"]').addEventListener("
            "'click', () => {"
            "if (window.history.length > 1) window.history.back();"
            "else window.location.href = loginUrl;"
            "});"
            "nav.querySelector('[data-nav=\"login\"]').addEventListener("
            "'click', () => { window.location.href = loginUrl; });"
            "}"
            "const backLabels = ['返回登入','返回登录','Back to login',"
            "'Back to sign in','ログインに戻る'];"
            "const normalize = (value) => "
            "String(value || '').replace(/\\s+/g, '').toLowerCase();"
            "const clean = () => {"
            "for (const input of document.querySelectorAll('input')) {"
            "if (input.disabled && "
            "(input.value === code || input.defaultValue === code)) {"
            "const box = input.closest('.form-group') || input;"
            "box.style.setProperty('display', 'none', 'important');"
            "input.setAttribute('aria-hidden', 'true');"
            "}"
            "}"
            "for (const element of "
            "document.querySelectorAll('a,button,[role=\"button\"],span,div')) {"
            "const text = normalize(element.textContent);"
            "if (text.length <= 24 && backLabels.some(label => "
            "text.includes(normalize(label)))) {"
            "element.style.setProperty('display', 'none', 'important');"
            "element.setAttribute('aria-hidden', 'true');"
            "}"
            "}"
            "};"
            "clean();"
            "document.addEventListener('click', (event) => {"
            "if (!window.location.hash.startsWith('#/login')) return;"
            "const target = event.target && event.target.closest ? "
            "event.target.closest('a,button,div,span') : null;"
            "if (!target) return;"
            "const text = normalize(target.textContent);"
            "if (text !== '注册' && text !== '立即注册') return;"
            "event.preventDefault();"
            "event.stopImmediatePropagation();"
            "window.location.href = registerUrl;"
            "}, true);"
            "const observer = new MutationObserver(clean);"
            "observer.observe(document.documentElement, "
            "{childList: true, subtree: true});"
            "})();"
        )
        try:
            window.evaluate_js(script)
        except Exception:
            pass

    def _open_vpn_window(
        self,
        title: str,
        url: str,
        hidden_code: str = "",
    ) -> bool:
        window = webview.create_window(
            title,
            url,
            width=940,
            height=760,
            min_size=(720, 560),
            background_color="#f4f4f8",
        )
        if window is None:
            return False
        self._vpn_windows.append(window)
        window.events.closed += lambda: self._forget_vpn_window(window)
        if hidden_code:
            window.events.loaded += lambda: self._hide_vpn_invite(
                window, hidden_code
            )
        return True

    def open_vpn_registration(self) -> dict:
        code = self._vpn_invite_code()
        if not code:
            raise RuntimeError("当前版本未配置蓝海加速注册邀请信息")
        url = f"{VPN_REGISTER_URL}?code={quote(code, safe='')}"
        with self._vpn_window_lock:
            existing = next(
                iter(self._vpn_windows),
                None,
            )
            if existing is not None:
                try:
                    existing.show()
                    existing.restore()
                    native = getattr(existing, "native", None)
                    if native is not None:
                        native.makeKeyAndOrderFront_(None)
                    AppKit.NSRunningApplication.currentApplication().activateWithOptions_(
                        AppKit.NSApplicationActivateIgnoringOtherApps
                    )
                except Exception:
                    pass
                return {"opened": True, "reused": True}
            return {
                "opened": self._open_vpn_window(
                    "Span Relay 蓝海加速vpn",
                    url,
                    hidden_code=code,
                ),
                "reused": False,
            }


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


def _compact_rate(value: float) -> str:
    number = max(0.0, float(value or 0.0))
    for unit in ("B/s", "KB/s", "MB/s", "GB/s"):
        if number < 1024 or unit == "GB/s":
            digits = 0 if number >= 100 or unit == "B/s" else 1
            return f"{number:.{digits}f} {unit}"
        number /= 1024
    return "0 B/s"


def _status_strings(language: str) -> dict:
    catalogs = {
        "zh-TW": {
            "title": "今日 {requests} 次 · {tokens} Tokens",
            "summary": "今日模型呼叫：{requests} 次",
            "tokens": "今日 Tokens 消耗：{tokens}",
            "tooltip": "Span Relay 今日模型呼叫 {requests} 次，消耗 {tokens} Tokens",
            "open": "開啟 Span Relay",
            "quit": "結束 Span Relay",
            "vpn_enabled": "啟用 VPN",
            "vpn_connecting": "正在啟用 VPN",
            "vpn_connected": "藍海加速 VPN 已啟用",
            "vpn_disconnected": "藍海加速 VPN 未啟用",
            "vpn_logged_out": "尚未登入藍海加速帳號",
            "vpn_unavailable": "藍海加速 VPN 不可用",
            "vpn_node": "目前節點：{node}",
            "vpn_disconnect": "中斷 VPN",
            "vpn_connect": "啟用 VPN",
            "vpn_switch": "切換節點",
            "vpn_auto": "自動選擇",
            "vpn_busy": "正在處理 VPN…",
        },
        "en": {
            "title": "Today {requests} calls · {tokens} Tokens",
            "summary": "Today's model calls: {requests}",
            "tokens": "Today's Tokens usage: {tokens}",
            "tooltip": "Span Relay today: {requests} model calls, {tokens} Tokens",
            "open": "Open Span Relay",
            "quit": "Quit Span Relay",
            "vpn_enabled": "VPN on",
            "vpn_connecting": "Enabling VPN",
            "vpn_connected": "LanHai Acceleration VPN enabled",
            "vpn_disconnected": "LanHai Acceleration VPN disabled",
            "vpn_logged_out": "Not signed in to LanHai Acceleration",
            "vpn_unavailable": "LanHai Acceleration VPN unavailable",
            "vpn_node": "Current node: {node}",
            "vpn_disconnect": "Disconnect VPN",
            "vpn_connect": "Enable VPN",
            "vpn_switch": "Switch node",
            "vpn_auto": "Automatic",
            "vpn_busy": "Working on VPN…",
        },
        "ja": {
            "title": "本日 {requests} 回 · {tokens} Tokens",
            "summary": "本日のモデル呼び出し：{requests} 回",
            "tokens": "本日の Tokens 消費：{tokens}",
            "tooltip": "Span Relay 本日：{requests} 回の呼び出し、{tokens} Tokens",
            "open": "Span Relay を開く",
            "quit": "Span Relay を終了",
            "vpn_enabled": "VPN 有効",
            "vpn_connecting": "VPN を有効化中",
            "vpn_connected": "藍海加速 VPN 有効",
            "vpn_disconnected": "藍海加速 VPN 無効",
            "vpn_logged_out": "藍海加速アカウント未ログイン",
            "vpn_unavailable": "藍海加速 VPN を利用できません",
            "vpn_node": "現在のノード：{node}",
            "vpn_disconnect": "VPN を切断",
            "vpn_connect": "VPN を有効化",
            "vpn_switch": "ノードを切り替え",
            "vpn_auto": "自動選択",
            "vpn_busy": "VPN を処理中…",
        },
        "zh-CN": {
            "title": "今日 {requests} 次 · {tokens} Tokens",
            "summary": "今日模型调用：{requests} 次",
            "tokens": "今日 Tokens 消耗：{tokens}",
            "tooltip": "Span Relay 今日模型调用 {requests} 次，消耗 {tokens} Tokens",
            "open": "打开 Span Relay",
            "quit": "退出 Span Relay",
            "vpn_enabled": "启用 VPN",
            "vpn_connecting": "正在启用 VPN",
            "vpn_connected": "蓝海加速 VPN 已启用",
            "vpn_disconnected": "蓝海加速 VPN 未启用",
            "vpn_logged_out": "未登录蓝海加速账号",
            "vpn_unavailable": "蓝海加速 VPN 不可用",
            "vpn_node": "当前节点：{node}",
            "vpn_disconnect": "断开 VPN",
            "vpn_connect": "启用 VPN",
            "vpn_switch": "切换节点",
            "vpn_auto": "自动选择",
            "vpn_busy": "正在处理 VPN…",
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
        self._vpn_gateway = LanHaiGateway()
        self._vpn_state = None
        self._vpn_download_rate = 0.0
        self._vpn_upload_rate = 0.0
        self._vpn_action_pending = False
        self._vpn_node_signature = None
        self._vpn_last_error = ""
        self._status_item = None
        self._menu = None
        self._button = None
        self._default_status_image = None
        self._vpn_status_image = None
        self._summary_item = None
        self._token_item = None
        self._vpn_status_item = None
        self._vpn_toggle_item = None
        self._vpn_node_item = None
        self._vpn_node_menu = None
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
        default_image = image
        vpn_image = None
        for symbol_name in ("fish.fill", "water.waves", "globe.americas.fill"):
            vpn_image = (
                AppKit.NSImage
                .imageWithSystemSymbolName_accessibilityDescription_(
                    symbol_name, "LanHai VPN"
                )
            )
            if vpn_image is not None:
                vpn_image.setSize_(Foundation.NSMakeSize(16.0, 16.0))
                vpn_image.setTemplate_(True)
                break
        button.setFont_(AppKit.NSFont.menuBarFontOfSize_(0))

        menu = AppKit.NSMenu.alloc().init()
        menu.setAutoenablesItems_(False)
        vpn_status_item = (
            AppKit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
                "蓝海加速 VPN 未启用", None, ""
            )
        )
        vpn_status_item.setEnabled_(False)
        menu.addItem_(vpn_status_item)
        vpn_toggle_item = (
            AppKit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
                "启用 VPN", "toggleVPNConnection:", ""
            )
        )
        vpn_toggle_item.setTarget_(self)
        vpn_toggle_item.setEnabled_(False)
        menu.addItem_(vpn_toggle_item)
        vpn_node_menu = AppKit.NSMenu.alloc().init()
        vpn_node_menu.setAutoenablesItems_(False)
        vpn_node_item = (
            AppKit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
                "切换节点", None, ""
            )
        )
        vpn_node_item.setSubmenu_(vpn_node_menu)
        vpn_node_item.setEnabled_(False)
        menu.addItem_(vpn_node_item)
        menu.addItem_(AppKit.NSMenuItem.separatorItem())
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
        self._default_status_image = default_image
        self._vpn_status_image = vpn_image
        self._summary_item = summary_item
        self._token_item = token_item
        self._vpn_status_item = vpn_status_item
        self._vpn_toggle_item = vpn_toggle_item
        self._vpn_node_item = vpn_node_item
        self._vpn_node_menu = vpn_node_menu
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
        usage_title = strings["title"].format(**values)
        usage_tooltip = strings["tooltip"].format(
            requests=requests_text, tokens=exact_tokens
        )
        try:
            vpn_state = self._vpn_gateway.snapshot()
            self._vpn_last_error = ""
        except Exception as error:
            vpn_state = None
            self._vpn_last_error = str(error)
        vpn_connected = bool(
            vpn_state
            and vpn_state.get("authenticated")
            and vpn_state.get("connection", {}).get("connected")
        )
        vpn_connecting = bool(
            vpn_state
            and vpn_state.get("connection", {}).get("connecting")
        )
        self._update_vpn_rates(vpn_state, vpn_connected)
        if vpn_connected:
            speed = (
                f"↓ {_compact_rate(self._vpn_download_rate)} "
                f"↑ {_compact_rate(self._vpn_upload_rate)}"
            )
            title = (
                f"{strings['vpn_enabled']} · {speed} · {usage_title}"
            )
            tooltip = (
                f"{strings['vpn_connected']}\n{usage_tooltip}"
            )
        elif vpn_connecting:
            title = f"{strings['vpn_connecting']} · {usage_title}"
            tooltip = usage_tooltip
        else:
            title = usage_title
            tooltip = usage_tooltip
        self._button.setTitle_(" " + title)
        self._button.setToolTip_(tooltip)
        if vpn_connected and self._vpn_status_image is not None:
            self._button.setImage_(self._vpn_status_image)
        elif self._default_status_image is not None:
            self._button.setImage_(self._default_status_image)
        self._summary_item.setTitle_(
            strings["summary"].format(requests=requests_text)
        )
        self._token_item.setTitle_(
            strings["tokens"].format(tokens=exact_tokens)
        )
        self._open_item.setTitle_(strings["open"])
        self._quit_item.setTitle_(strings["quit"])
        self._update_vpn_menu(vpn_state, strings)

    def _update_vpn_rates(self, vpn_state, connected: bool) -> None:
        speed = (vpn_state or {}).get("speed") or {}
        self._vpn_upload_rate = (
            max(0.0, float(speed.get("upload") or 0.0))
            if connected
            else 0.0
        )
        self._vpn_download_rate = (
            max(0.0, float(speed.get("download") or 0.0))
            if connected
            else 0.0
        )

    def _populate_vpn_node_menu(
        self, vpn_state, strings: dict
    ) -> None:
        if self._vpn_node_menu is None:
            return
        authenticated = bool(vpn_state and vpn_state.get("authenticated"))
        nodes = (
            vpn_state.get("nodes", [])
            if authenticated and isinstance(vpn_state, dict)
            else []
        )
        connection = (vpn_state or {}).get("connection") or {}
        selected = (
            connection.get("node")
            or connection.get("auto_pick")
            or ""
        )
        signature = (
            strings["vpn_switch"],
            selected,
            self._vpn_action_pending,
            tuple(
                (
                    str(node.get("id") or ""),
                    str(node.get("name") or ""),
                    str(node.get("protocol") or ""),
                    node.get("latency_ms"),
                )
                for node in nodes
            ),
        )
        if signature == self._vpn_node_signature:
            return
        self._vpn_node_signature = signature
        self._vpn_node_menu.removeAllItems()
        if not authenticated:
            empty = (
                AppKit.NSMenuItem
                .alloc()
                .initWithTitle_action_keyEquivalent_(
                    strings["vpn_logged_out"], None, ""
                )
            )
            empty.setEnabled_(False)
            self._vpn_node_menu.addItem_(empty)
            return
        auto_pick = str(connection.get("auto_pick") or "")
        entries = [("__auto__", strings["vpn_auto"])]
        entries.extend(
            (
                str(node.get("id") or ""),
                str(node.get("name") or node.get("id") or ""),
            )
            for node in nodes
            if node.get("id")
        )
        for node_id, title in entries:
            item = (
                AppKit.NSMenuItem
                .alloc()
                .initWithTitle_action_keyEquivalent_(
                    title, "selectVpnNodeFromMenu:", ""
                )
            )
            item.setTarget_(self)
            item.setRepresentedObject_(node_id)
            item.setEnabled_(not self._vpn_action_pending)
            target_id = auto_pick if node_id == "__auto__" else node_id
            item.setState_(1 if target_id and target_id == selected else 0)
            self._vpn_node_menu.addItem_(item)

    def _update_vpn_menu(self, vpn_state, strings: dict) -> None:
        if self._vpn_status_item is None:
            return
        available = bool(
            vpn_state
            and vpn_state.get("installed")
            and vpn_state.get("compatible")
            and vpn_state.get("running")
        )
        authenticated = bool(vpn_state and vpn_state.get("authenticated"))
        connection = (vpn_state or {}).get("connection") or {}
        connected = bool(connection.get("connected"))
        nodes = vpn_state.get("nodes", []) if authenticated else []
        node_name = str(
            connection.get("node_name")
            or connection.get("node")
            or strings["vpn_auto"]
        )
        if self._vpn_action_pending:
            status = strings["vpn_busy"]
        elif not available:
            status = strings["vpn_unavailable"]
        elif not authenticated:
            status = strings["vpn_logged_out"]
        elif connected:
            status = (
                f"{strings['vpn_connected']} · "
                f"{strings['vpn_node'].format(node=node_name)}"
            )
        else:
            status = strings["vpn_disconnected"]
        if self._vpn_last_error:
            status = f"{status}: {self._vpn_last_error}"
        self._vpn_status_item.setTitle_(status)
        self._vpn_toggle_item.setTitle_(
            strings["vpn_disconnect"]
            if connected
            else strings["vpn_connect"]
        )
        can_toggle = (
            available
            and authenticated
            and not self._vpn_action_pending
            and (connected or bool(nodes))
        )
        self._vpn_toggle_item.setEnabled_(can_toggle)
        self._vpn_node_item.setTitle_(strings["vpn_switch"])
        self._vpn_node_item.setEnabled_(
            available
            and authenticated
            and not self._vpn_action_pending
            and bool(nodes)
        )
        self._populate_vpn_node_menu(vpn_state, strings)

    def _vpn_worker_done(self) -> None:
        self._vpn_action_pending = False
        AppHelper.callAfter(self._refresh_status)

    def _connect_vpn_worker(self, node_id: str) -> None:
        try:
            state = self._vpn_state or {}
            connection = state.get("connection") or {}
            mode = str(connection.get("mode") or "rule")
            nodes = state.get("nodes") or []
            if node_id == "__auto__":
                node_id = str(
                    connection.get("auto_pick")
                    or next(
                        (
                            node.get("id")
                            for node in nodes
                            if node.get("id")
                        ),
                        "",
                    )
                )
            if node_id:
                self._vpn_gateway.connect(node_id, mode, True)
            self._vpn_last_error = ""
        except Exception as error:
            self._vpn_last_error = str(error)
        finally:
            self._vpn_worker_done()

    def toggleVPNConnection_(self, sender) -> None:
        if self._vpn_action_pending or self._vpn_state is None:
            return
        connection = self._vpn_state.get("connection") or {}
        if connection.get("connected") or connection.get("connecting"):
            self._vpn_action_pending = True
            AppHelper.callAfter(self._refresh_status)

            def disconnect() -> None:
                try:
                    self._vpn_gateway.disconnect()
                    self._vpn_last_error = ""
                except Exception as error:
                    self._vpn_last_error = str(error)
                finally:
                    self._vpn_worker_done()

            threading.Thread(target=disconnect, daemon=True).start()
            return
        nodes = self._vpn_state.get("nodes") or []
        if not nodes:
            return
        self._vpn_action_pending = True
        AppHelper.callAfter(self._refresh_status)
        threading.Thread(
            target=self._connect_vpn_worker,
            args=("__auto__",),
            daemon=True,
        ).start()

    def selectVpnNodeFromMenu_(self, sender) -> None:
        if self._vpn_action_pending:
            return
        node_id = str(sender.representedObject() or "")
        if not node_id:
            return
        self._vpn_action_pending = True
        AppHelper.callAfter(self._refresh_status)
        threading.Thread(
            target=self._connect_vpn_worker,
            args=(node_id,),
            daemon=True,
        ).start()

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
