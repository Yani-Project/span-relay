import os
import plistlib
import stat
import tempfile
import unittest
from pathlib import Path

from codex_model_manager.settings import SettingsStore
from codex_model_manager.startup import (
    AUTO_START_LABEL,
    AutoStartManager,
    SingleInstanceLock,
)


class AutoStartManagerTests(unittest.TestCase):
    def test_single_instance_lock_blocks_second_owner(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "span-relay-app.lock"
            first = SingleInstanceLock(path)
            second = SingleInstanceLock(path)
            self.assertTrue(first.acquire())
            self.assertFalse(second.acquire())
            self.assertEqual(
                path.read_text(encoding="utf-8").strip(),
                str(os.getpid()),
            )
            first.release()
            self.assertTrue(second.acquire())
            second.release()

    def test_writes_and_removes_launch_agent_plist(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            executable = root / "Span Relay"
            executable.write_text("#!/bin/sh\n", encoding="utf-8")
            plist_path = root / "LaunchAgents" / "span-relay.plist"
            manager = AutoStartManager(
                executable=str(executable),
                plist_path=plist_path,
                platform_name="darwin",
            )
            self.assertTrue(manager.supported())
            self.assertFalse(manager.is_enabled())

            self.assertTrue(manager.set_enabled(True))
            self.assertTrue(manager.is_enabled())
            payload = plistlib.loads(plist_path.read_bytes())
            self.assertEqual(payload["Label"], AUTO_START_LABEL)
            self.assertEqual(
                payload["ProgramArguments"], [str(executable.resolve())]
            )
            self.assertTrue(payload["RunAtLoad"])
            self.assertFalse(payload["KeepAlive"])
            self.assertEqual(
                stat.S_IMODE(plist_path.stat().st_mode), 0o644
            )

            self.assertFalse(manager.set_enabled(False))
            self.assertFalse(manager.is_enabled())
            self.assertFalse(manager.set_enabled(False))

    def test_unsupported_platform_or_missing_executable(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            executable = root / "Span Relay"
            executable.write_text("#!/bin/sh\n", encoding="utf-8")
            linux = AutoStartManager(
                executable=str(executable),
                plist_path=root / "agent.plist",
                platform_name="linux",
            )
            self.assertFalse(linux.supported())
            with self.assertRaises(OSError):
                linux.set_enabled(True)

            missing = AutoStartManager(
                executable=str(root / "missing"),
                plist_path=root / "agent.plist",
                platform_name="darwin",
            )
            self.assertFalse(missing.supported())
            with self.assertRaises(OSError):
                missing.set_enabled(True)

    def test_settings_store_persists_auto_start(self):
        with tempfile.TemporaryDirectory() as directory:
            store = SettingsStore(Path(directory))
            self.assertEqual(
                store.load(),
                {
                    "language": "zh-CN",
                    "auto_start": False,
                    "appearance": "system",
                    "vpn_auto_connect": False,
                },
            )
            saved = store.save(
                {
                    "language": "en",
                    "auto_start": True,
                    "appearance": "dark",
                    "vpn_auto_connect": False,
                }
            )
            self.assertEqual(
                saved,
                {
                    "language": "en",
                    "auto_start": True,
                    "appearance": "dark",
                    "vpn_auto_connect": False,
                },
            )
            self.assertEqual(store.load()["auto_start"], True)
            self.assertEqual(
                store.save({"language": "ja"})["auto_start"], True
            )
            with self.assertRaises(ValueError):
                store.save({"language": "ja", "auto_start": "yes"})
            with self.assertRaises(ValueError):
                store.save({"language": "ja", "appearance": "midnight"})
            with self.assertRaises(ValueError):
                store.save(
                    {"language": "ja", "vpn_auto_connect": "yes"}
                )


if __name__ == "__main__":
    unittest.main()
