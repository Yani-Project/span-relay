import stat
import tempfile
import unittest
from pathlib import Path

from codex_model_manager.desktop_export import (
    ExportFileService,
    safe_export_filename,
)


class DesktopExportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_native_save_writes_private_json_file_at_chosen_path(self):
        destination = self.root / "my-models.json"
        suggested = []

        def choose(filename):
            suggested.append(filename)
            return (str(destination),)

        result = ExportFileService(choose).save_model_config(
            "span-relay-config-20261228-171500.json",
            '{"api_key":"sk-export-secret"}\n',
        )
        self.assertEqual(suggested, ["span-relay-config-20261228-171500.json"])
        self.assertEqual(
            result, {"saved": True, "filename": "my-models.json"}
        )
        self.assertEqual(
            destination.read_text(encoding="utf-8"),
            '{"api_key":"sk-export-secret"}\n',
        )
        self.assertEqual(stat.S_IMODE(destination.stat().st_mode), 0o600)

        overwritten = ExportFileService(lambda _name: str(destination))
        self.assertTrue(
            overwritten.save_model_config("config.json", '{"new":true}\n')[
                "saved"
            ]
        )
        self.assertEqual(
            destination.read_text(encoding="utf-8"), '{"new":true}\n'
        )
        self.assertEqual(stat.S_IMODE(destination.stat().st_mode), 0o600)

    def test_native_save_cancellation_does_not_create_or_overwrite_file(self):
        called = []
        result = ExportFileService(
            lambda filename: called.append(filename)
        ).save_model_config("../unsafe name", "{}")
        self.assertEqual(result, {"saved": False, "cancelled": True})
        self.assertEqual(called, ["unsafe-name.json"])
        self.assertEqual(list(self.root.iterdir()), [])

    def test_export_filename_and_content_are_validated(self):
        self.assertEqual(
            safe_export_filename("../../span relay config"),
            "span-relay-config.json",
        )
        self.assertEqual(
            safe_export_filename("配置.json"), "span-relay-config.json"
        )
        self.assertEqual(safe_export_filename(""), "span-relay-config.json")
        service = ExportFileService(lambda _name: None)
        self.assertEqual(
            service.save_model_config("config.json", object()),
            {"saved": False, "error": "invalid_content"},
        )
        self.assertEqual(
            ExportFileService(lambda _name: str(self.root / "missing" / "x.json"))
            .save_model_config("config.json", "{}")["error"],
            "write_failed",
        )


if __name__ == "__main__":
    unittest.main()
