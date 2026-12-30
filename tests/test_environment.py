import os
import json
import plistlib
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from codex_model_manager.environment import (
    _workbuddy_logged_in,
    detect_codex_environment,
    detect_vpn_environment,
    detect_workbuddy_environment,
    restart_codex_desktop,
)


class CodexEnvironmentTests(unittest.TestCase):
    def test_detects_bundled_vpn_core_version(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            helper = root / "helper"
            helper.mkdir()
            (helper / "LanHaiJiaSu-core").write_bytes(b"core")
            (helper / "VERSION").write_text("1.6.5\n", encoding="utf-8")
            with patch.dict(
                os.environ,
                {
                    "SPAN_RELAY_VPN_HELPER_DIR": str(helper),
                    "SPAN_RELAY_LANHAI_SOCKET": str(root / "missing.sock"),
                },
            ):
                result = detect_vpn_environment()
        self.assertTrue(result["installed"])
        self.assertTrue(result["compatible"])
        self.assertFalse(result["running"])
        self.assertEqual(result["version"], "1.6.5")
        self.assertEqual(result["source"], "bundled_helper")

    def test_detects_desktop_app_from_bundle_metadata(self):
        with tempfile.TemporaryDirectory() as temporary:
            app = Path(temporary) / "ChatGPT.app"
            contents = app / "Contents"
            contents.mkdir(parents=True)
            with (contents / "Info.plist").open("wb") as handle:
                plistlib.dump(
                    {
                        "CFBundleIdentifier": "com.openai.codex",
                        "CFBundleName": "ChatGPT",
                        "CFBundleExecutable": "ChatGPT",
                        "CFBundleShortVersionString": "26.1",
                    },
                    handle,
                )
            with patch.dict(
                os.environ, {"SPAN_RELAY_CODEX_APP": str(app)}
            ), patch(
                "codex_model_manager.environment.shutil.which",
                return_value=None,
            ), patch(
                "codex_model_manager.environment._is_desktop_running",
                return_value=True,
            ):
                result = detect_codex_environment()
        self.assertTrue(result["installed"])
        self.assertTrue(result["desktop"]["installed"])
        self.assertTrue(result["desktop"]["running"])
        self.assertEqual(result["desktop"]["bundle_id"], "com.openai.codex")
        self.assertEqual(result["desktop"]["version"], "26.1")
        self.assertIn("workbuddy", result)

    def test_restart_launches_installed_desktop_app_when_not_running(self):
        class FakeRunningApplication:
            @staticmethod
            def runningApplicationsWithBundleIdentifier_(_bundle_id):
                return []

        class FakeWorkspace:
            def launchApplication_(self, path):
                return path == "/Applications/ChatGPT.app"

        fake_appkit = types.ModuleType("AppKit")
        fake_appkit.NSRunningApplication = FakeRunningApplication
        fake_appkit.NSWorkspace = types.SimpleNamespace(
            sharedWorkspace=lambda: FakeWorkspace()
        )
        environment = {
            "desktop": {
                "installed": True,
                "path": "/Applications/ChatGPT.app",
                "bundle_id": "com.openai.codex",
                "running": False,
            }
        }
        with patch.dict("sys.modules", {"AppKit": fake_appkit}):
            result = restart_codex_desktop(environment)
        self.assertTrue(result["restarted"])
        self.assertEqual(result["reason"], "codex_started")

    def test_restart_reports_missing_codex_without_throwing(self):
        result = restart_codex_desktop(
            {
                "desktop": {"installed": False},
                "cli": {"installed": False},
            }
        )
        self.assertFalse(result["restarted"])
        self.assertEqual(result["reason"], "codex_not_installed")

    def test_detects_workbuddy_install_and_login_state(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            binary = root / "WorkBuddy.app" / "Contents" / "MacOS" / "Electron"
            binary.parent.mkdir(parents=True)
            binary.write_text("")
            auth = root / "workbuddy-desktop.info"
            auth.write_text(
                json.dumps(
                    {
                        "auth": {
                            "accessToken": {"$wbEncrypted": 1},
                            "expiresAt": 4102444800000,
                        }
                    }
                ),
                encoding="utf-8",
            )
            with patch(
                "codex_model_manager.workbuddy.find_workbuddy_electron",
                side_effect=lambda region: binary
                if region == "cn"
                else None,
            ), patch(
                "codex_model_manager.workbuddy.workbuddy_client_version",
                return_value="5.13.2",
            ), patch(
                "codex_model_manager.environment._workbuddy_auth_paths",
                return_value=[auth],
            ), patch(
                "codex_model_manager.environment._is_workbuddy_running",
                return_value=True,
            ):
                result = detect_workbuddy_environment()
        self.assertTrue(result["installed"])
        self.assertTrue(result["logged_in"])
        self.assertTrue(result["running"])
        self.assertEqual(result["version"], "5.13.2")
        self.assertEqual(result["regions"][0]["region"], "cn")

    def test_expired_workbuddy_token_is_not_reported_as_logged_in(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            auth = root / "workbuddy-desktop.info"
            auth.write_text(
                json.dumps(
                    {
                        "auth": {
                            "accessToken": "expired",
                            "expiresAt": 1,
                        }
                    }
                ),
                encoding="utf-8",
            )
            self.assertFalse(_workbuddy_logged_in([auth]))


if __name__ == "__main__":
    unittest.main()
