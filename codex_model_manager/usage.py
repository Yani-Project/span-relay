from __future__ import annotations

import json
import os
import sqlite3
import threading
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional


MAX_JSON_RESPONSE_BYTES = 16 * 1024 * 1024
MAX_RESPONSE_CAPTURE_BYTES = 4 * 1024 * 1024
MAX_SSE_LINE_BYTES = 2 * 1024 * 1024
MAX_RECENT_PAGE_SIZE = 50
RECENT_RECORD_LIMIT = MAX_RECENT_PAGE_SIZE
MAX_CONVERSATION_TEXT_CHARS = 1_000_000


def _nonnegative_int(value: Any) -> int:
    if isinstance(value, bool):
        return 0
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return 0
    return max(0, min(parsed, 10**15))


def _first_token_value(source: Dict[str, Any], *keys: str) -> int:
    for key in keys:
        if key in source and source[key] is not None:
            return _nonnegative_int(source[key])
    return 0


def normalize_usage(usage: Dict[str, Any]) -> Dict[str, int]:
    """Normalize Responses API and legacy token usage field names."""
    input_tokens = _first_token_value(
        usage, "input_tokens", "prompt_tokens"
    )
    output_tokens = _first_token_value(
        usage, "output_tokens", "completion_tokens"
    )
    total_tokens = _first_token_value(usage, "total_tokens")
    if total_tokens == 0:
        total_tokens = input_tokens + output_tokens

    input_details = usage.get("input_tokens_details")
    if not isinstance(input_details, dict):
        input_details = usage.get("prompt_tokens_details")
    if not isinstance(input_details, dict):
        input_details = {}
    output_details = usage.get("output_tokens_details")
    if not isinstance(output_details, dict):
        output_details = usage.get("completion_tokens_details")
    if not isinstance(output_details, dict):
        output_details = {}

    return {
        "input_tokens": input_tokens,
        "cached_input_tokens": (
            _first_token_value(input_details, "cached_tokens")
            if "cached_tokens" in input_details
            else _first_token_value(usage, "cached_input_tokens")
        ),
        "output_tokens": output_tokens,
        "reasoning_tokens": (
            _first_token_value(output_details, "reasoning_tokens")
            if "reasoning_tokens" in output_details
            else _first_token_value(usage, "reasoning_tokens")
        ),
        "total_tokens": total_tokens,
    }


def _content_to_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, dict):
        content_type = str(content.get("type") or "").lower()
        if "image" in content_type or "image_url" in content:
            return "[图片]"
        if content_type in ("input_file", "file"):
            filename = content.get("filename") or content.get("name") or ""
            return f"[文件{('：' + str(filename)) if filename else ''}]"
        text = content.get("text")
        if isinstance(text, str):
            return text
        refusal = content.get("refusal")
        if isinstance(refusal, str):
            return refusal
        return ""
    if isinstance(content, list):
        parts = [
            _content_to_text(part)
            for part in content
        ]
        return "\n".join(part for part in parts if part)
    return ""


def extract_request_messages(payload: Any) -> List[Dict[str, str]]:
    """Extract visible conversation messages from a Responses API request."""
    if not isinstance(payload, dict):
        return []
    raw_input = payload.get("input")
    items: List[Any]
    if isinstance(raw_input, list):
        items = raw_input
    elif raw_input is None:
        items = []
    else:
        items = [raw_input]
    messages: List[Dict[str, str]] = []
    for item in items:
        if isinstance(item, str):
            if item:
                messages.append({"role": "user", "content": item})
            continue
        if not isinstance(item, dict):
            continue
        item_type = str(item.get("type") or "").lower()
        if item_type in ("reasoning", "reasoning_summary"):
            continue
        if item_type.endswith("_output") or item_type == "function_call_output":
            output = item.get("output")
            content = _content_to_text(output)
            if not content and isinstance(output, (dict, list)):
                content = json.dumps(output, ensure_ascii=False)
            if content:
                messages.append({"role": "tool", "content": content})
            continue
        if item_type.endswith("_call") or item_type == "function_call":
            name = str(item.get("name") or item_type)
            arguments = (
                item.get("arguments")
                or item.get("input")
                or item.get("action")
                or ""
            )
            if not isinstance(arguments, str):
                arguments = json.dumps(arguments, ensure_ascii=False)
            content = f"调用工具：{name}"
            if arguments:
                content += f"\n{arguments}"
            messages.append({"role": "assistant", "content": content})
            continue
        role = str(item.get("role") or "user").lower()
        if role not in ("user", "assistant", "system", "developer", "tool"):
            role = "user"
        content = _content_to_text(item.get("content"))
        if not content and isinstance(item.get("text"), str):
            content = item["text"]
        if content:
            messages.append({"role": role, "content": content})
    return messages


