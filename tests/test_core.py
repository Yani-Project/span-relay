import json
import stat
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from codex_model_manager.core import (
    AUTO_DISPATCH_ID,
    DEFAULT_RELAY_URL,
    SERVICE_ID,
    SERVICE_NAME,
    ManagerError,
    ModelManager,
    sanitized_state,
)
from codex_model_manager.usage import UsageStore


ORIGINAL_CONFIG = '''notify = ["echo", "ready"]
model = "legacy-a"
model_provider = "legacy"
preferred_auth_method = "apikey"
forced_login_method = "api"
model_reasoning_effort = "high"
show_raw_agent_reasoning = true
suppress_unstable_features_warning = true
model_catalog_json = "~/.codex/models.json"
base_instructions = """
old instructions
[this is not a table]
"""

[features]
standalone_web_search = true
memories = false

[model_providers.legacy]
name = "Legacy Upstream"
base_url = "https://legacy.example/v1/responses"
wire_api = "responses"
experimental_bearer_token = "sk-legacy-secret-9876"

[mcp_servers.demo]
command = "demo"
args = [
  "--flag",
]

[desktop]
enabled-reasoning-efforts = ["low", "high"]
'''

ORIGINAL_CATALOG = {
    "models": [
        {
            "slug": "legacy-a",
            "display_name": "Legacy A",
            "context_window": 64000,
            "input_modalities": ["text", "image"],
        },
        {
            "slug": "legacy-b",
            "display_name": "Legacy B",
            "context_window": 128000,
            "input_modalities": ["text"],
        },
    ]
}


class ManagerCoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.codex_home = self.root / "codex"
        self.data_dir = self.root / "manager"
        self.codex_home.mkdir()
        self.config_path = self.codex_home / "config.toml"
        self.models_path = self.codex_home / "models.json"
        self.config_path.write_text(ORIGINAL_CONFIG, encoding="utf-8")
        self.models_path.write_text(
            json.dumps(ORIGINAL_CATALOG, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        self.manager = ModelManager(self.codex_home, self.data_dir)

    def tearDown(self):
        self.temp.cleanup()

    def _attach_valid_verifications(
        self,
        public,
        *,
        enabled=True,
        set_default_if_missing=True,
        manager=None,
    ):
        active_manager = manager or self.manager
        internal = {
            provider["id"]: provider
            for provider in active_manager.load_state()["providers"]
        }
        for provider in public["providers"]:
            old = internal.get(provider.get("id"), {})
            if provider.get("clear_key") is True:
                key = ""
            elif provider.get("api_key") not in (None, ""):
                key = provider["api_key"]
            else:
                key = old.get("api_key", "")
            provider_for_test = {
                "base_url": provider["base_url"],
                "api_key": key,
            }
            for model in provider["models"]:
                record, token = active_manager.issue_verification_token(
                    provider_for_test,
                    model,
                    tested_at="2026-12-28T12:00:00+08:00",
                    latency_ms=12,
                    message="连接成功",
                )
                model["enabled"] = enabled
                model["verification_token"] = token
                model["verification"] = {
                    key: value
                    for key, value in record.items()
                    if key != "fingerprint"
                }
        if set_default_if_missing and not public.get("active_model") and public["providers"]:
            public["active_model"] = public["providers"][0]["models"][0]["id"]
        return public

    def _save_imported_without_echoing_key(self):
        public = self.manager.public_state()
        self.assertNotIn("api_key", public["providers"][0])
        self.assertEqual(
            public["providers"][0]["models"][0]["verification"]["status"],
            "unverified",
        )
        self._attach_valid_verifications(public)
        return self.manager.save_state(public)

    @staticmethod
    def _provider_block(config):
        marker = f"[model_providers.{SERVICE_ID}]\n"
        start = config.index(marker)
        following_table = config.find("\n[", start + len(marker))
        return config[start:] if following_table < 0 else config[start:following_table]

    def test_import_keeps_upstreams_behind_span_relay_and_masks_keys(self):
        public = self.manager.public_state()
        self.assertEqual(
            public["relay"], {"id": SERVICE_ID, "name": SERVICE_NAME}
        )
        self.assertEqual(public["runtime"]["relay_base_url"], DEFAULT_RELAY_URL)
        provider = public["providers"][0]
        self.assertEqual(provider["name"], "Legacy Upstream")
        self.assertEqual(
            provider["base_url"], "https://legacy.example/v1/responses"
        )
        self.assertTrue(provider["has_key"])
        self.assertEqual(provider["key_hint"], "••••9876")
        self.assertNotIn("sk-legacy-secret-9876", json.dumps(public))
        self.assertEqual(
            [model["id"] for model in provider["models"]],
            ["legacy-a", "legacy-b"],
        )
        self.assertEqual(
            [model["modality"] for model in provider["models"]],
            ["text_image", "text"],
        )

        self._attach_valid_verifications(public)
        state = self.manager.save_state(public)
        self.assertEqual(state["providers"][0]["api_key"], "sk-legacy-secret-9876")
        self.assertTrue(state["providers"][0]["models"][0]["enabled"])
        self.assertEqual(state["version"], 5)
        self.assertIn(
            "sk-legacy-secret-9876",
            self.manager.state_path.read_text(encoding="utf-8"),
        )
        self.assertEqual(
            stat.S_IMODE(self.manager.state_path.stat().st_mode), 0o600
        )

    def test_apply_points_codex_only_to_local_span_relay(self):
        self._save_imported_without_echoing_key()
        self.manager.apply()
        config = self.config_path.read_text(encoding="utf-8")
        catalog = json.loads(self.models_path.read_text(encoding="utf-8"))

        self.assertIn(f'model_provider = "{SERVICE_ID}"', config)
        self.assertIn(f"[model_providers.{SERVICE_ID}]", config)
        self.assertIn(f'name = "{SERVICE_NAME}"', config)
        self.assertIn(f'base_url = "{DEFAULT_RELAY_URL}"', config)
        self.assertIn('wire_api = "responses"', config)
        self.assertIn('model = "「Legacy Upstream」Legacy A(图文)"', config)
        self.assertNotIn('model = "legacy-a"', config)
        self.assertNotIn("legacy.example", config)
        self.assertNotIn("sk-legacy-secret-9876", config)
        self.assertNotIn("experimental_bearer_token", config)
        self.assertEqual(config.count("[model_providers."), 1)

        # Unmanaged tables survive; incompatible root model settings disappear.
        self.assertIn('notify = ["echo", "ready"]', config)
        self.assertIn(
            "[features]\nstandalone_web_search = true\nmemories = false", config
        )
        self.assertIn('[mcp_servers.demo]\ncommand = "demo"', config)
        self.assertIn(
            '[desktop]\nenabled-reasoning-efforts = ["low", "high"]', config
        )
        self.assertNotIn("old instructions", config)
        self.assertNotIn("[this is not a table]", config)

        self.assertEqual(
            [model["slug"] for model in catalog["models"]],
            [
                "「Legacy Upstream」Legacy A(图文)",
                "「Legacy Upstream」Legacy B(纯文本)",
            ],
        )
        self.assertEqual(
            [model["display_name"] for model in catalog["models"]],
            [model["slug"] for model in catalog["models"]],
        )
        self.assertIn(
            "via Legacy Upstream through Span Relay",
            catalog["models"][0]["description"],
        )
        self.assertEqual(
            stat.S_IMODE(self.config_path.stat().st_mode), 0o600
        )
        self.assertEqual(
            stat.S_IMODE(self.models_path.stat().st_mode), 0o600
        )

    def test_legacy_base_url_is_displayed_but_not_auto_completed_on_save(self):
        self.config_path.write_text(
            ORIGINAL_CONFIG.replace(
                "https://legacy.example/v1/responses",
                "https://legacy.example/v1",
            ),
            encoding="utf-8",
        )
        manager = ModelManager(self.codex_home, self.root / "legacy-url-manager")
        public = manager.public_state()
        self.assertEqual(
            public["providers"][0]["base_url"], "https://legacy.example/v1"
        )
        self._attach_valid_verifications(public, manager=manager)
        with self.assertRaises(ManagerError) as raised:
            manager.save_state(public)
        self.assertIn("Responses API", str(raised.exception))

    def test_pending_models_save_without_manual_tests_and_disabled_models_are_filtered(self):
        public = self.manager.public_state()
        pending = self.manager.save_state(public)
        self.assertEqual(
            pending["providers"][0]["models"][0]["verification"]["status"],
            "pending",
        )

        forged = json.loads(json.dumps(public))
        forged["providers"][0]["models"][0]["enabled"] = True
        forged["providers"][0]["models"][0]["verification_token"] = "v1.forged.token"
        self._attach_valid_verifications(forged)
        forged["providers"][0]["models"][0]["verification_token"] = "v1.forged.token"
        forged_state = self.manager.save_state(forged)
        self.assertEqual(
            forged_state["providers"][0]["models"][0]["verification"]["status"],
            "pending",
        )

        verified = json.loads(json.dumps(public))
        self._attach_valid_verifications(verified)
        verified["providers"][0]["models"][0]["enabled"] = False
        verified["providers"][0]["models"][1]["enabled"] = True
        verified["active_model"] = "legacy-b"
        self.manager.save_state(verified)
        self.manager.apply()
        catalog = json.loads(self.models_path.read_text(encoding="utf-8"))
        self.assertEqual(
            [model["slug"] for model in catalog["models"]],
            ["「Legacy Upstream」Legacy B(纯文本)"],
        )

        updated = self.manager.public_state()
        updated["providers"][0]["models"].append(
            {
                "id": "new-untested",
                "display_name": "New Untested",
                "context_window": 128000,
                "modality": "text",
                "enabled": True,
            }
        )
        saved = self.manager.save_state(updated)
        new_model = saved["providers"][0]["models"][-1]
        self.assertTrue(new_model["enabled"])
        self.assertEqual(new_model["verification"]["status"], "pending")

    def test_multiple_third_party_providers_feed_one_codex_provider(self):
        self._save_imported_without_echoing_key()
        self.manager.apply()
        block_before = self._provider_block(
            self.config_path.read_text(encoding="utf-8")
        )
        public = self.manager.public_state()
        public["providers"].append(
            {
                "name": "Tencent Models",
                "base_url": "https://tokenhub.example/v1/responses",
                "api_key": "tencent-secret-2468",
                "models": [
                    {
                        "id": "hunyuan-code",
                        "display_name": "Hunyuan Code",
                        "context_window": 200000,
                        "modality": "text",
                    }
                ],
            }
        )
        self._attach_valid_verifications(public)
        saved = self.manager.save_state(public)
        self.assertEqual(len(saved["providers"]), 2)
        self.manager.apply()

        config = self.config_path.read_text(encoding="utf-8")
        catalog = json.loads(self.models_path.read_text(encoding="utf-8"))
        self.assertEqual(
            [model["slug"] for model in catalog["models"]],
            [
                "「Legacy Upstream」Legacy A(图文)",
                "「Legacy Upstream」Legacy B(纯文本)",
                "「Tencent Models」Hunyuan Code(纯文本)",
            ],
        )
        self.assertEqual(
            [model["display_name"] for model in catalog["models"]],
            [model["slug"] for model in catalog["models"]],
        )
        self.assertEqual(config.count("[model_providers."), 1)
        self.assertIn(f'model_provider = "{SERVICE_ID}"', config)
        self.assertIn(f'base_url = "{DEFAULT_RELAY_URL}"', config)
        self.assertEqual(block_before, self._provider_block(config))
        self.assertNotIn("legacy.example", config)
        self.assertNotIn("tokenhub.example", config)
        self.assertNotIn("sk-legacy-secret-9876", config)
        self.assertNotIn("tencent-secret-2468", config)
        self.assertIn(
            "tencent-secret-2468",
            self.manager.state_path.read_text(encoding="utf-8"),
        )

    def test_switching_default_model_does_not_change_span_relay_block(self):
        self._save_imported_without_echoing_key()
        self.manager.apply()
        provider_before = self._provider_block(
            self.config_path.read_text(encoding="utf-8")
        )

        public = self.manager.public_state()
        public["active_model"] = "legacy-b"
        self.manager.save_state(public)
        self.manager.apply()
        second_config = self.config_path.read_text(encoding="utf-8")

        self.assertIn('model = "「Legacy Upstream」Legacy B(纯文本)"', second_config)
        self.assertEqual(provider_before, self._provider_block(second_config))
        self.assertEqual(second_config.count("[model_providers."), 1)
        catalog = json.loads(self.models_path.read_text(encoding="utf-8"))
        self.assertEqual(len(catalog["models"]), 2)

    def test_legacy_multi_provider_state_is_migrated_without_losing_upstreams(self):
        legacy = {
            "version": 1,
            "active_provider_id": "p_first",
            "active_model": "deepseek-flash",
            "providers": [
                {
                    "id": "p_first",
                    "name": "DeepSeek",
                    "base_url": "https://api.deepseek.com/responses",
                    "api_key": "first-secret-1111",
                    "models": [
                        {
                            "id": "deepseek-flash",
                            "display_name": "DeepSeek Flash",
                            "context_window": 1048576,
                            "supports_images": True,
                        }
                    ],
                },
                {
                    "id": "p_second",
                    "name": "腾讯模型",
                    "base_url": "https://tokenhub.example/v1/responses",
                    "api_key": "second-secret-2222",
                    "models": [
                        {
                            "id": "minimax-flash",
                            "display_name": "MiniMax Flash",
                            "context_window": 128000,
                            "supports_images": False,
                        }
                    ],
                },
            ],
            "meta": {
                "applied_provider_id": "codex_manager_p_first",
                "applied_model": "deepseek-flash",
                "original_provider_id": "legacy",
            },
        }
        self.data_dir.mkdir()
        self.manager.state_path.write_text(
            json.dumps(legacy, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        public = self.manager.public_state()
        self.assertEqual(
            [provider["name"] for provider in public["providers"]],
            ["DeepSeek", "腾讯模型"],
        )
        self.assertEqual(
            [provider["base_url"] for provider in public["providers"]],
            [
                "https://api.deepseek.com/responses",
                "https://tokenhub.example/v1/responses",
            ],
        )
        self.assertTrue(public["runtime"]["migration_pending"])
        self._attach_valid_verifications(public)
        self.manager.save_state(public)

        backup_data = json.loads(
            self.manager.legacy_state_backup.read_text(encoding="utf-8")
        )
        self.assertEqual(len(backup_data["providers"]), 2)
        self.assertEqual(
            stat.S_IMODE(self.manager.legacy_state_backup.stat().st_mode),
            0o600,
        )
        self.manager.apply()
        config = self.config_path.read_text(encoding="utf-8")
        catalog = json.loads(self.models_path.read_text(encoding="utf-8"))
        self.assertEqual(
            [model["slug"] for model in catalog["models"]],
            [
                "「DeepSeek」DeepSeek Flash(图文)",
                "「腾讯模型」MiniMax Flash(纯文本)",
            ],
        )
        self.assertEqual(config.count("[model_providers."), 1)
        self.assertIn(f'model_provider = "{SERVICE_ID}"', config)
        self.assertIn(f'base_url = "{DEFAULT_RELAY_URL}"', config)
        self.assertNotIn("tokenhub.example", config)
        self.assertFalse(
            self.manager.public_state()["runtime"]["migration_pending"]
        )

    def test_apply_removes_old_generated_provider_blocks(self):
        old_config = ORIGINAL_CONFIG.replace(
            "[model_providers.legacy]",
            "[model_providers.codex_manager_p_old]\n"
            'name = "Old generation"\n'
            'base_url = "https://old.example/v1"\n'
            'wire_api = "responses"\n\n'
            "[model_providers.legacy]",
        )
        self.config_path.write_text(old_config, encoding="utf-8")
        manager = ModelManager(self.codex_home, self.root / "fresh-manager")
        public = manager.public_state()
        self._attach_valid_verifications(public, manager=manager)
        manager.save_state(public)
        manager.apply()
        config = self.config_path.read_text(encoding="utf-8")
        self.assertNotIn("codex_manager_p_old", config)
        self.assertEqual(config.count("[model_providers."), 1)
        self.assertIn(f"[model_providers.{SERVICE_ID}]", config)

    def test_restore_resets_deepseek_backup_to_chatgpt_native_config(self):
        native_backup_dir = self.codex_home / "backup-deepseek"
        native_backup_dir.mkdir()
        (native_backup_dir / "config.toml").write_text(
            'model = "gpt-5.5"\n'
            'model_reasoning_effort = "medium"\n'
            "\n[features]\njs_repl = false\n",
            encoding="utf-8",
        )
        self._save_imported_without_echoing_key()
        self.manager.apply()
        public = self.manager.public_state()
        public["providers"][0]["models"][0]["display_name"] = "Changed Model"
        self.manager.save_state(public)
        self.manager.apply()
        self.assertNotEqual(
            self.config_path.read_text(encoding="utf-8"), ORIGINAL_CONFIG
        )

        self.manager.restore()
        restored = self.config_path.read_text(encoding="utf-8")
        self.assertIn('model = "gpt-5.5"', restored)
        self.assertIn('model_reasoning_effort = "medium"', restored)
        self.assertNotIn("deepseek", restored.lower())
        self.assertNotIn("span_relay", restored)
        self.assertNotIn("model_provider =", restored)
        self.assertNotIn("preferred_auth_method", restored)
        self.assertNotIn("forced_login_method", restored)
        self.assertNotIn("model_catalog_json", restored)
        self.assertNotIn("sk-legacy-secret", restored)
        self.assertNotIn("[model_providers.", restored)
        self.assertIn('notify = ["echo", "ready"]', restored)
        self.assertIn("[mcp_servers.demo]", restored)
        self.assertIn("[desktop]", restored)
        self.assertFalse(self.models_path.exists())

    def test_restore_without_native_backup_uses_official_defaults(self):
        self._save_imported_without_echoing_key()
        self.manager.apply()
        self.manager.restore()
        restored = self.config_path.read_text(encoding="utf-8")
        self.assertNotIn('model = "legacy-a"', restored)
        self.assertNotIn("model_reasoning_effort", restored)
        self.assertNotIn("model_provider =", restored)
        self.assertNotIn("[model_providers.", restored)
        self.assertFalse(self.models_path.exists())
        self.assertIn("[mcp_servers.demo]", restored)

    def test_restore_removes_files_when_codex_had_none_before_apply(self):
        empty_home = self.root / "empty-codex"
        manager = ModelManager(
            empty_home,
            self.root / "empty-manager",
            relay_base_url="http://127.0.0.1:9001/v1",
        )
        state = manager.save_state(
            self._attach_valid_verifications(
                {
                "active_model": "alpha",
                "providers": [
                    {
                        "name": "Local upstream",
                        "base_url": "http://localhost:11434/v1/responses",
                        "api_key": "",
                        "models": [
                            {
                                "id": "alpha",
                                "display_name": "Alpha",
                                "context_window": 32000,
                                "modality": "text",
                            }
                        ],
                    }
                ],
                },
                manager=manager,
            )
        )
        self.assertEqual(state["active_model"], "alpha")
        manager.apply()
        self.assertIn(
            'base_url = "http://127.0.0.1:9001/v1"',
            (empty_home / "config.toml").read_text(encoding="utf-8"),
        )
        manager.restore()
        self.assertFalse((empty_home / "config.toml").exists())
        self.assertFalse((empty_home / "models.json").exists())

    def test_rejects_duplicate_global_aliases_invalid_urls_and_relay_loop(self):
        base = {
            "active_model": "m1",
            "providers": [
                {
                    "name": "First",
                    "base_url": "https://first.example/v1/responses",
                    "api_key": "",
                    "models": [
                        {
                            "id": "m1",
                            "display_name": "M1",
                            "context_window": 128000,
                            "modality": "text",
                        }
                    ],
                }
            ],
        }
        manager = ModelManager(
            self.root / "invalid-codex",
            self.root / "invalid-data",
            relay_base_url="http://127.0.0.1:9876/v1",
        )
        duplicate = json.loads(json.dumps(base))
        duplicate["providers"].append(
            {
                "name": "Second",
                "base_url": "https://second.example/v1/responses",
                "api_key": "",
                "models": [dict(base["providers"][0]["models"][0])],
            }
        )
        with self.assertRaises(ManagerError):
            manager.save_state(duplicate)
        for url, message in (
            ("ftp://example.com/v1/responses", "http"),
            ("https://user:pass@example.com/v1/responses", "用户名"),
            ("https://example.com/v1/responses?x=1", "查询"),
            ("not a url", "http"),
            ("https://example.com/v1", "Responses API"),
            ("http://127.0.0.1:9876/v1/responses", "指回"),
        ):
            payload = json.loads(json.dumps(base))
            payload["providers"][0]["base_url"] = url
            self._attach_valid_verifications(payload, manager=manager)
            with self.assertRaises(ManagerError) as raised:
                manager.save_state(payload)
            self.assertIn(message, str(raised.exception))
        bad_modality = json.loads(json.dumps(base))
        bad_modality["providers"][0]["models"][0]["modality"] = "audio"
        with self.assertRaises(ManagerError):
            manager.save_state(bad_modality)
        bad_context = json.loads(json.dumps(base))
        bad_context["providers"][0]["models"][0]["context_window"] = 100
        with self.assertRaises(ManagerError):
            manager.save_state(bad_context)
        duplicate_codex_id = json.loads(json.dumps(base))
        duplicate_codex_id["providers"].append(
            {
                "name": "First",
                "base_url": "https://second.example/v1/responses",
                "api_key": "",
                "models": [
                    {
                        "id": "m2",
                        "display_name": "M1",
                        "context_window": 128000,
                        "modality": "text",
                    }
                ],
            }
        )
        self._attach_valid_verifications(
            duplicate_codex_id, manager=manager
        )
        with self.assertRaises(ManagerError) as raised:
            manager.save_state(duplicate_codex_id)
        self.assertIn("Codex 模型标识重复", str(raised.exception))

    def test_saved_upstream_key_can_be_replaced_and_cleared(self):
        state = self._save_imported_without_echoing_key()
        public = sanitized_state(state)
        public["providers"][0]["api_key"] = "replacement-key-5555"
        self._attach_valid_verifications(public)
        state = self.manager.save_state(public)
        self.assertEqual(state["providers"][0]["api_key"], "replacement-key-5555")

        public = sanitized_state(state)
        public["providers"][0]["clear_key"] = True
        self._attach_valid_verifications(public)
        state = self.manager.save_state(public)
        self.assertEqual(state["providers"][0]["api_key"], "")

    def test_startup_forced_tests_close_locally_exhausted_models(self):
        state = self._save_imported_without_echoing_key()
        public = self.manager.public_state(state)
        models = public["providers"][0]["models"]
        models[0]["token_quota"] = 0
        models[1]["token_quota"] = 100000
        models[0]["enabled"] = True
        models[1]["enabled"] = True
        public["active_model"] = "legacy-b"
        self.manager.save_state(public)
        usage_store = UsageStore(self.manager.data_dir / "usage.sqlite3")
        called = []

        def fake_probe(provider, model):
            called.append(model["id"])
            return {
                "ok": True,
                "status_code": 200,
                "message": "连接成功",
                "response": {"body": "{}"},
            }

        with patch(
            "codex_model_manager.relay.probe_upstream_model",
            side_effect=fake_probe,
        ):
            summary = self.manager.run_startup_tests(usage_store)
        self.assertEqual(called, ["legacy-b"])
        self.assertEqual(summary, {"total": 2, "passed": 1, "closed": 1})
        tested = self.manager.load_state()
        first, second = tested["providers"][0]["models"]
        self.assertFalse(first["enabled"])
        self.assertTrue(first["auto_disabled"])
        self.assertEqual(first["verification"]["status"], "no_quota")
        self.assertIn("额度", first["auto_disabled_reason"])
        self.assertTrue(second["enabled"])
        self.assertEqual(second["verification"]["status"], "passed")
        stale_ui = self.manager.public_state(tested)
        stale_ui["providers"][0]["models"][0]["enabled"] = True
        stale_ui["providers"][0]["models"][0]["verification"] = {
            "status": "pending",
            "message": "等待测试",
        }
        stale_saved = self.manager.save_state(stale_ui)
        preserved = stale_saved["providers"][0]["models"][0]
        self.assertFalse(preserved["enabled"])
        self.assertTrue(preserved["auto_disabled"])
        self.assertEqual(preserved["verification"]["status"], "no_quota")
        catalog = json.loads(self.models_path.read_text(encoding="utf-8"))
        self.assertEqual(
            [model["slug"] for model in catalog["models"]],
            ["「Legacy Upstream」Legacy B(纯文本)"],
        )

    def test_startup_forced_test_closes_upstream_quota_exhausted_model(self):
        self._save_imported_without_echoing_key()
        usage_store = UsageStore(self.manager.data_dir / "usage.sqlite3")

        def fake_probe(provider, model):
            if model["id"] == "legacy-a":
                return {
                    "ok": False,
                    "status_code": 402,
                    "message": "服务免费额度已耗尽",
                    "response": {"body": '{"error":{"message":"quota exhausted"}}'},
                }
            return {
                "ok": True,
                "status_code": 200,
                "message": "连接成功",
                "response": {"body": "{}"},
            }

        with patch(
            "codex_model_manager.relay.probe_upstream_model",
            side_effect=fake_probe,
        ):
            summary = self.manager.run_startup_tests(usage_store)
        self.assertEqual(summary["closed"], 1)
        state = self.manager.load_state()
        first = state["providers"][0]["models"][0]
        self.assertFalse(first["enabled"])
        self.assertTrue(first["auto_disabled"])
        self.assertEqual(first["verification"]["status"], "no_quota")
        self.assertEqual(len(usage_store.model_blocks()), 1)

    def test_export_and_import_model_configuration_including_api_keys(self):
        state = self._save_imported_without_echoing_key()
        public = self.manager.public_state(state)
        public["providers"][0]["models"][0]["token_quota"] = 50000
        public["active_model"] = "legacy-b"
        state = self.manager.save_state(public)
        provider = state["providers"][0]
        state["auto_dispatch"] = [
            {"provider_id": provider["id"], "model_id": "legacy-a"}
        ]
        state = self.manager.save_state(self.manager.public_state(state))

        exported = self.manager.export_configuration()
        self.assertEqual(exported["format"], "span-relay-config")
        self.assertEqual(exported["version"], 1)
        self.assertEqual(exported["providers"][0]["api_key"], "sk-legacy-secret-9876")
        self.assertEqual(
            exported["providers"][0]["models"][0]["token_quota"], 50000
        )
        self.assertEqual(len(exported["auto_dispatch"]), 1)

        imported_manager = ModelManager(
            self.root / "imported-codex", self.root / "imported-data"
        )
        imported = imported_manager.import_configuration(exported)
        self.assertEqual(
            imported["providers"][0]["api_key"], "sk-legacy-secret-9876"
        )
        self.assertEqual(
            [model["id"] for model in imported["providers"][0]["models"]],
            ["legacy-a", "legacy-b"],
        )
        self.assertEqual(
            imported["providers"][0]["models"][0]["verification"]["status"],
            "pending",
        )
        self.assertEqual(len(imported["auto_dispatch"]), 1)
        self.assertEqual(
            imported_manager.load_state()["providers"][0]["api_key"],
            "sk-legacy-secret-9876",
        )
        self.assertEqual(
            stat.S_IMODE(imported_manager.state_path.stat().st_mode), 0o600
        )

        def fake_probe(provider, model):
            return {
                "ok": True,
                "status_code": 200,
                "message": "连接成功",
                "response": {"body": "{}"},
            }

        imported_usage = UsageStore(
            imported_manager.data_dir / "usage.sqlite3"
        )
        with patch(
            "codex_model_manager.relay.probe_upstream_model",
            side_effect=fake_probe,
        ):
            summary = imported_manager.run_startup_tests(imported_usage)
        self.assertEqual(summary, {"total": 2, "passed": 2, "closed": 0})
        tested = imported_manager.load_state()
        self.assertEqual(tested["active_model"], "legacy-b")
        self.assertEqual(
            [
                model["verification"]["status"]
                for model in tested["providers"][0]["models"]
            ],
            ["passed", "passed"],
        )
        self.assertTrue(
            all(
                model["enabled"]
                for model in tested["providers"][0]["models"]
            )
        )

    def test_import_preserves_disabled_models_and_clears_blank_keys(self):
        self._save_imported_without_echoing_key()
        exported = self.manager.export_configuration()
        exported["providers"][0]["api_key"] = ""
        exported["providers"][0]["models"][0]["enabled"] = False
        exported["providers"][0]["models"][1]["enabled"] = True
        usage_store = UsageStore(self.manager.data_dir / "usage.sqlite3")

        def fake_probe(provider, model):
            return {
                "ok": True,
                "status_code": 200,
                "message": "连接成功",
                "response": {"body": "{}"},
            }

        imported = self.manager.import_configuration(exported)
        provider = imported["providers"][0]
        self.assertEqual(provider["api_key"], "")
        self.assertEqual(
            [model["verification"]["status"] for model in provider["models"]],
            ["pending", "pending"],
        )
        with patch(
            "codex_model_manager.relay.probe_upstream_model",
            side_effect=fake_probe,
        ):
            summary = self.manager.run_startup_tests(usage_store)
        self.assertEqual(summary, {"total": 2, "passed": 2, "closed": 0})
        tested = self.manager.load_state()["providers"][0]["models"]
        self.assertFalse(tested[0]["enabled"])
        self.assertFalse(tested[0]["auto_disabled"])
        self.assertEqual(tested[0]["verification"]["status"], "passed")
        self.assertNotIn("activate_on_pass", tested[0]["verification"])
        self.assertTrue(tested[1]["enabled"])

        # A quota-closed model is still part of the enabled configuration. Export
        # it as enabled so a fresh import with reset quotas can test it again.
        internal = self.manager.load_state()
        closed = internal["providers"][0]["models"][1]
        closed["enabled"] = False
        closed["auto_disabled"] = True
        closed["auto_disabled_reason"] = "Token 可用额度已归零"
        internal["active_model"] = None
        self.manager._write_state(internal)
        re_exported = self.manager.export_configuration()
        self.assertTrue(re_exported["providers"][0]["models"][1]["enabled"])

    def test_auto_dispatch_is_a_system_provider_model_with_ordered_routes(self):
        state = self._save_imported_without_echoing_key()
        provider = state["providers"][0]
        public = self.manager.public_state(state)
        public["auto_dispatch"] = [
            {"provider_id": provider["id"], "model_id": "legacy-b"},
            {"provider_id": provider["id"], "model_id": "legacy-a"},
        ]
        public["active_model"] = AUTO_DISPATCH_ID
        state = self.manager.save_state(public)
        self.assertEqual(
            state["auto_dispatch"],
            [
                {"provider_id": provider["id"], "model_id": "legacy-b"},
                {"provider_id": provider["id"], "model_id": "legacy-a"},
            ],
        )
        self.assertEqual(state["active_model"], AUTO_DISPATCH_ID)
        self.manager.apply()
        catalog = json.loads(self.models_path.read_text(encoding="utf-8"))
        self.assertEqual(
            catalog["models"][0]["slug"],
            "「系统默认服务商」自动调度(图文)",
        )
        self.assertEqual(
            catalog["models"][0]["display_name"],
            catalog["models"][0]["slug"],
        )
        config = self.config_path.read_text(encoding="utf-8")
        self.assertIn(
            'model = "「系统默认服务商」自动调度(图文)"', config
        )

        invalid = self.manager.public_state(state)
        invalid["auto_dispatch"].append(
            {"provider_id": provider["id"], "model_id": "legacy-b"}
        )
        with self.assertRaises(ManagerError) as raised:
            self.manager.save_state(invalid)
        self.assertIn("不能重复", str(raised.exception))

    def test_model_token_quota_and_epoch_reset_preserve_verification(self):
        state = self._save_imported_without_echoing_key()
        public = self.manager.public_state(state)
        model = public["providers"][0]["models"][0]
        original_epoch = model["quota_epoch"]
        model["token_quota"] = 1000
        state = self.manager.save_state(public)
        first_epoch = state["providers"][0]["models"][0]["quota_epoch"]
        self.assertNotEqual(first_epoch, original_epoch)
        self.assertEqual(
            state["providers"][0]["models"][0]["verification"]["status"],
            "passed",
        )

        public = self.manager.public_state(state)
        public["providers"][0]["models"][0]["token_quota"] = 2000
        state = self.manager.save_state(public)
        second_epoch = state["providers"][0]["models"][0]["quota_epoch"]
        self.assertNotEqual(second_epoch, first_epoch)

        public = self.manager.public_state(state)
        public["providers"][0]["models"][0]["reset_quota"] = True
        state = self.manager.save_state(public)
        third_epoch = state["providers"][0]["models"][0]["quota_epoch"]
        self.assertNotEqual(third_epoch, second_epoch)
        self.assertEqual(
            state["providers"][0]["models"][0]["token_quota"], 2000
        )


if __name__ == "__main__":
    unittest.main()
