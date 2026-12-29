import json
import sqlite3
import stat
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from codex_model_manager.usage import (
    UsageCapture,
    UsageStore,
    attach_quota_status,
    extract_request_messages,
    normalize_usage,
)


class UsageCaptureTests(unittest.TestCase):
    def test_normalizes_responses_and_legacy_usage_fields(self):
        self.assertEqual(
            normalize_usage(
                {
                    "input_tokens": 120,
                    "input_tokens_details": {"cached_tokens": 30},
                    "output_tokens": 45,
                    "output_tokens_details": {"reasoning_tokens": 12},
                    "total_tokens": 165,
                }
            ),
            {
                "input_tokens": 120,
                "cached_input_tokens": 30,
                "output_tokens": 45,
                "reasoning_tokens": 12,
                "total_tokens": 165,
            },
        )
        self.assertEqual(
            normalize_usage(
                {
                    "prompt_tokens": 9,
                    "completion_tokens": 4,
                }
            ),
            {
                "input_tokens": 9,
                "cached_input_tokens": 0,
                "output_tokens": 4,
                "reasoning_tokens": 0,
                "total_tokens": 13,
            },
        )

    def test_extracts_usage_from_chunked_sse_final_event(self):
        capture = UsageCapture("text/event-stream; charset=utf-8")
        event = (
            'event: response.completed\n'
            'data: {"type":"response.completed","response":{"usage":'
            '{"input_tokens":12,"input_tokens_details":{"cached_tokens":3},'
            '"output_tokens":5,"output_tokens_details":{"reasoning_tokens":2},'
            '"total_tokens":17},"output":[{"type":"message","role":"assistant",'
            '"content":[{"type":"output_text","text":"流式完成"}]}]}}\n\n'
            'data: [DONE]\n\n'
        ).encode("utf-8")
        for index in range(0, len(event), 7):
            capture.feed(event[index : index + 7])
        result = capture.finish()
        self.assertEqual(result["terminal_type"], "response.completed")
        self.assertEqual(
            result["usage"],
            {
                "input_tokens": 12,
                "cached_input_tokens": 3,
                "output_tokens": 5,
                "reasoning_tokens": 2,
                "total_tokens": 17,
            },
        )
        self.assertEqual(result["response_text"], "流式完成")
        self.assertIn("event: response.completed", result["response_body"])
        self.assertEqual(result["content_type"], "text/event-stream; charset=utf-8")

    def test_extracts_usage_from_json_response(self):
        capture = UsageCapture("application/json")
        capture.feed(
            json.dumps(
                {
                    "id": "resp_1",
                    "usage": {
                        "input_tokens": 20,
                        "output_tokens": 8,
                        "total_tokens": 28,
                    },
                    "output": [
                        {
                            "type": "message",
                            "role": "assistant",
                            "content": [
                                {"type": "output_text", "text": "普通回复"}
                            ],
                        }
                    ],
                }
            ).encode("utf-8")
        )
        result = capture.finish()
        self.assertEqual(result["usage"]["total_tokens"], 28)
        self.assertEqual(result["response_text"], "普通回复")
        self.assertEqual(
            json.loads(result["response_body"])["output"][0]["content"][0][
                "text"
            ],
            "普通回复",
        )

    def test_extracts_visible_request_messages_without_system_instructions(self):
        messages = extract_request_messages(
            {
                "instructions": "内部系统说明，不应出现在对话内容中",
                "input": [
                    {
                        "type": "message",
                        "role": "user",
                        "content": [
                            {"type": "input_text", "text": "帮我检查项目"},
                            {"type": "input_image", "image_url": "data:..."},
                        ],
                    },
                    {
                        "type": "message",
                        "role": "assistant",
                        "content": [
                            {"type": "output_text", "text": "我先看一下。"}
                        ],
                    },
                    {
                        "type": "function_call",
                        "name": "shell",
                        "arguments": '{"cmd":"pwd"}',
                    },
                    {
                        "type": "function_call_output",
                        "output": "/tmp/project",
                    },
                ],
            }
        )
        self.assertEqual(
            messages,
            [
                {"role": "user", "content": "帮我检查项目\n[图片]"},
                {"role": "assistant", "content": "我先看一下。"},
                {"role": "assistant", "content": '调用工具：shell\n{"cmd":"pwd"}'},
                {"role": "tool", "content": "/tmp/project"},
            ],
        )


class UsageStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.store = UsageStore(self.root / "private" / "usage.sqlite3")

    def tearDown(self):
        self.temp.cleanup()

    def _record(
        self,
        *,
        model_id="model-a",
        model_name="Model A",
        outcome="completed",
        http_status=200,
        usage=None,
        created_at=None,
        quota_epoch="",
        request_messages=None,
        response_text="",
        request_body="",
        response_body="",
        response_content_type="",
    ):
        self.store.record(
            provider_id="provider-a",
            provider_name="Provider A",
            model_id=model_id,
            model_name=model_name,
            codex_model_id=f"「Provider A」{model_name}(纯文本)",
            outcome=outcome,
            http_status=http_status,
            usage=usage,
            duration_ms=123,
            stream=False,
            request_id="upstream-request",
            quota_epoch=quota_epoch,
            created_at=created_at,
            request_messages=request_messages,
            response_text=response_text,
            request_body=request_body,
            response_body=response_body,
            response_content_type=response_content_type,
        )

    def test_records_and_aggregates_tokens_per_model(self):
        now = datetime.now(timezone.utc)
        self._record(
            usage={
                "input_tokens": 100,
                "cached_input_tokens": 20,
                "output_tokens": 40,
                "reasoning_tokens": 10,
                "total_tokens": 140,
            },
            created_at=(now - timedelta(hours=2)).isoformat().replace(
                "+00:00", "Z"
            ),
        )
        self._record(
            model_name="Model A Renamed",
            usage={
                "input_tokens": 50,
                "cached_input_tokens": 5,
                "output_tokens": 10,
                "reasoning_tokens": 2,
                "total_tokens": 60,
            },
            created_at=(now - timedelta(hours=1)).isoformat().replace(
                "+00:00", "Z"
            ),
        )
        self._record(
            model_id="model-b",
            model_name="Model B",
            outcome="upstream_error",
            http_status=402,
            usage=None,
            created_at=now.isoformat().replace("+00:00", "Z"),
        )

        summary = self.store.summary()
        self.assertEqual(summary["totals"]["requests"], 3)
        self.assertEqual(summary["totals"]["successful_requests"], 2)
        self.assertEqual(summary["totals"]["failed_requests"], 1)
        self.assertEqual(summary["totals"]["usage_requests"], 2)
        self.assertEqual(summary["totals"]["input_tokens"], 150)
        self.assertEqual(summary["totals"]["cached_input_tokens"], 25)
        self.assertEqual(summary["totals"]["output_tokens"], 50)
        self.assertEqual(summary["totals"]["reasoning_tokens"], 12)
        self.assertEqual(summary["totals"]["total_tokens"], 200)
        self.assertEqual(len(summary["models"]), 2)
        model_a = next(
            item for item in summary["models"] if item["model_id"] == "model-a"
        )
        self.assertEqual(model_a["model_name"], "Model A Renamed")
        self.assertEqual(model_a["requests"], 2)
        self.assertEqual(model_a["total_tokens"], 200)
        self.assertEqual(
            summary["recent"][0]["outcome"], "upstream_error"
        )
        self.assertEqual(
            stat.S_IMODE(self.store.path.stat().st_mode), 0o600
        )

    def test_time_range_filters_records(self):
        now = datetime.now(timezone.utc)
        self._record(
            model_id="old-model",
            usage={
                "input_tokens": 1,
                "cached_input_tokens": 0,
                "output_tokens": 1,
                "reasoning_tokens": 0,
                "total_tokens": 2,
            },
            created_at=(now - timedelta(days=10)).isoformat().replace(
                "+00:00", "Z"
            ),
        )
        self._record(
            model_id="recent-model",
            usage={
                "input_tokens": 4,
                "cached_input_tokens": 0,
                "output_tokens": 3,
                "reasoning_tokens": 0,
                "total_tokens": 7,
            },
            created_at=now.isoformat().replace("+00:00", "Z"),
        )
        self.assertEqual(self.store.summary()["totals"]["requests"], 2)
        recent = self.store.summary(7)
        self.assertEqual(recent["totals"]["requests"], 1)
        self.assertEqual(recent["models"][0]["model_id"], "recent-model")
        self.assertEqual(recent["totals"]["total_tokens"], 7)

    def test_stores_conversation_and_exposes_it_for_recent_call(self):
        self._record(
            usage={
                "input_tokens": 5,
                "cached_input_tokens": 0,
                "output_tokens": 3,
                "reasoning_tokens": 0,
                "total_tokens": 8,
            },
            request_messages=[
                {"role": "user", "content": "你好，请介绍一下项目"},
                {"role": "assistant", "content": "你想了解哪部分？"},
            ],
            response_text="这是一个本地模型桥接项目。",
            request_body='{"input":"你好，请介绍一下项目","model":"model-a"}',
            response_body='{"output_text":"这是一个本地模型桥接项目。"}',
            response_content_type="application/json",
        )
        recent = self.store.summary()["recent"][0]
        self.assertTrue(recent["has_conversation"])
        record_id = recent["id"]
        conversation = self.store.conversation(record_id)
        self.assertEqual(
            conversation["request_messages"],
            [
                {"role": "user", "content": "你好，请介绍一下项目"},
                {"role": "assistant", "content": "你想了解哪部分？"},
            ],
        )
        self.assertEqual(
            conversation["response_text"], "这是一个本地模型桥接项目。"
        )
        self.assertEqual(
            conversation["request_body"],
            '{"input":"你好，请介绍一下项目","model":"model-a"}',
        )
        self.assertEqual(
            conversation["response_body"],
            '{"output_text":"这是一个本地模型桥接项目。"}',
        )
        self.assertEqual(
            conversation["response_content_type"], "application/json"
        )
        self.assertFalse(conversation["truncated"])
        self.store.clear()
        self.assertIsNone(self.store.conversation(record_id))

    def test_quota_usage_and_upstream_block_are_derived_from_ledger(self):
        self._record(
            usage={
                "input_tokens": 7,
                "cached_input_tokens": 0,
                "output_tokens": 5,
                "reasoning_tokens": 0,
                "total_tokens": 12,
            },
            quota_epoch="epoch-1",
        )
        self.assertEqual(
            self.store.quota_usage()[("provider-a", "model-a", "epoch-1")],
            12,
        )
        self.store.block_model(
            "provider-a", "model-a", "epoch-1", "上游额度耗尽"
        )
        public = {
            "providers": [
                {
                    "id": "provider-a",
                    "models": [
                        {
                            "id": "model-a",
                            "token_quota": 10,
                            "quota_epoch": "epoch-1",
                        }
                    ],
                }
            ]
        }
        attach_quota_status(public, self.store)
        model = public["providers"][0]["models"][0]
        self.assertEqual(model["quota_used_tokens"], 12)
        self.assertEqual(model["quota_remaining_tokens"], 0)
        self.assertTrue(model["quota_exhausted"])
        self.assertEqual(model["quota_status"], "blocked")
        self.assertEqual(model["quota_blocked_reason"], "上游额度耗尽")

    def test_filters_by_local_calendar_date_and_returns_daily_buckets(self):
        for created_at, total_tokens in (
            ("2026-12-27T15:59:59Z", 2),
            ("2026-12-27T16:00:00Z", 3),
            ("2026-12-28T01:00:00Z", 4),
        ):
            self._record(
                usage={
                    "input_tokens": total_tokens - 1,
                    "cached_input_tokens": 0,
                    "output_tokens": 1,
                    "reasoning_tokens": 0,
                    "total_tokens": total_tokens,
                },
                created_at=created_at,
            )
        summary = self.store.summary(
            start_date="2026-12-27",
            end_date="2026-12-28",
            timezone_offset_minutes=480,
        )
        self.assertEqual(summary["totals"]["requests"], 3)
        self.assertEqual(summary["totals"]["total_tokens"], 9)
        self.assertEqual(
            summary["range"],
            {
                "start_date": "2026-12-27",
                "end_date": "2026-12-28",
                "timezone_offset_minutes": 480,
            },
        )
        self.assertEqual(
            [
                (item["date"], item["requests"], item["total_tokens"])
                for item in summary["daily"]
            ],
            [
                ("2026-12-27", 1, 2),
                ("2026-12-28", 2, 7),
            ],
        )

        one_day = self.store.summary(
            start_date="2026-12-28",
            end_date="2026-12-28",
            timezone_offset_minutes=480,
        )
        self.assertEqual(one_day["totals"]["requests"], 2)
        self.assertEqual(one_day["totals"]["total_tokens"], 7)
        self.assertEqual(len(one_day["daily"]), 1)

        filled = self.store.summary(
            start_date="2026-12-26",
            end_date="2026-12-28",
            timezone_offset_minutes=480,
        )
        self.assertEqual(
            [item["requests"] for item in filled["daily"]], [0, 1, 2]
        )

    def test_filters_by_model_name_across_summary_and_recent_calls(self):
        self._record(
            model_id="model-a",
            model_name="Legacy Chat",
            usage={
                "input_tokens": 6,
                "cached_input_tokens": 0,
                "output_tokens": 4,
                "reasoning_tokens": 0,
                "total_tokens": 10,
            },
            created_at="2026-12-27T10:00:00Z",
        )
        self._record(
            model_id="model-a",
            model_name="Alpha Renamed",
            usage={
                "input_tokens": 3,
                "cached_input_tokens": 0,
                "output_tokens": 2,
                "reasoning_tokens": 0,
                "total_tokens": 5,
            },
            created_at="2026-12-28T10:00:00Z",
        )
        self._record(
            model_id="model-b",
            model_name="Beta Chat",
            usage={
                "input_tokens": 12,
                "cached_input_tokens": 0,
                "output_tokens": 8,
                "reasoning_tokens": 0,
                "total_tokens": 20,
            },
            created_at="2026-12-28T11:00:00Z",
        )

        renamed = self.store.summary(model_name="Renamed")
        self.assertEqual(renamed["filters"]["model_name"], "Renamed")
        self.assertEqual(renamed["totals"]["requests"], 2)
        self.assertEqual(renamed["totals"]["total_tokens"], 15)
        self.assertEqual(
            [(item["date"], item["requests"], item["total_tokens"])
             for item in renamed["daily"]],
            [("2026-12-27", 1, 10), ("2026-12-28", 1, 5)],
        )
        self.assertEqual(len(renamed["models"]), 1)
        self.assertEqual(renamed["models"][0]["model_id"], "model-a")
        self.assertEqual(renamed["models"][0]["model_name"], "Alpha Renamed")
        self.assertEqual(len(renamed["recent"]), 2)
        self.assertTrue(
            all(item["model_id"] == "model-a" for item in renamed["recent"])
        )
        self.assertEqual(renamed["recent_pagination"]["total"], 2)

        beta = self.store.summary(model_name="beta")
        self.assertEqual(beta["totals"]["requests"], 1)
        self.assertEqual(beta["totals"]["total_tokens"], 20)
        self.assertEqual(
            [item["model_id"] for item in beta["models"]], ["model-b"]
        )
        by_model_id = self.store.summary(model_name="model-b")
        self.assertEqual(by_model_id["totals"]["requests"], 1)
        self.assertEqual(by_model_id["recent"][0]["model_id"], "model-b")

        empty = self.store.summary(model_name="不存在的模型")
        self.assertEqual(empty["totals"]["requests"], 0)
        self.assertEqual(empty["models"], [])
        self.assertEqual(empty["recent"], [])
        self.assertEqual(empty["recent_pagination"]["total"], 0)
        self.assertEqual(empty["recent_pagination"]["total_pages"], 0)
        self.assertEqual(self.store.summary()["totals"]["requests"], 3)

        with self.assertRaises(ValueError):
            self.store.summary(model_name="x" * 201)

    def test_recent_calls_are_paginated_without_a_record_limit(self):
        usage = {
            "input_tokens": 1,
            "cached_input_tokens": 0,
            "output_tokens": 0,
            "reasoning_tokens": 0,
            "total_tokens": 1,
        }
        for _index in range(125):
            self._record(usage=usage, created_at="2026-12-28T12:00:00Z")

        first = self.store.summary()
        self.assertEqual(first["totals"]["requests"], 125)
        self.assertEqual(
            first["recent_pagination"],
            {
                "page": 1,
                "page_size": 50,
                "total": 125,
                "total_pages": 3,
                "has_previous": False,
                "has_next": True,
            },
        )
        self.assertEqual(
            [item["id"] for item in first["recent"]],
            list(range(125, 75, -1)),
        )

        second = self.store.summary(page=2)
        self.assertEqual(second["recent_pagination"]["page"], 2)
        self.assertTrue(second["recent_pagination"]["has_previous"])
        self.assertTrue(second["recent_pagination"]["has_next"])
        self.assertEqual(
            [item["id"] for item in second["recent"]],
            list(range(75, 25, -1)),
        )

        third = self.store.summary(page=3)
        self.assertEqual(len(third["recent"]), 25)
        self.assertEqual(
            [item["id"] for item in third["recent"]],
            list(range(25, 0, -1)),
        )
        self.assertFalse(third["recent_pagination"]["has_next"])

        beyond = self.store.summary(page=99)
        self.assertEqual(beyond["recent_pagination"]["page"], 3)
        self.assertEqual(
            [item["id"] for item in beyond["recent"]],
            list(range(25, 0, -1)),
        )

        smaller_page = self.store.summary(page=2, page_size=20)
        self.assertEqual(smaller_page["recent_pagination"]["page_size"], 20)
        self.assertEqual(smaller_page["recent_pagination"]["total_pages"], 7)
        self.assertEqual(len(smaller_page["recent"]), 20)
        self.assertEqual(smaller_page["recent"][0]["id"], 105)
        self.assertEqual(smaller_page["recent"][-1]["id"], 86)

        capped = self.store.summary(page_size=500)
        self.assertEqual(capped["recent_pagination"]["page_size"], 50)
        self.assertEqual(len(capped["recent"]), 50)

        with self.assertRaises(ValueError):
            self.store.summary(page=0)
        with self.assertRaises(ValueError):
            self.store.summary(page_size=0)

    def test_today_totals_counts_only_current_local_day(self):
        now = datetime.now(timezone.utc)
        self._record(
            usage={
                "input_tokens": 2,
                "cached_input_tokens": 0,
                "output_tokens": 1,
                "reasoning_tokens": 0,
                "total_tokens": 3,
            },
            created_at=now.isoformat(timespec="seconds").replace(
                "+00:00", "Z"
            ),
        )
        self._record(
            usage={
                "input_tokens": 4,
                "cached_input_tokens": 0,
                "output_tokens": 1,
                "reasoning_tokens": 0,
                "total_tokens": 5,
            },
            created_at=(now - timedelta(days=2)).isoformat(
                timespec="seconds"
            ).replace("+00:00", "Z"),
        )
        self.assertEqual(
            self.store.today_totals(0),
            {"requests": 1, "total_tokens": 3},
        )
        empty = UsageStore(self.root / "missing" / "usage.sqlite3")
        self.assertEqual(
            empty.today_totals(0),
            {"requests": 0, "total_tokens": 0},
        )

    def test_clear_removes_usage_history_but_preserves_quota_state(self):
        usage = {
            "input_tokens": 8,
            "cached_input_tokens": 1,
            "output_tokens": 4,
            "reasoning_tokens": 2,
            "total_tokens": 12,
        }
        self._record(usage=usage, quota_epoch="clear-epoch")
        self._record(usage=usage, quota_epoch="clear-epoch")
        self.store.block_model(
            "provider-a", "model-a", "clear-epoch", "上游无额度"
        )
        self.assertEqual(self.store.clear(), 2)
        summary = self.store.summary()
        self.assertEqual(summary["totals"]["requests"], 0)
        self.assertEqual(summary["totals"]["total_tokens"], 0)
        self.assertEqual(summary["models"], [])
        self.assertEqual(summary["recent"], [])
        self.assertEqual(
            self.store.quota_usage()[("provider-a", "model-a", "clear-epoch")],
            24,
        )
        self.assertIn(
            ("provider-a", "model-a", "clear-epoch"),
            self.store.model_blocks(),
        )

        self._record(usage=usage, quota_epoch="clear-epoch")
        restarted = self.store.summary()
        self.assertEqual(restarted["totals"]["requests"], 1)
        self.assertEqual(restarted["totals"]["total_tokens"], 12)
        self.assertEqual(
            self.store.quota_usage()[("provider-a", "model-a", "clear-epoch")],
            36,
        )

    def test_upgrade_backfills_quota_counters_from_existing_usage_ledger(self):
        self._record(
            usage={
                "input_tokens": 7,
                "cached_input_tokens": 0,
                "output_tokens": 5,
                "reasoning_tokens": 0,
                "total_tokens": 12,
            },
            quota_epoch="legacy-epoch",
        )
        connection = sqlite3.connect(str(self.store.path))
        try:
            connection.execute("DROP TABLE quota_counters")
            connection.commit()
        finally:
            connection.close()
        upgraded = UsageStore(self.store.path)
        self.assertEqual(
            upgraded.quota_usage()[("provider-a", "model-a", "legacy-epoch")],
            12,
        )
        self.assertEqual(upgraded.clear(), 1)
        self.assertEqual(
            upgraded.quota_usage()[("provider-a", "model-a", "legacy-epoch")],
            12,
        )


if __name__ == "__main__":
    unittest.main()