def extract_response_text(response: Any) -> str:
    """Extract visible final text and tool calls from a Responses object."""
    if not isinstance(response, dict):
        return ""
    if isinstance(response.get("output_text"), str) and response["output_text"]:
        return response["output_text"]
    parts: List[str] = []
    output = response.get("output")
    if isinstance(output, list):
        for item in output:
            if not isinstance(item, dict):
                continue
            item_type = str(item.get("type") or "").lower()
            if item_type == "reasoning":
                continue
            if item_type == "function_call":
                name = str(item.get("name") or "function")
                arguments = item.get("arguments") or ""
                if not isinstance(arguments, str):
                    arguments = json.dumps(arguments, ensure_ascii=False)
                parts.append(f"调用工具：{name}" + (f"\n{arguments}" if arguments else ""))
                continue
            text = _content_to_text(item.get("content"))
            if not text and isinstance(item.get("text"), str):
                text = item["text"]
            if text:
                parts.append(text)
    return "\n\n".join(part for part in parts if part)


def bound_conversation_messages(
    messages: List[Dict[str, str]],
    limit: int = MAX_CONVERSATION_TEXT_CHARS,
) -> tuple:
    bounded: List[Dict[str, str]] = []
    remaining = limit
    for message in messages:
        if remaining <= 0:
            return bounded, True
        role = str(message.get("role") or "user")
        content = str(message.get("content") or "")
        if len(content) > remaining:
            content = content[:remaining] + "\n…（内容已截断）"
            remaining = 0
            truncated = True
        else:
            remaining -= len(content)
            truncated = False
        bounded.append({"role": role, "content": content})
        if truncated:
            return bounded, True
    return bounded, False


class UsageCapture:
    """Extract token usage and visible response text from JSON or SSE."""

    def __init__(self, content_type: str = "", streaming: bool = False) -> None:
        self.content_type = str(content_type or "")
        normalized_type = self.content_type.split(";", 1)[0].strip().lower()
        self.streaming = streaming or normalized_type == "text/event-stream"
        self.usage: Optional[Dict[str, int]] = None
        self.terminal_type = ""
        self._response_text: str = ""
        self._stream_deltas: List[str] = []
        self._raw_body = bytearray()
        self._raw_body_truncated = False
        self._json_body = bytearray()
        self._pending = b""
        self._data_lines: List[bytes] = []
        self._json_too_large = False
        self._finished = False

    def feed(self, chunk: bytes) -> None:
        if not chunk or self._finished:
            return
        available_raw = MAX_RESPONSE_CAPTURE_BYTES - len(self._raw_body)
        if len(chunk) > available_raw:
            self._raw_body.extend(chunk[: max(0, available_raw)])
            self._raw_body_truncated = True
        else:
            self._raw_body.extend(chunk)
        if self.streaming:
            self._feed_sse(chunk)
            return
        available = MAX_JSON_RESPONSE_BYTES - len(self._json_body)
        if len(chunk) > available:
            self._json_body.extend(chunk[: max(0, available)])
            self._json_too_large = True
            return
        self._json_body.extend(chunk)

    def finish(self) -> Dict[str, Any]:
        if self._finished:
            return self._result()
        self._finished = True
        if self.streaming:
            if self._pending:
                self._pending += b"\n"
                self._consume_sse_lines()
            self._flush_sse_event()
        elif self._json_body and not self._json_too_large:
            try:
                payload = json.loads(bytes(self._json_body).decode("utf-8"))
            except (UnicodeDecodeError, ValueError):
                payload = None
            self._inspect_payload(payload)
        self._json_body.clear()
        return self._result()

    def response_text(self) -> str:
        return self._response_text or "".join(self._stream_deltas)

    def response_body(self) -> str:
        return bytes(self._raw_body).decode("utf-8", errors="replace")

    def response_body_truncated(self) -> bool:
        return self._raw_body_truncated

    def _result(self) -> Dict[str, Any]:
        return {
            "usage": self.usage,
            "terminal_type": self.terminal_type,
            "json_too_large": self._json_too_large,
            "response_text": self.response_text(),
            "response_body": self.response_body(),
            "response_body_truncated": self._raw_body_truncated,
            "content_type": self.content_type,
        }

    def _feed_sse(self, chunk: bytes) -> None:
        self._pending += chunk
        self._consume_sse_lines()
        if len(self._pending) > MAX_SSE_LINE_BYTES:
            self._pending = b""
            self._data_lines = []

    def _consume_sse_lines(self) -> None:
        while b"\n" in self._pending:
            line, self._pending = self._pending.split(b"\n", 1)
            self._consume_sse_line(line.rstrip(b"\r"))

    def _consume_sse_line(self, line: bytes) -> None:
        if not line:
            self._flush_sse_event()
            return
        if line.startswith(b"data:"):
            value = line[5:]
            if value.startswith(b" "):
                value = value[1:]
            self._data_lines.append(value)

    def _flush_sse_event(self) -> None:
        if not self._data_lines:
            return
        raw = b"\n".join(self._data_lines)
        self._data_lines = []
        if not raw.strip() or raw.strip() == b"[DONE]":
            return
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return
        self._inspect_payload(payload)

    def _inspect_payload(self, payload: Any) -> None:
        if isinstance(payload, list):
            for item in payload:
                self._inspect_payload(item)
            return
        if not isinstance(payload, dict):
            return
        event_type = payload.get("type")
        if isinstance(event_type, str) and event_type:
            if event_type == "response.output_text.delta":
                delta = payload.get("delta")
                if isinstance(delta, str):
                    self._stream_deltas.append(delta)
            if event_type in (
                "response.completed",
                "response.incomplete",
                "response.failed",
            ):
                self.terminal_type = event_type
            elif event_type.startswith("response."):
                nested_response = payload.get("response")
                if isinstance(nested_response, dict) and isinstance(
                    nested_response.get("usage"), dict
                ):
                    self.usage = normalize_usage(nested_response["usage"])

        candidates = [payload]
        nested_response = payload.get("response")
        if isinstance(nested_response, dict):
            candidates.append(nested_response)
        message = payload.get("message")
        if isinstance(message, dict):
            candidates.append(message)
        for candidate in candidates:
            usage = candidate.get("usage")
            if isinstance(usage, dict):
                self.usage = normalize_usage(usage)
                break
        for candidate in candidates:
            response_text = extract_response_text(candidate)
            if response_text:
                self._response_text = response_text
                break


