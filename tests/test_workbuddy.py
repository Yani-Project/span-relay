import http.client
import json
import shutil
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from codex_model_manager.core import ModelManager, codex_model_identifier
from codex_model_manager.relay import create_relay_server
from codex_model_manager.usage import UsageStore
from codex_model_manager.workbuddy import build_workbuddy_provider


class FakeBridge:
    base_url = "http://127.0.0.1:51124/responses"

    def __init__(self, rows):
        self.rows = rows

    def request_json(self, path):
        return {"models": self.rows}


def workbuddy_provider():
    return {
        "id": "workbuddy",
        "name": "WorkBuddy",
        "kind": "workbuddy",
        "base_url": "http://127.0.0.1:51124/responses",
        "api_key": "fixture-workbuddy-token",
        "models": [
            {
                "id": "workbuddy-cn/test-model",
                "display_name": "国内版 · Test Model",
                "context_window": 128000,
                "modality": "text_image",
                "enabled": True,
                "token_quota": None,
            }
        ],
    }


class WorkBuddyProviderTests(unittest.TestCase):
    def test_catalog_maps_capabilities_and_keeps_duplicate_names_unique(self):
        bridge = FakeBridge(
            [
                {
                    "id": "same-a",
                    "name": "Same",
                    "contextWindow": 960000,
                    "supportsImages": True,
                },
                {
                    "id": "same-b",
                    "name": "Same",
                    "contextWindow": 128000,
                    "supportsImages": False,
                },
            ]
        )
        provider = build_workbuddy_provider(
            bridge, "fixture-token", ["cn"]
        )
        self.assertEqual(provider["kind"], "workbuddy")
        self.assertEqual(len(provider["models"]), 2)
        first, second = provider["models"]
        self.assertNotEqual(first["display_name"], second["display_name"])
        self.assertIn("same-b", second["display_name"])
        self.assertEqual(first["modality"], "text_image")
        self.assertEqual(second["modality"], "text")
        self.assertEqual(first["context_window"], 960000)

    @unittest.skipUnless(shutil.which("node"), "Node.js is needed")
    def test_web_search_tool_is_stripped_before_workbuddy_conversion(self):
        normalize = (
            Path(__file__).resolve().parents[1]
            / "codex_model_manager"
            / "workbuddy_bridge"
            / "normalize.mjs"
        ).as_uri()
        script = f"""
import {{ prepareRoutedRequest }} from {json.dumps(normalize)};
const routed = prepareRoutedRequest({{
  model: "workbuddy-cn/hy4.1-flash",
  instructions: "base",
  tools: [
    {{ type: "web_search" }},
    {{ type: "function", name: "shell", parameters: {{ type: "object" }} }}
  ],
  tool_choice: "auto"
}}, "hy4.1-flash");
let errorCode = "";
try {{
  prepareRoutedRequest({{
    model: "workbuddy-cn/hy4.1-flash",
    tools: [{{ type: "web_search" }}],
    tool_choice: {{ type: "web_search" }}
  }}, "hy4.1-flash");
}} catch (error) {{
  errorCode = error.code || "";
}}
console.log(JSON.stringify({{
  model: routed.model,
  tools: routed.tools.map((tool) => tool.type),
  instructions: routed.instructions,
  errorCode
}}));
"""
        completed = subprocess.run(
            ["node", "--input-type=module", "-e", script],
            check=True,
            capture_output=True,
            text=True,
            timeout=10,
        )
        result = json.loads(completed.stdout)
        self.assertEqual(result["model"], "hy4.1-flash")
        self.assertEqual(result["tools"], ["function"])
        self.assertIn("web_search is unavailable", result["instructions"])
        self.assertEqual(result["errorCode"], "unsupported_tool_choice")

    def test_user_cannot_modify_or_delete_workbuddy_provider(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manager = ModelManager(
                codex_home=root / "codex", data_dir=root / "data"
            )
            first = manager.save_state(
                {
                    "providers": [workbuddy_provider()],
                    "active_model": None,
                    "auto_dispatch": [],
                }
            )
            stored = next(
                provider
                for provider in first["providers"]
                if provider.get("kind") == "workbuddy"
            )
            self.assertTrue(
                manager.public_state(first)["providers"][0][
                    "read_only"
                ]
            )

            modified = {
                "providers": [
                    {
                        "id": stored["id"],
                        "name": "Hacked",
                        "kind": "workbuddy",
                        "base_url": stored["base_url"],
                        "api_key": "replacement",
                        "models": [
                            {
                                "id": "workbuddy-cn/test-model",
                                "display_name": "Hacked Model",
                                "context_window": 4096,
                                "modality": "text",
                                "enabled": False,
                                "token_quota": 1,
                            }
                        ],
                    }
                ],
                "active_model": None,
                "auto_dispatch": [],
            }
            second = manager.save_state(modified)
            current = next(
                provider
                for provider in second["providers"]
                if provider.get("kind") == "workbuddy"
            )
            self.assertEqual(current["name"], "WorkBuddy")
            self.assertEqual(current["api_key"], "fixture-workbuddy-token")
            self.assertEqual(
                current["models"][0]["id"], "workbuddy-cn/test-model"
            )
            self.assertFalse(current["models"][0]["enabled"])
            self.assertEqual(
                current["models"][0]["display_name"],
                "国内版 · Test Model",
            )
            self.assertEqual(
                current["models"][0]["context_window"], 128000
            )
            self.assertIsNone(current["models"][0]["token_quota"])
            self.assertEqual(len(current["models"]), 1)

            deleted = manager.save_state(
                {
                    "providers": [],
                    "active_model": None,
                    "auto_dispatch": [],
                }
            )
            self.assertTrue(
                any(
                    provider.get("kind") == "workbuddy"
                    for provider in deleted["providers"]
                )
            )

    def test_import_starts_bridge_and_syncs_models(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manager = ModelManager(
                codex_home=root / "codex", data_dir=root / "data"
            )
            with mock.patch(
                "codex_model_manager.workbuddy.available_workbuddy_regions",
                return_value=["cn"],
            ), mock.patch(
                "codex_model_manager.workbuddy.ensure_workbuddy_bridge",
                return_value=FakeBridge([]),
            ), mock.patch(
                "codex_model_manager.workbuddy.build_workbuddy_provider",
                return_value=workbuddy_provider(),
            ):
                state = manager.import_workbuddy()
            provider = next(
                provider
                for provider in state["providers"]
                if provider.get("kind") == "workbuddy"
            )
            self.assertEqual(len(provider["models"]), 1)
            self.assertEqual(
                provider["models"][0]["verification"]["status"],
                "pending",
            )

    def test_workbuddy_sync_preserves_user_disabled_models(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manager = ModelManager(
                codex_home=root / "codex", data_dir=root / "data"
            )
            with mock.patch(
                "codex_model_manager.workbuddy.available_workbuddy_regions",
                return_value=["cn"],
            ), mock.patch(
                "codex_model_manager.workbuddy.ensure_workbuddy_bridge",
                return_value=FakeBridge([]),
            ), mock.patch(
                "codex_model_manager.workbuddy.build_workbuddy_provider",
                return_value=workbuddy_provider(),
            ):
                first = manager.import_workbuddy()
                provider = next(
                    item
                    for item in first["providers"]
                    if item.get("kind") == "workbuddy"
                )
                provider["models"][0]["enabled"] = False
                manager.save_state(
                    {
                        "providers": first["providers"],
                        "active_model": None,
                        "auto_dispatch": [],
                    }
                )
                synced = manager.import_workbuddy()
            synced_provider = next(
                item
                for item in synced["providers"]
                if item.get("kind") == "workbuddy"
            )
            self.assertFalse(synced_provider["models"][0]["enabled"])

    def test_locked_workbuddy_model_accepts_signed_enable_verification(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manager = ModelManager(
                codex_home=root / "codex", data_dir=root / "data"
            )
            provider = workbuddy_provider()
            provider["models"][0]["enabled"] = False
            initial = manager.save_state(
                {
                    "providers": [provider],
                    "active_model": None,
                    "auto_dispatch": [],
                }
            )
            stored_provider = initial["providers"][0]
            stored_model = stored_provider["models"][0]
            self.assertEqual(stored_model["verification"]["status"], "pending")

            forged = manager.public_state(initial)
            forged["providers"][0]["models"][0]["enabled"] = True
            forged["providers"][0]["models"][0][
                "verification_token"
            ] = "v1.forged.token"
            forged_state = manager.save_state(forged)
            forged_model = forged_state["providers"][0]["models"][0]
            self.assertEqual(
                forged_model["verification"]["status"], "pending"
            )

            _, token = manager.issue_verification_token(
                stored_provider, stored_model
            )
            public = manager.public_state(initial)
            public["providers"][0]["models"][0]["enabled"] = True
            public["providers"][0]["models"][0][
                "verification_token"
            ] = token
            enabled = manager.save_state(public)
            enabled_model = enabled["providers"][0]["models"][0]
            self.assertTrue(enabled_model["enabled"])
            self.assertEqual(
                enabled_model["verification"]["status"], "passed"
            )

    def test_only_pending_startup_tests_skip_already_verified_models(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manager = ModelManager(
                codex_home=root / "codex", data_dir=root / "data"
            )
            provider = workbuddy_provider()
            second = dict(provider["models"][0])
            second.update(
                id="workbuddy-cn/pending-model",
                display_name="国内版 · Pending Model",
            )
            provider["models"].append(second)
            first_model = provider["models"][0]
            _, verification_token = manager.issue_verification_token(
                provider, first_model
            )
            first_model["enabled"] = True
            first_model["verification_token"] = verification_token
            second["enabled"] = True
            state = manager.save_state(
                {
                    "providers": [provider],
                    "active_model": first_model["id"],
                    "auto_dispatch": [],
                }
            )
            stored = state["providers"][0]["models"]
            self.assertEqual(stored[0]["verification"]["status"], "passed")
            self.assertEqual(stored[1]["verification"]["status"], "pending")

            called = []

            def fake_probe(_provider, model):
                called.append(model["id"])
                return {
                    "ok": True,
                    "status_code": 200,
                    "message": "连接成功",
                    "response": {"body": "{}"},
                }

            with mock.patch.object(
                manager, "ensure_workbuddy_bridges", return_value=None
            ), mock.patch(
                "codex_model_manager.relay.probe_upstream_model",
                side_effect=fake_probe,
            ):
                summary = manager.run_startup_tests(
                    UsageStore(root / "usage.sqlite3"),
                    only_pending=True,
                )
            self.assertEqual(called, ["workbuddy-cn/pending-model"])
            self.assertEqual(
                summary, {"total": 1, "passed": 1, "closed": 0}
            )

    def _relay_with_workbuddy(self, root):
        manager = ModelManager(
            codex_home=root / "codex", data_dir=root / "data"
        )
        provider = workbuddy_provider()
        model = provider["models"][0]
        _, verification_token = manager.issue_verification_token(
            provider, model
        )
        model["enabled"] = True
        model["verification_token"] = verification_token
        state = manager.save_state(
            {
                "active_model": model["id"],
                "providers": [provider],
            }
        )
        stored_provider = state["providers"][0]
        stored_model = stored_provider["models"][0]
        relay = create_relay_server(manager, port=0)
        thread = threading.Thread(
            target=relay.serve_forever, daemon=True
        )
        thread.start()
        return (
            manager,
            relay,
            thread,
            codex_model_identifier(stored_provider, stored_model),
        )

    def _post_relay(self, relay, codex_model_id):
        port = relay.server_address[1]
        connection = http.client.HTTPConnection(
            "127.0.0.1", port, timeout=3
        )
        connection.request(
            "POST",
            "/v1/responses",
            body=json.dumps(
                {"model": codex_model_id, "input": "hello"}
            ).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        response = connection.getresponse()
        body = json.loads(response.read().decode("utf-8"))
        status = response.status
        connection.close()
        return status, body

    def test_relay_returns_clear_error_when_workbuddy_environment_missing(self):
        with tempfile.TemporaryDirectory() as directory:
            manager, relay, thread, codex_id = self._relay_with_workbuddy(
                Path(directory)
            )
            try:
                with mock.patch(
                    "codex_model_manager.environment.detect_workbuddy_environment",
                    return_value={
                        "installed": False,
                        "logged_in": False,
                    },
                ):
                    status, body = self._post_relay(relay, codex_id)
            finally:
                relay.shutdown()
                relay.server_close()
                thread.join(timeout=2)
            self.assertEqual(status, 503)
            self.assertEqual(
                body["error"]["type"],
                "workbuddy_environment_unavailable",
            )
            self.assertIn(
                "未找到 WorkBuddy 相关环境",
                body["error"]["message"],
            )

    def test_relay_returns_clear_error_when_workbuddy_not_logged_in(self):
        with tempfile.TemporaryDirectory() as directory:
            manager, relay, thread, codex_id = self._relay_with_workbuddy(
                Path(directory)
            )
            try:
                with mock.patch(
                    "codex_model_manager.environment.detect_workbuddy_environment",
                    return_value={
                        "installed": True,
                        "logged_in": False,
                    },
                ):
                    status, body = self._post_relay(relay, codex_id)
            finally:
                relay.shutdown()
                relay.server_close()
                thread.join(timeout=2)
            self.assertEqual(status, 503)
            self.assertEqual(
                body["error"]["type"],
                "workbuddy_not_logged_in",
            )
            self.assertIn("WorkBuddy 未登录", body["error"]["message"])


if __name__ == "__main__":
    unittest.main()