class UsageStore:
    """Persistent per-model token usage ledger backed by SQLite."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._lock = threading.RLock()
        self._schema_ready = False

    def _connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            os.chmod(str(self.path.parent), 0o700)
        except OSError:
            pass
        connection = sqlite3.connect(str(self.path), timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout = 10000")
        return connection

    def _ensure_schema(self, connection: sqlite3.Connection) -> None:
        if self._schema_ready:
            return
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS usage_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                provider_id TEXT NOT NULL,
                provider_name TEXT NOT NULL,
                model_id TEXT NOT NULL,
                model_name TEXT NOT NULL,
                codex_model_id TEXT NOT NULL,
                quota_epoch TEXT NOT NULL DEFAULT '',
                outcome TEXT NOT NULL,
                http_status INTEGER,
                request_id TEXT NOT NULL,
                input_tokens INTEGER NOT NULL,
                cached_input_tokens INTEGER NOT NULL,
                output_tokens INTEGER NOT NULL,
                reasoning_tokens INTEGER NOT NULL,
                total_tokens INTEGER NOT NULL,
                usage_found INTEGER NOT NULL,
                duration_ms INTEGER NOT NULL,
                stream INTEGER NOT NULL,
                request_messages TEXT NOT NULL DEFAULT '[]',
                response_text TEXT NOT NULL DEFAULT '',
                conversation_truncated INTEGER NOT NULL DEFAULT 0,
                request_body TEXT NOT NULL DEFAULT '',
                response_body TEXT NOT NULL DEFAULT '',
                response_content_type TEXT NOT NULL DEFAULT ''
            )
            """
        )
        columns = {
            row["name"]
            for row in connection.execute(
                "PRAGMA table_info(usage_records)"
            ).fetchall()
        }
        if "quota_epoch" not in columns:
            connection.execute(
                "ALTER TABLE usage_records "
                "ADD COLUMN quota_epoch TEXT NOT NULL DEFAULT ''"
            )
        if "request_messages" not in columns:
            connection.execute(
                "ALTER TABLE usage_records "
                "ADD COLUMN request_messages TEXT NOT NULL DEFAULT '[]'"
            )
        if "response_text" not in columns:
            connection.execute(
                "ALTER TABLE usage_records "
                "ADD COLUMN response_text TEXT NOT NULL DEFAULT ''"
            )
        if "conversation_truncated" not in columns:
            connection.execute(
                "ALTER TABLE usage_records "
                "ADD COLUMN conversation_truncated INTEGER NOT NULL DEFAULT 0"
            )
        if "request_body" not in columns:
            connection.execute(
                "ALTER TABLE usage_records "
                "ADD COLUMN request_body TEXT NOT NULL DEFAULT ''"
            )
        if "response_body" not in columns:
            connection.execute(
                "ALTER TABLE usage_records "
                "ADD COLUMN response_body TEXT NOT NULL DEFAULT ''"
            )
        if "response_content_type" not in columns:
            connection.execute(
                "ALTER TABLE usage_records "
                "ADD COLUMN response_content_type TEXT NOT NULL DEFAULT ''"
            )
        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_usage_records_created_at
            ON usage_records(created_at)
            """
        )
        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_usage_records_quota_epoch
            ON usage_records(provider_id, model_id, quota_epoch)
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS model_blocks (
                provider_id TEXT NOT NULL,
                model_id TEXT NOT NULL,
                quota_epoch TEXT NOT NULL,
                blocked_at TEXT NOT NULL,
                reason TEXT NOT NULL,
                PRIMARY KEY (provider_id, model_id, quota_epoch)
            )
            """
        )
        existing_tables = {
            row["name"]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        quota_counters_existed = "quota_counters" in existing_tables
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS quota_counters (
                provider_id TEXT NOT NULL,
                model_id TEXT NOT NULL,
                quota_epoch TEXT NOT NULL,
                used_tokens INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (provider_id, model_id, quota_epoch)
            )
            """
        )
        if not quota_counters_existed:
            # One-time migration: preserve quota consumption already recorded
            # in the usage ledger before counters became independent.
            connection.execute(
                """
                INSERT INTO quota_counters (
                    provider_id, model_id, quota_epoch, used_tokens, updated_at
                )
                SELECT provider_id, model_id, quota_epoch,
                       SUM(total_tokens), MAX(created_at)
                FROM usage_records
                WHERE quota_epoch <> '' AND total_tokens > 0
                GROUP BY provider_id, model_id, quota_epoch
                """
            )
        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_usage_records_model
            ON usage_records(provider_id, model_id)
            """
        )
        connection.commit()
        self._schema_ready = True
        try:
            os.chmod(str(self.path), 0o600)
        except OSError:
            pass

    def record(
        self,
        *,
        provider_id: str,
        provider_name: str,
        model_id: str,
        model_name: str,
        codex_model_id: str,
        outcome: str,
        http_status: Optional[int],
        usage: Optional[Dict[str, int]],
        duration_ms: int,
        stream: bool,
        request_id: str = "",
        quota_epoch: str = "",
        request_messages: Optional[List[Dict[str, str]]] = None,
        response_text: str = "",
        request_body: str = "",
        response_body: str = "",
        response_content_type: str = "",
        conversation_truncated: bool = False,
        created_at: Optional[str] = None,
    ) -> None:
        normalized = (
            normalize_usage(usage)
            if isinstance(usage, dict)
            else {
                "input_tokens": 0,
                "cached_input_tokens": 0,
                "output_tokens": 0,
                "reasoning_tokens": 0,
                "total_tokens": 0,
            }
        )
        timestamp = created_at or datetime.now(timezone.utc).isoformat(
            timespec="seconds"
        ).replace("+00:00", "Z")
        bounded_messages, request_truncated = bound_conversation_messages(
            request_messages or []
        )
        stored_response_text = str(response_text or "")
        response_truncated = False
        if len(stored_response_text) > MAX_CONVERSATION_TEXT_CHARS:
            stored_response_text = (
                stored_response_text[:MAX_CONVERSATION_TEXT_CHARS]
                + "\n…（内容已截断）"
            )
            response_truncated = True
        stored_request_body = str(request_body or "")
        stored_response_body = str(response_body or "")
        request_body_truncated = (
            len(stored_request_body) > MAX_CONVERSATION_TEXT_CHARS
        )
        if request_body_truncated:
            stored_request_body = (
                stored_request_body[:MAX_CONVERSATION_TEXT_CHARS]
                + "\n…（内容已截断）"
            )
        response_body_truncated = (
            len(stored_response_body) > MAX_CONVERSATION_TEXT_CHARS
        )
        if response_body_truncated:
            stored_response_body = (
                stored_response_body[:MAX_CONVERSATION_TEXT_CHARS]
                + "\n…（内容已截断）"
            )
        stored_truncated = bool(
            conversation_truncated
            or request_truncated
            or response_truncated
            or request_body_truncated
            or response_body_truncated
        )
        with self._lock:
            connection = self._connect()
            try:
                self._ensure_schema(connection)
                connection.execute(
                    """
                    INSERT INTO usage_records (
                        created_at, provider_id, provider_name, model_id,
                        model_name, codex_model_id, quota_epoch, outcome, http_status,
                        request_id, input_tokens, cached_input_tokens,
                        output_tokens, reasoning_tokens, total_tokens,
                        usage_found, duration_ms, stream, request_messages,
                        response_text, conversation_truncated, request_body,
                        response_body, response_content_type
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        timestamp,
                        str(provider_id or ""),
                        str(provider_name or ""),
                        str(model_id or ""),
                        str(model_name or ""),
                        str(codex_model_id or ""),
                        str(quota_epoch or ""),
                        str(outcome or "unknown"),
                        http_status,
                        str(request_id or "")[:300],
                        normalized["input_tokens"],
                        normalized["cached_input_tokens"],
                        normalized["output_tokens"],
                        normalized["reasoning_tokens"],
                        normalized["total_tokens"],
                        int(usage is not None),
                        max(0, int(duration_ms)),
                        int(bool(stream)),
                        json.dumps(bounded_messages, ensure_ascii=False),
                        stored_response_text,
                        int(stored_truncated),
                        stored_request_body,
                        stored_response_body,
                        str(response_content_type or "")[:200],
                    ),
                )
                if quota_epoch and normalized["total_tokens"] > 0:
                    connection.execute(
                        """
                        INSERT INTO quota_counters (
                            provider_id, model_id, quota_epoch,
                            used_tokens, updated_at
                        ) VALUES (?, ?, ?, ?, ?)
                        ON CONFLICT(provider_id, model_id, quota_epoch)
                        DO UPDATE SET
                            used_tokens = quota_counters.used_tokens
                                          + excluded.used_tokens,
                            updated_at = excluded.updated_at
                        """,
                        (
                            str(provider_id or ""),
                            str(model_id or ""),
                            str(quota_epoch),
                            normalized["total_tokens"],
                            timestamp,
                        ),
                    )
                connection.commit()
            finally:
                connection.close()

    def quota_usage(self) -> Dict[tuple, int]:
        if not self.path.is_file():
            return {}
        with self._lock:
            connection = self._connect()
            try:
                self._ensure_schema(connection)
                rows = connection.execute(
                    """
                    SELECT provider_id, model_id, quota_epoch, used_tokens
                    FROM quota_counters
                    """
                ).fetchall()
                return {
                    (
                        row["provider_id"],
                        row["model_id"],
                        row["quota_epoch"],
                    ): int(row["used_tokens"] or 0)
                    for row in rows
                }
            finally:
                connection.close()

    def block_model(
        self,
        provider_id: str,
        model_id: str,
        quota_epoch: str,
        reason: str,
    ) -> None:
        blocked_at = datetime.now(timezone.utc).isoformat(
            timespec="seconds"
        ).replace("+00:00", "Z")
        with self._lock:
            connection = self._connect()
            try:
                self._ensure_schema(connection)
                connection.execute(
                    """
                    INSERT INTO model_blocks (
                        provider_id, model_id, quota_epoch, blocked_at, reason
                    ) VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(provider_id, model_id, quota_epoch)
                    DO UPDATE SET blocked_at = excluded.blocked_at,
                                  reason = excluded.reason
                    """,
                    (
                        str(provider_id or ""),
                        str(model_id or ""),
                        str(quota_epoch or ""),
                        blocked_at,
                        str(reason or "上游无可用额度")[:300],
                    ),
                )
                connection.commit()
            finally:
                connection.close()

    def model_blocks(self) -> Dict[tuple, Dict[str, str]]:
        if not self.path.is_file():
            return {}
        with self._lock:
            connection = self._connect()
            try:
                self._ensure_schema(connection)
                rows = connection.execute(
                    """
                    SELECT provider_id, model_id, quota_epoch, blocked_at, reason
                    FROM model_blocks
                    """
                ).fetchall()
                return {
                    (
                        row["provider_id"],
                        row["model_id"],
                        row["quota_epoch"],
                    ): {
                        "blocked_at": row["blocked_at"],
                        "reason": row["reason"],
                    }
                    for row in rows
                }
            finally:
                connection.close()

    def clear_model_block(
        self, provider_id: str, model_id: str, quota_epoch: str
    ) -> None:
        if not self.path.is_file():
            return
        with self._lock:
            connection = self._connect()
            try:
                self._ensure_schema(connection)
                connection.execute(
                    """
                    DELETE FROM model_blocks
                    WHERE provider_id = ? AND model_id = ? AND quota_epoch = ?
                    """,
                    (
                        str(provider_id or ""),
                        str(model_id or ""),
                        str(quota_epoch or ""),
                    ),
                )
                connection.commit()
            finally:
                connection.close()

    def conversation(self, record_id: int) -> Optional[Dict[str, Any]]:
        if not self.path.is_file():
            return None
        with self._lock:
            connection = self._connect()
            try:
                self._ensure_schema(connection)
                row = connection.execute(
                    """
                    SELECT
                        id, created_at, provider_name, model_id, model_name,
                        codex_model_id, outcome, http_status, input_tokens,
                        output_tokens, total_tokens, duration_ms,
                        request_messages, response_text,
                        conversation_truncated, request_body, response_body,
                        response_content_type
                    FROM usage_records WHERE id = ?
                    """,
                    (int(record_id),),
                ).fetchone()
            finally:
                connection.close()
        if row is None:
            return None
        try:
            request_messages = json.loads(row["request_messages"] or "[]")
        except (TypeError, ValueError):
            request_messages = []
        if not isinstance(request_messages, list):
            request_messages = []
        return {
            "id": int(row["id"]),
            "created_at": row["created_at"],
            "provider_name": row["provider_name"],
            "model_id": row["model_id"],
            "model_name": row["model_name"],
            "codex_model_id": row["codex_model_id"],
            "outcome": row["outcome"],
            "http_status": row["http_status"],
            "input_tokens": int(row["input_tokens"]),
            "output_tokens": int(row["output_tokens"]),
            "total_tokens": int(row["total_tokens"]),
            "duration_ms": int(row["duration_ms"]),
            "request_messages": request_messages,
            "response_text": str(row["response_text"] or ""),
            "request_body": str(row["request_body"] or ""),
            "response_body": str(row["response_body"] or ""),
            "response_content_type": str(
                row["response_content_type"] or ""
            ),
            "truncated": bool(row["conversation_truncated"]),
        }

    def clear(self) -> int:
        """Delete usage history without resetting quota usage or blocks."""
        if not self.path.is_file():
            return 0
        with self._lock:
            connection = self._connect()
            try:
                self._ensure_schema(connection)
                deleted = int(
                    connection.execute(
                        "SELECT COUNT(*) FROM usage_records"
                    ).fetchone()[0]
                )
                connection.execute("DELETE FROM usage_records")
                connection.execute(
                    "DELETE FROM sqlite_sequence WHERE name = 'usage_records'"
                )
                connection.commit()
                return deleted
            finally:
                connection.close()

    def today_totals(
        self, timezone_offset_minutes: Optional[int] = None
    ) -> Dict[str, int]:
        if timezone_offset_minutes is None:
            current_offset = datetime.now().astimezone().utcoffset()
            timezone_offset_minutes = int(
                (current_offset.total_seconds() if current_offset else 0) // 60
            )
        timezone_offset_minutes = max(
            -840, min(840, int(timezone_offset_minutes))
        )
        local_tz = timezone(timedelta(minutes=timezone_offset_minutes))
        now_local = datetime.now(timezone.utc).astimezone(local_tz)
        start_local = datetime.combine(
            now_local.date(), time.min, tzinfo=local_tz
        )
        end_local = start_local + timedelta(days=1)
        lower = start_local.astimezone(timezone.utc).isoformat(
            timespec="seconds"
        ).replace("+00:00", "Z")
        upper = end_local.astimezone(timezone.utc).isoformat(
            timespec="seconds"
        ).replace("+00:00", "Z")
        result = {"requests": 0, "total_tokens": 0}
        if not self.path.is_file():
            return result
        with self._lock:
            connection = self._connect()
            try:
                self._ensure_schema(connection)
                row = connection.execute(
                    """
                    SELECT
                        COUNT(*) AS requests,
                        COALESCE(SUM(total_tokens), 0) AS total_tokens
                    FROM usage_records
                    WHERE created_at >= ? AND created_at < ?
                    """,
                    (lower, upper),
                ).fetchone()
                return {
                    "requests": int(row["requests"] or 0),
                    "total_tokens": int(row["total_tokens"] or 0),
                }
            finally:
                connection.close()

    @staticmethod
    def _empty_summary(
        days: Optional[int],
        start_date: Optional[str],
        end_date: Optional[str],
        timezone_offset_minutes: int,
        model_name: str = "",
        page_size: int = MAX_RECENT_PAGE_SIZE,
    ) -> Dict[str, Any]:
        return {
            "range_days": days,
            "range": {
                "start_date": start_date,
                "end_date": end_date,
                "timezone_offset_minutes": timezone_offset_minutes,
            },
            "filters": {
                "model_name": model_name,
            },
            "totals": {
                "requests": 0,
                "successful_requests": 0,
                "failed_requests": 0,
                "usage_requests": 0,
                "input_tokens": 0,
                "cached_input_tokens": 0,
                "output_tokens": 0,
                "reasoning_tokens": 0,
                "total_tokens": 0,
            },
            "daily": [],
            "models": [],
            "recent": [],
            "recent_pagination": {
                "page": 1,
                "page_size": page_size,
                "total": 0,
                "total_pages": 0,
                "has_previous": False,
                "has_next": False,
            },
        }

    def summary(
        self,
        days: Optional[int] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        timezone_offset_minutes: int = 0,
        model_name: Optional[str] = None,
        page: int = 1,
        page_size: int = MAX_RECENT_PAGE_SIZE,
    ) -> Dict[str, Any]:
        if days is not None:
            days = max(1, int(days))
        timezone_offset_minutes = max(
            -840, min(840, int(timezone_offset_minutes))
        )
        normalized_model_name = str(model_name or "").strip()
        if len(normalized_model_name) > 200:
            raise ValueError("模型名称筛选条件不能超过 200 个字符")
        if int(page) < 1:
            raise ValueError("页码必须是正整数")
        page = int(page)
        if int(page_size) < 1:
            raise ValueError("每页记录数必须是正整数")
        page_size = min(int(page_size), MAX_RECENT_PAGE_SIZE)
        local_tz = timezone(
            timedelta(minutes=timezone_offset_minutes)
        )
        local_modifier = f"{timezone_offset_minutes:+d} minutes"
        explicit_start: Optional[date] = None
        explicit_end: Optional[date] = None
        if start_date is not None or end_date is not None:
            if not start_date or not end_date:
                raise ValueError("开始日期和结束日期必须同时提供")
            explicit_start = date.fromisoformat(start_date)
            explicit_end = date.fromisoformat(end_date)
            if explicit_start > explicit_end:
                raise ValueError("开始日期不能晚于结束日期")
        if not self.path.is_file():
            return self._empty_summary(
                days,
                explicit_start.isoformat() if explicit_start else start_date,
                explicit_end.isoformat() if explicit_end else end_date,
                timezone_offset_minutes,
                normalized_model_name,
                page_size,
            )

        conditions: List[str] = []
        parameters: List[Any] = []
        fill_start: Optional[date] = None
        fill_end: Optional[date] = None
        now_local = datetime.now(timezone.utc).astimezone(local_tz)
        if explicit_start is not None and explicit_end is not None:
            utc_start = datetime.combine(
                explicit_start, time.min, tzinfo=local_tz
            ).astimezone(timezone.utc)
            utc_end = datetime.combine(
                explicit_end + timedelta(days=1),
                time.min,
                tzinfo=local_tz,
            ).astimezone(timezone.utc)
            conditions.append("created_at >= ?")
            conditions.append("created_at < ?")
            parameters.extend(
                [
                    utc_start.isoformat(timespec="seconds").replace(
                        "+00:00", "Z"
                    ),
                    utc_end.isoformat(timespec="seconds").replace(
                        "+00:00", "Z"
                    ),
                ]
            )
            fill_start = explicit_start
            fill_end = explicit_end
        elif days is not None:
            cutoff = datetime.now(timezone.utc) - timedelta(days=days)
            conditions.append("created_at >= ?")
            parameters.append(
                cutoff.isoformat(timespec="seconds").replace("+00:00", "Z")
            )
            fill_start = cutoff.astimezone(local_tz).date()
            fill_end = now_local.date()
        if normalized_model_name:
            escaped_model = (
                normalized_model_name.replace("\\", "\\\\")
                .replace("%", "\\%")
                .replace("_", "\\_")
            )
            pattern = f"%{escaped_model}%"
            conditions.append(
                """
                EXISTS (
                    SELECT 1 FROM usage_records AS matched
                    WHERE matched.provider_id = usage_records.provider_id
                      AND matched.model_id = usage_records.model_id
                      AND (
                          matched.model_id = ?
                          OR matched.model_id LIKE ? ESCAPE '\\'
                          OR matched.model_name LIKE ? ESCAPE '\\'
                          OR matched.codex_model_id LIKE ? ESCAPE '\\'
                      )
                )
                """
            )
            parameters.extend(
                [
                    normalized_model_name,
                    pattern,
                    pattern,
                    pattern,
                ]
            )
        where = (
            " WHERE " + " AND ".join(f"({item})" for item in conditions)
            if conditions
            else ""
        )

        with self._lock:
            connection = self._connect()
            try:
                self._ensure_schema(connection)
                totals_row = connection.execute(
                    f"""
                    SELECT
                        COUNT(*) AS requests,
                        COALESCE(SUM(CASE WHEN http_status BETWEEN 200 AND 299
                            THEN 1 ELSE 0 END), 0) AS successful_requests,
                        COALESCE(SUM(CASE WHEN http_status IS NULL
                            OR http_status NOT BETWEEN 200 AND 299
                            THEN 1 ELSE 0 END), 0) AS failed_requests,
                        COALESCE(SUM(usage_found), 0) AS usage_requests,
                        COALESCE(SUM(input_tokens), 0) AS input_tokens,
                        COALESCE(SUM(cached_input_tokens), 0) AS cached_input_tokens,
                        COALESCE(SUM(output_tokens), 0) AS output_tokens,
                        COALESCE(SUM(reasoning_tokens), 0) AS reasoning_tokens,
                        COALESCE(SUM(total_tokens), 0) AS total_tokens
                    FROM usage_records{where}
                    """,
                    parameters,
                ).fetchone()
                totals = {
                    key: int(totals_row[key] or 0) for key in totals_row.keys()
                }

                daily_rows = connection.execute(
                    f"""
                    SELECT
                        date(created_at, ?) AS local_date,
                        COUNT(*) AS requests,
                        COALESCE(SUM(CASE WHEN http_status BETWEEN 200 AND 299
                            THEN 1 ELSE 0 END), 0) AS successful_requests,
                        COALESCE(SUM(CASE WHEN http_status IS NULL
                            OR http_status NOT BETWEEN 200 AND 299
                            THEN 1 ELSE 0 END), 0) AS failed_requests,
                        COALESCE(SUM(input_tokens), 0) AS input_tokens,
                        COALESCE(SUM(output_tokens), 0) AS output_tokens,
                        COALESCE(SUM(total_tokens), 0) AS total_tokens
                    FROM usage_records{where}
                    GROUP BY local_date
                    ORDER BY local_date
                    """,
                    [local_modifier, *parameters],
                ).fetchall()
                daily_by_date = {
                    row["local_date"]: {
                        "date": row["local_date"],
                        "requests": int(row["requests"]),
                        "successful_requests": int(
                            row["successful_requests"]
                        ),
                        "failed_requests": int(row["failed_requests"]),
                        "input_tokens": int(row["input_tokens"]),
                        "output_tokens": int(row["output_tokens"]),
                        "total_tokens": int(row["total_tokens"]),
                    }
                    for row in daily_rows
                }
                if fill_start is None or fill_end is None:
                    if daily_rows:
                        fill_start = date.fromisoformat(daily_rows[0]["local_date"])
                        fill_end = date.fromisoformat(daily_rows[-1]["local_date"])
                daily: List[Dict[str, Any]] = []
                if fill_start is not None and fill_end is not None:
                    if (fill_end - fill_start).days <= 3660:
                        cursor_date = fill_start
                        while cursor_date <= fill_end:
                            day_key = cursor_date.isoformat()
                            daily.append(
                                daily_by_date.get(
                                    day_key,
                                    {
                                        "date": day_key,
                                        "requests": 0,
                                        "successful_requests": 0,
                                        "failed_requests": 0,
                                        "input_tokens": 0,
                                        "output_tokens": 0,
                                        "total_tokens": 0,
                                    },
                                )
                            )
                            cursor_date += timedelta(days=1)
                    else:
                        daily = list(daily_by_date.values())

                model_rows = connection.execute(
                    f"""
                    SELECT
                        provider_id,
                        model_id,
                        MAX(id) AS latest_id,
                        COUNT(*) AS requests,
                        COALESCE(SUM(CASE WHEN http_status BETWEEN 200 AND 299
                            THEN 1 ELSE 0 END), 0) AS successful_requests,
                        COALESCE(SUM(CASE WHEN http_status IS NULL
                            OR http_status NOT BETWEEN 200 AND 299
                            THEN 1 ELSE 0 END), 0) AS failed_requests,
                        COALESCE(SUM(input_tokens), 0) AS input_tokens,
                        COALESCE(SUM(cached_input_tokens), 0) AS cached_input_tokens,
                        COALESCE(SUM(output_tokens), 0) AS output_tokens,
                        COALESCE(SUM(reasoning_tokens), 0) AS reasoning_tokens,
                        COALESCE(SUM(total_tokens), 0) AS total_tokens,
                        MAX(created_at) AS last_used_at
                    FROM usage_records{where}
                    GROUP BY provider_id, model_id
                    ORDER BY total_tokens DESC, requests DESC, last_used_at DESC
                    """,
                    parameters,
                ).fetchall()
                models = []
                for row in model_rows:
                    latest = connection.execute(
                        """
                        SELECT provider_name, model_name, codex_model_id
                        FROM usage_records WHERE id = ?
                        """,
                        (row["latest_id"],),
                    ).fetchone()
                    models.append(
                        {
                            "provider_id": row["provider_id"],
                            "provider_name": latest["provider_name"],
                            "model_id": row["model_id"],
                            "model_name": latest["model_name"],
                            "codex_model_id": latest["codex_model_id"],
                            "requests": int(row["requests"]),
                            "successful_requests": int(row["successful_requests"]),
                            "failed_requests": int(row["failed_requests"]),
                            "input_tokens": int(row["input_tokens"]),
                            "cached_input_tokens": int(row["cached_input_tokens"]),
                            "output_tokens": int(row["output_tokens"]),
                            "reasoning_tokens": int(row["reasoning_tokens"]),
                            "total_tokens": int(row["total_tokens"]),
                            "last_used_at": row["last_used_at"],
                        }
                    )

                recent_total = int(
                    connection.execute(
                        f"SELECT COUNT(*) FROM usage_records{where}",
                        parameters,
                    ).fetchone()[0]
                    or 0
                )
                total_pages = (
                    (recent_total + page_size - 1) // page_size
                    if recent_total
                    else 0
                )
                current_page = min(page, max(1, total_pages))
                offset = (current_page - 1) * page_size
                recent_rows = connection.execute(
                    f"""
                    SELECT
                        id, created_at, provider_name, model_id, model_name,
                        codex_model_id, outcome, http_status, input_tokens,
                        output_tokens, total_tokens, duration_ms, stream,
                        usage_found, conversation_truncated,
                        CASE WHEN response_text <> ''
                                  OR request_messages NOT IN ('', '[]')
                                  OR request_body <> ''
                                  OR response_body <> ''
                             THEN 1 ELSE 0 END AS has_conversation
                    FROM usage_records{where}
                    ORDER BY id DESC LIMIT ? OFFSET ?
                    """,
                    [*parameters, page_size, offset],
                ).fetchall()
                recent = [
                    {
                        "id": int(row["id"]),
                        "created_at": row["created_at"],
                        "provider_name": row["provider_name"],
                        "model_id": row["model_id"],
                        "model_name": row["model_name"],
                        "codex_model_id": row["codex_model_id"],
                        "outcome": row["outcome"],
                        "http_status": row["http_status"],
                        "input_tokens": int(row["input_tokens"]),
                        "output_tokens": int(row["output_tokens"]),
                        "total_tokens": int(row["total_tokens"]),
                        "duration_ms": int(row["duration_ms"]),
                        "stream": bool(row["stream"]),
                        "usage_found": bool(row["usage_found"]),
                        "has_conversation": bool(row["has_conversation"]),
                        "conversation_truncated": bool(
                            row["conversation_truncated"]
                        ),
                    }
                    for row in recent_rows
                ]
            finally:
                connection.close()
        result_start = (
            daily[0]["date"]
            if daily
            else (
                explicit_start.isoformat()
                if explicit_start
                else start_date
            )
        )
        result_end = (
            daily[-1]["date"]
            if daily
            else (
                explicit_end.isoformat()
                if explicit_end
                else end_date
            )
        )
        return {
            "range_days": days,
            "range": {
                "start_date": result_start,
                "end_date": result_end,
                "timezone_offset_minutes": timezone_offset_minutes,
            },
            "filters": {
                "model_name": normalized_model_name,
            },
            "totals": totals,
            "daily": daily,
            "models": models,
            "recent": recent,
            "recent_pagination": {
                "page": current_page,
                "page_size": page_size,
                "total": recent_total,
                "total_pages": total_pages,
                "has_previous": current_page > 1,
                "has_next": current_page < total_pages,
            },
        }


def attach_quota_status(
    public_state: Dict[str, Any], usage_store: UsageStore
) -> Dict[str, Any]:
    """Attach derived quota information to a public manager state.

    The configured limit and epoch stay in state.json. Actual consumption is
    always derived from the usage ledger so concurrent requests cannot lose
    counter updates.
    """
    used_by_epoch = usage_store.quota_usage()
    blocks = usage_store.model_blocks()
    for provider in public_state.get("providers", []):
        provider_id = str(provider.get("id") or "")
        for model in provider.get("models", []):
            model_id = str(model.get("id") or "")
            quota_epoch = str(model.get("quota_epoch") or "")
            key = (provider_id, model_id, quota_epoch)
            used_tokens = int(used_by_epoch.get(key, 0))
            limit = model.get("token_quota")
            block = blocks.get(key)
            remaining = None
            if isinstance(limit, int):
                remaining = max(0, limit - used_tokens)
            blocked_reason = str(block.get("reason") or "") if block else ""
            exhausted = blocked_reason != "" or remaining == 0
            model["quota_used_tokens"] = used_tokens
            model["quota_remaining_tokens"] = remaining
            model["quota_exhausted"] = exhausted
            model["quota_blocked_reason"] = blocked_reason
            if blocked_reason:
                model["quota_status"] = "blocked"
            elif exhausted:
                model["quota_status"] = "exhausted"
            elif remaining is None:
                model["quota_status"] = "unlimited"
            else:
                model["quota_status"] = "available"
    return public_state
