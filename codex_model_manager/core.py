from __future__ import annotations

import base64
import binascii
import copy
import hashlib
import hmac
import json
import os
import re
import shutil
import tempfile
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple
from urllib.parse import urlsplit


APP_VERSION = "0.18.14"
STATE_VERSION = 5
SERVICE_NAME = "Span Relay"
SERVICE_ID = "span_relay"
DEFAULT_RELAY_URL = "http://127.0.0.1:8787/v1"
AUTO_DISPATCH_ID = "__span_relay_auto_dispatch__"
AUTO_PROVIDER_ID = "system_default"
AUTO_PROVIDER_NAME = "系统默认服务商"
AUTO_MODEL_NAME = "自动调度"
MAX_PROVIDERS = 50
MAX_MODELS_PER_PROVIDER = 300
MAX_AUTO_DISPATCH_ROUTES = 300
MAX_TOKEN_QUOTA = 10**15
MAX_REQUEST_BYTES = 1024 * 1024
MAX_CONFIG_IMPORT_BYTES = 32 * 1024 * 1024

MODALITY_LABELS = {
    "text": "纯文本",
    "text_image": "图文",
}

MANAGED_BEGIN = "# >>> span-relay managed settings >>>"
MANAGED_END = "# <<< span-relay managed settings <<<"
LEGACY_MANAGED_BEGIN = "# >>> codex-model-manager managed settings >>>"
LEGACY_MANAGED_END = "# <<< codex-model-manager managed settings <<<"
LEGACY_MANAGED_PROVIDER_PREFIX = "codex_manager_"

ROOT_MANAGED_KEYS = {
    "model",
    "model_provider",
    "preferred_auth_method",
    "forced_login_method",
    "model_reasoning_effort",
    "show_raw_agent_reasoning",
    "suppress_unstable_features_warning",
    "model_catalog_json",
}

# These root keys override the selected provider or contradict the generated
# catalog. The original DeepSeek setup removes the same classes of conflicts.
ROOT_CONFLICT_KEYS = {
    "profile",
    "oss_provider",
    "openai_base_url",
    "model_context_window",
    "model_auto_compact_token_limit",
    "model_auto_compact_token_limit_scope",
    "base_instructions",
    "model_instructions_file",
    "compact_prompt",
    "experimental_compact_prompt_file",
    "service_tier",
    "model_verbosity",
    "model_reasoning_summary",
    "plan_mode_reasoning_effort",
    "experimental_use_unified_exec_tool",
}

GENERIC_INSTRUCTIONS = """You are Codex, a coding agent collaborating with the user in a shared workspace.

Inspect the relevant files and environment before making changes. Follow the user's instructions and any applicable AGENTS.md files. Use the available tools to complete authorized work, make focused edits, run relevant checks, and report the outcome accurately. Preserve unrelated user changes and never disclose credentials or other secrets. Continue until the requested task is handled or a concrete blocker is reached."""


class ManagerError(Exception):
    """An expected validation or configuration error."""


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _default_codex_home() -> Path:
    override = os.environ.get("CODEX_HOME")
    return Path(override).expanduser() if override else Path.home() / ".codex"


def _default_data_dir() -> Path:
    override = os.environ.get("SPAN_RELAY_HOME") or os.environ.get(
        "CODEX_MODEL_MANAGER_HOME"
    )
    if override:
        return Path(override).expanduser()
    return Path.home() / ".config" / "codex-model-manager"


def _toml_string(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def _atomic_write(path: Path, text: str, mode: int = 0o600) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        os.fchmod(fd, mode)
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(str(tmp_path), str(path))
        os.chmod(str(path), mode)
    except Exception:
        try:
            os.close(fd)
        except OSError:
            pass
        try:
            tmp_path.unlink()
        except OSError:
            pass
        raise


def _private_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(str(path), 0o700)


def _new_provider_id() -> str:
    return "u_" + uuid.uuid4().hex[:12]


def _key_hint(key: str) -> str:
    if not key:
        return ""
    if len(key) >= 8:
        return "••••" + key[-4:]
    return "••••已保存"


def _model_fingerprint(
    base_url: str, api_key: str, upstream_id: str
) -> str:
    payload = json.dumps(
        ["responses-v1", base_url, api_key, upstream_id],
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _validate_base_url(value: Any) -> str:
    if not isinstance(value, str):
        raise ManagerError("请求地址必须是字符串")
    url = value.strip()
    if not url:
        raise ManagerError("请求地址不能为空")
    if len(url) > 2048 or any(ord(ch) < 32 for ch in url):
        raise ManagerError("请求地址过长或包含控制字符")
    parsed = urlsplit(url)
    if parsed.scheme not in ("http", "https"):
        raise ManagerError("请求地址只支持 http:// 或 https://")
    if not parsed.hostname:
        raise ManagerError("请求地址缺少主机名")
    if parsed.username is not None or parsed.password is not None:
        raise ManagerError("请不要把用户名或密码写进请求地址，密钥应填写在 API Key 栏")
    if parsed.query or parsed.fragment:
        raise ManagerError("请求地址不能包含查询参数或 # 片段")
    try:
        _ = parsed.port
    except ValueError:
        raise ManagerError("请求地址的端口无效")
    return url.rstrip("/")


def _validate_responses_url(value: Any) -> str:
    url = _validate_base_url(value)
    if not urlsplit(url).path.rstrip("/").endswith("/responses"):
        raise ManagerError(
            "API Base URL 必须是完整的 Responses API 地址，并以 /responses 结尾"
        )
    return url


def _normalize_legacy_responses_url(value: Any) -> str:
    # Preserve legacy values for display. Strict validation happens only when
    # the user saves or tests the provider, so no path is silently appended.
    return _validate_base_url(value)


def _validate_api_key(value: Any) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ManagerError("API Key 必须是字符串")
    key = value.strip()
    if len(key) > 8192:
        raise ManagerError("API Key 过长")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in key):
        raise ManagerError("API Key 不能包含换行或控制字符")
    return key


def _validate_model(raw: Any, seen: set) -> Dict[str, Any]:
    if not isinstance(raw, dict):
        raise ManagerError("模型条目格式无效")
    model_id = raw.get("id")
    if not isinstance(model_id, str):
        raise ManagerError("模型标识必须是字符串")
    model_id = model_id.strip()
    if not model_id:
        raise ManagerError("模型标识不能为空")
    if len(model_id) > 200 or any(ch.isspace() or ord(ch) < 32 for ch in model_id):
        raise ManagerError("模型标识不能包含空白、控制字符，且长度不能超过 200")
    if model_id in seen:
        raise ManagerError(f"模型标识重复：{model_id}")
    if model_id == AUTO_DISPATCH_ID:
        raise ManagerError("模型标识不能使用系统保留值")
    seen.add(model_id)

    display_name = raw.get("display_name", model_id)
    if not isinstance(display_name, str):
        raise ManagerError("模型显示名称必须是字符串")
    display_name = display_name.strip() or model_id
    if len(display_name) > 120 or any(ord(ch) < 32 for ch in display_name):
        raise ManagerError("模型显示名称过长或包含控制字符")

    context_window = raw.get("context_window", 128000)
    if isinstance(context_window, bool) or not isinstance(context_window, int):
        raise ManagerError("上下文窗口必须是整数")
    if not 4096 <= context_window <= 10_000_000:
        raise ManagerError("上下文窗口需在 4096 到 10000000 之间")

    modality = raw.get("modality")
    if modality is None and "supports_images" in raw:
        legacy_images = raw.get("supports_images", False)
        if not isinstance(legacy_images, bool):
            raise ManagerError("图片输入选项必须是布尔值")
        modality = "text_image" if legacy_images else "text"
    if modality is None:
        modality = "text"
    if modality not in ("text", "text_image"):
        raise ManagerError("模态类型只支持纯文本或图文")
    enabled = raw.get("enabled", False)
    if not isinstance(enabled, bool):
        raise ManagerError("启用状态必须是布尔值")
    token_quota = raw.get("token_quota")
    if token_quota in (None, ""):
        token_quota = None
    elif isinstance(token_quota, bool) or not isinstance(token_quota, int):
        raise ManagerError("Token 可用额度必须是整数")
    elif token_quota < 0 or token_quota > MAX_TOKEN_QUOTA:
        raise ManagerError(
            f"Token 可用额度需在 0 到 {MAX_TOKEN_QUOTA} 之间"
        )
    quota_epoch = raw.get("quota_epoch")
    if (
        not isinstance(quota_epoch, str)
        or not quota_epoch
        or len(quota_epoch) > 80
        or any(not (ch.isalnum() or ch in "_-") for ch in quota_epoch)
    ):
        quota_epoch = None
    auto_disabled = raw.get("auto_disabled") is True
    auto_disabled_reason = raw.get("auto_disabled_reason")
    if not isinstance(auto_disabled_reason, str):
        auto_disabled_reason = ""
    return {
        "id": model_id,
        "display_name": display_name,
        "context_window": context_window,
        "modality": modality,
        "enabled": enabled,
        "token_quota": token_quota,
        "quota_epoch": quota_epoch,
        "auto_disabled": auto_disabled,
        "auto_disabled_reason": auto_disabled_reason[:300],
    }


def _clean_existing_state(raw: Any) -> Dict[str, Any]:
    if not isinstance(raw, dict):
        return _empty_state()
    raw_providers = raw.get("providers", [])
    if not isinstance(raw_providers, list) or not raw_providers:
        return _empty_state()

    meta = raw.get("meta") if isinstance(raw.get("meta"), dict) else {}
    providers: List[Dict[str, Any]] = []
    seen_provider_ids = set()
    seen_model_ids: set = set()
    for item in raw_providers[:MAX_PROVIDERS]:
        if not isinstance(item, dict):
            continue
        try:
            provider_id = item.get("id")
            if (
                not isinstance(provider_id, str)
                or not provider_id
                or provider_id in seen_provider_ids
            ):
                provider_id = _new_provider_id()
            seen_provider_ids.add(provider_id)
            name = str(item.get("name") or "").strip()
            if not name or name == SERVICE_NAME:
                name = urlsplit(str(item.get("base_url") or "")).hostname or "第三方服务商"
            base_url = _normalize_legacy_responses_url(item.get("base_url", ""))
            api_key = _validate_api_key(item.get("api_key", ""))
            models = []
            for raw_model in item.get("models", []):
                candidate = dict(raw_model) if isinstance(raw_model, dict) else raw_model
                if isinstance(candidate, dict):
                    legacy_upstream_id = candidate.pop("upstream_id", None)
                    if isinstance(legacy_upstream_id, str) and legacy_upstream_id.strip():
                        candidate["id"] = legacy_upstream_id
                    canonical_id = candidate.get("id")
                    if (
                        isinstance(canonical_id, str)
                        and canonical_id.strip() in seen_model_ids
                    ):
                        continue
                model = _validate_model(candidate, seen_model_ids)
                if not model["quota_epoch"]:
                    model["quota_epoch"] = uuid.uuid4().hex
                fingerprint = _model_fingerprint(
                    base_url, api_key, model["id"]
                )
                raw_verification = (
                    candidate.get("verification")
                    if isinstance(candidate, dict)
                    else None
                )
                if (
                    isinstance(raw_verification, dict)
                    and raw_verification.get("status")
                    in ("passed", "failed", "no_quota", "pending")
                    and raw_verification.get("fingerprint") == fingerprint
                ):
                    try:
                        stored_latency = max(
                            0, int(raw_verification.get("latency_ms") or 0)
                        )
                    except (TypeError, ValueError):
                        stored_latency = 0
                    normalized_verification = {
                        "status": raw_verification.get("status"),
                        "fingerprint": fingerprint,
                        "tested_at": str(
                            raw_verification.get("tested_at") or ""
                        ),
                        "latency_ms": stored_latency,
                        "message": str(
                            raw_verification.get("message")
                            or (
                                "连接成功"
                                if raw_verification.get("status") == "passed"
                                else "需要测试可用性"
                            )
                        ),
                    }
                    if isinstance(
                        raw_verification.get("activate_on_pass"), bool
                    ):
                        normalized_verification["activate_on_pass"] = (
                            raw_verification["activate_on_pass"]
                        )
                    model["verification"] = normalized_verification
                else:
                    model["enabled"] = False
                    model["verification"] = {
                        "status": "unverified",
                        "fingerprint": fingerprint,
                        "tested_at": None,
                        "latency_ms": None,
                        "message": "需要测试可用性",
                    }
                models.append(model)
            providers.append(
                {
                    "id": provider_id,
                    "name": name[:80],
                    "kind": (
                        item.get("kind")
                        if item.get("kind") in ("responses", "workbuddy")
                        else "responses"
                    ),
                    "base_url": base_url,
                    "api_key": api_key,
                    "models": models,
                }
            )
        except ManagerError:
            continue
    if not providers:
        return _empty_state()
    state = {
        "version": STATE_VERSION,
        "active_model": raw.get("active_model"),
        "providers": providers,
        "auto_dispatch": _clean_auto_dispatch(
            raw.get("auto_dispatch"), providers
        ),
        "meta": copy.deepcopy(meta),
    }
    if raw.get("version") != STATE_VERSION:
        state["meta"]["migrated_from_version"] = raw.get("version", 1)
    _select_active(state)
    return state


def _empty_state() -> Dict[str, Any]:
    return {
        "version": STATE_VERSION,
        "active_model": None,
        "providers": [],
        "auto_dispatch": [],
        "meta": {},
    }


def _select_active(state: Dict[str, Any]) -> None:
    model_ids = [
        model["id"]
        for provider in state.get("providers", [])
        for model in provider.get("models", [])
        if model.get("enabled") is True
        and isinstance(model.get("verification"), dict)
        and model["verification"].get("status") == "passed"
    ]
    if auto_dispatch_model(state) is not None:
        model_ids.append(AUTO_DISPATCH_ID)
    if not model_ids:
        state["active_model"] = None
        return
    if state.get("active_model") not in set(model_ids):
        state["active_model"] = (
            AUTO_DISPATCH_ID
            if AUTO_DISPATCH_ID in model_ids
            else model_ids[0]
        )


def _provider_model_map(
    providers: Sequence[Dict[str, Any]],
) -> Dict[Tuple[str, str], Tuple[Dict[str, Any], Dict[str, Any]]]:
    return {
        (provider["id"], model["id"]): (provider, model)
        for provider in providers
        for model in provider.get("models", [])
    }


def _clean_auto_dispatch(
    raw: Any, providers: Sequence[Dict[str, Any]]
) -> List[Dict[str, str]]:
    if not isinstance(raw, list):
        return []
    available = _provider_model_map(providers)
    routes: List[Dict[str, str]] = []
    seen = set()
    for item in raw:
        if not isinstance(item, dict):
            continue
        key = (
            str(item.get("provider_id") or ""),
            str(item.get("model_id") or ""),
        )
        if key in seen or key not in available:
            continue
        seen.add(key)
        routes.append({"provider_id": key[0], "model_id": key[1]})
        if len(routes) >= MAX_AUTO_DISPATCH_ROUTES:
            break
    return routes


def _validate_auto_dispatch(
    raw: Any, providers: Sequence[Dict[str, Any]]
) -> List[Dict[str, str]]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ManagerError("自动调度模型列表格式无效")
    if len(raw) > MAX_AUTO_DISPATCH_ROUTES:
        raise ManagerError(
            f"自动调度最多可以添加 {MAX_AUTO_DISPATCH_ROUTES} 个模型"
        )
    available = _provider_model_map(providers)
    routes: List[Dict[str, str]] = []
    seen = set()
    for item in raw:
        if not isinstance(item, dict):
            raise ManagerError("自动调度模型条目格式无效")
        provider_id = item.get("provider_id")
        model_id = item.get("model_id")
        if not isinstance(provider_id, str) or not isinstance(model_id, str):
            raise ManagerError("自动调度模型条目缺少服务商或模型")
        key = (provider_id, model_id)
        if key not in available:
            raise ManagerError(
                f"自动调度引用了不存在的模型：{provider_id}/{model_id}"
            )
        if key in seen:
            raise ManagerError(
                f"自动调度不能重复添加模型：{model_id}"
            )
        seen.add(key)
        routes.append({"provider_id": provider_id, "model_id": model_id})
    return routes


def _auto_dispatch_routes(
    state: Dict[str, Any],
) -> List[Tuple[Dict[str, Any], Dict[str, Any]]]:
    available = _provider_model_map(state.get("providers", []))
    routes: List[Tuple[Dict[str, Any], Dict[str, Any]]] = []
    for item in state.get("auto_dispatch", []):
        if not isinstance(item, dict):
            continue
        pair = available.get(
            (
                str(item.get("provider_id") or ""),
                str(item.get("model_id") or ""),
            )
        )
        if pair is None:
            continue
        provider, model = pair
        if (
            model.get("enabled") is True
            and isinstance(model.get("verification"), dict)
            and model["verification"].get("status") == "passed"
        ):
            routes.append((provider, model))
    return routes


def auto_dispatch_model(
    state: Dict[str, Any],
) -> Optional[Tuple[Dict[str, Any], Dict[str, Any]]]:
    routes = _auto_dispatch_routes(state)
    if not routes:
        return None
    modality = (
        "text_image"
        if any(model.get("modality") == "text_image" for _, model in routes)
        else "text"
    )
    context_window = min(
        int(model.get("context_window") or 128000) for _, model in routes
    )
    provider = {
        "id": AUTO_PROVIDER_ID,
        "name": AUTO_PROVIDER_NAME,
    }
    model = {
        "id": AUTO_DISPATCH_ID,
        "display_name": AUTO_MODEL_NAME,
        "context_window": context_window,
        "modality": modality,
        "enabled": True,
        "verification": {"status": "passed"},
        "token_quota": None,
        "quota_epoch": "auto",
    }
    return provider, model


def _available_model_routes(
    state: Dict[str, Any],
) -> List[Tuple[Dict[str, Any], Dict[str, Any]]]:
    return [
        (provider, model)
        for provider in state.get("providers", [])
        for model in provider.get("models", [])
        if model.get("enabled") is True
        and isinstance(model.get("verification"), dict)
        and model["verification"].get("status") == "passed"
    ]


def _validate_codex_model_identifiers(state: Dict[str, Any]) -> None:
    seen: Dict[str, Tuple[str, str]] = {}
    auto_route = auto_dispatch_model(state)
    if auto_route is not None:
        auto_provider, auto_model = auto_route
        seen[codex_model_identifier(auto_provider, auto_model)] = (
            AUTO_PROVIDER_NAME,
            AUTO_MODEL_NAME,
        )
    for provider in state.get("providers", []):
        for model in provider.get("models", []):
            identifier = codex_model_identifier(provider, model)
            previous = seen.get(identifier)
            if previous is None:
                seen[identifier] = (provider["name"], model["id"])
                continue
            previous_provider, previous_model = previous
            raise ManagerError(
                "Codex 模型标识重复："
                f"{identifier}（{previous_provider}/{previous_model} 与 "
                f"{provider['name']}/{model['id']}）"
            )


def _merge_incoming(
    incoming: Any,
    existing: Dict[str, Any],
    verification_resolver: Optional[
        Callable[[str, Optional[str], Optional[Dict[str, Any]]], Optional[Dict[str, Any]]]
    ] = None,
    preserve_provider_ids: bool = False,
    allow_workbuddy_update: bool = False,
) -> Dict[str, Any]:
    if not isinstance(incoming, dict):
        raise ManagerError("配置数据格式无效")
    raw_providers = incoming.get("providers", [])
    if not isinstance(raw_providers, list):
        raise ManagerError("第三方服务商列表格式无效")
    if len(raw_providers) > MAX_PROVIDERS:
        raise ManagerError(f"第三方服务商数量不能超过 {MAX_PROVIDERS} 个")
    old_by_id = {provider["id"]: provider for provider in existing["providers"]}
    providers: List[Dict[str, Any]] = []
    seen_providers: set = set()
    seen_models: set = set()
    for raw in raw_providers:
        if not isinstance(raw, dict):
            raise ManagerError("第三方服务商条目格式无效")
        old_id = raw.get("id")
        old = old_by_id.get(old_id) if isinstance(old_id, str) else None
        if (
            old is not None
            and old.get("kind") == "workbuddy"
            and not allow_workbuddy_update
        ):
            if old["id"] in seen_providers:
                raise ManagerError(
                    f"第三方服务商标识重复：{old['id']}"
                )
            seen_providers.add(old["id"])
            for model in old.get("models", []):
                seen_models.add(model["id"])
            locked_provider = copy.deepcopy(old)
            raw_models_by_id = {
                item.get("id"): item
                for item in raw.get("models", [])
                if isinstance(item, dict)
                and isinstance(item.get("id"), str)
            }
            for model in locked_provider.get("models", []):
                raw_model = raw_models_by_id.get(model["id"])
                if not isinstance(raw_model, dict):
                    continue
                fingerprint = _model_fingerprint(
                    old["base_url"], old.get("api_key", ""), model["id"]
                )
                issued_verification = (
                    verification_resolver(
                        fingerprint,
                        raw_model.get("verification_token"),
                        model,
                    )
                    if verification_resolver
                    else None
                )
                if issued_verification is not None:
                    model["verification"] = issued_verification
                if (
                    isinstance(raw_model.get("enabled"), bool)
                    and model.get("auto_disabled") is not True
                ):
                    model["enabled"] = raw_model["enabled"]
            providers.append(locked_provider)
            continue
        if old:
            provider_id = old["id"]
        elif preserve_provider_ids:
            provider_id = raw.get("id")
            if (
                not isinstance(provider_id, str)
                or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", provider_id)
            ):
                raise ManagerError("导入配置中的服务商标识无效")
        else:
            provider_id = _new_provider_id()
        if provider_id in seen_providers:
            raise ManagerError(f"第三方服务商标识重复：{provider_id}")
        seen_providers.add(provider_id)

        name = raw.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ManagerError("第三方服务商名称不能为空")
        name = name.strip()
        if len(name) > 80 or any(ord(ch) < 32 for ch in name):
            raise ManagerError("第三方服务商名称过长或包含控制字符")
        kind = raw.get("kind", "responses")
        if kind not in ("responses", "workbuddy"):
            raise ManagerError("不支持的服务商类型")

        if raw.get("clear_key") is True:
            api_key = ""
        elif "api_key" in raw and raw.get("api_key") not in (None, ""):
            api_key = _validate_api_key(raw.get("api_key"))
        else:
            api_key = old["api_key"] if old else ""
        base_url = _validate_responses_url(raw.get("base_url"))

        raw_models = raw.get("models", [])
        if not isinstance(raw_models, list):
            raise ManagerError("模型列表格式无效")
        if len(raw_models) > MAX_MODELS_PER_PROVIDER:
            raise ManagerError(
                f"单个第三方服务商的模型数量不能超过 {MAX_MODELS_PER_PROVIDER} 个"
            )
        old_models = {
            model["id"]: model for model in (old["models"] if old else [])
        }
        models = []
        for raw_model in raw_models:
            model = _validate_model(raw_model, seen_models)
            old_model = old_models.get(model["id"])
            old_epoch = (
                old_model.get("quota_epoch")
                if isinstance(old_model, dict)
                else None
            )
            old_quota = (
                old_model.get("token_quota")
                if isinstance(old_model, dict)
                else None
            )
            quota_changed = (
                old_model is None
                or old_quota != model["token_quota"]
                or not isinstance(old_epoch, str)
                or not old_epoch
            )
            if raw_model.get("reset_quota") is True or quota_changed:
                model["quota_epoch"] = uuid.uuid4().hex
            else:
                model["quota_epoch"] = old_epoch
            if (
                isinstance(old_model, dict)
                and old_model.get("auto_disabled") is True
                and raw_model.get("reset_quota") is not True
                and not quota_changed
            ):
                model["auto_disabled"] = True
                model["auto_disabled_reason"] = str(
                    old_model.get("auto_disabled_reason") or ""
                )
            else:
                model["auto_disabled"] = False
                model["auto_disabled_reason"] = ""
            fingerprint = _model_fingerprint(
                base_url, api_key, model["id"]
            )
            old_verification = (
                old_model.get("verification")
                if isinstance(old_model, dict)
                else None
            )
            authoritative_unchanged = bool(
                isinstance(old_verification, dict)
                and old_verification.get("fingerprint") == fingerprint
                and raw_model.get("reset_quota") is not True
                and not quota_changed
            )
            issued_verification = (
                verification_resolver(
                    fingerprint,
                    raw_model.get("verification_token"),
                    old_model,
                )
                if verification_resolver
                else None
            )
            if issued_verification is not None:
                verification = issued_verification
            elif authoritative_unchanged and old_verification.get(
                "status"
            ) in ("passed", "failed", "no_quota", "pending"):
                verification = copy.deepcopy(old_verification)
            else:
                verification = {
                    "status": "pending",
                    "fingerprint": fingerprint,
                    "tested_at": None,
                    "latency_ms": None,
                    "message": "开启模型时将进行检测",
                }
            model["verification"] = verification
            if model.get("auto_disabled") is True:
                model["enabled"] = False
            elif (
                kind == "workbuddy"
                and allow_workbuddy_update
                and old_model is not None
                and isinstance(old_model.get("enabled"), bool)
            ):
                model["enabled"] = old_model["enabled"]
            models.append(model)
        providers.append(
            {
                "id": provider_id,
                "name": name,
                "kind": kind,
                "base_url": base_url,
                "api_key": api_key,
                "models": models,
            }
        )

    for provider in existing["providers"]:
        if (
            provider.get("kind") != "workbuddy"
            or provider["id"] in seen_providers
        ):
            continue
        seen_providers.add(provider["id"])
        for model in provider.get("models", []):
            seen_models.add(model["id"])
        providers.append(copy.deepcopy(provider))

    state = {
        "version": STATE_VERSION,
        "active_model": incoming.get("active_model"),
        "providers": providers,
        "auto_dispatch": _validate_auto_dispatch(
            incoming.get("auto_dispatch", existing.get("auto_dispatch", [])),
            providers,
        ),
        "meta": copy.deepcopy(existing.get("meta", {})),
    }
    _validate_codex_model_identifiers(state)
    _select_active(state)
    return state


def sanitized_state(state: Dict[str, Any]) -> Dict[str, Any]:
    providers = []
    for provider in state.get("providers", []):
        public = {
            key: copy.deepcopy(value)
            for key, value in provider.items()
            if key != "api_key"
        }
        api_key = provider.get("api_key", "")
        public["has_key"] = bool(api_key)
        public["key_hint"] = _key_hint(api_key)
        public["read_only"] = provider.get("kind") == "workbuddy"
        for model in public.get("models", []):
            if public["read_only"]:
                model["read_only"] = True
            verification = model.get("verification")
            if isinstance(verification, dict):
                model["verification"] = {
                    key: copy.deepcopy(value)
                    for key, value in verification.items()
                    if key != "fingerprint"
                }
            model.pop("verification_token", None)
        providers.append(public)
    meta = copy.deepcopy(state.get("meta", {}))
    return {
        "version": STATE_VERSION,
        "active_model": state.get("active_model"),
        "relay": {"id": SERVICE_ID, "name": SERVICE_NAME},
        "providers": providers,
        "auto_dispatch": copy.deepcopy(state.get("auto_dispatch", [])),
        "meta": meta,
    }


def _split_dotted_key(text: str) -> Optional[List[str]]:
    parts: List[str] = []
    i = 0
    length = len(text)
    while i < length:
        while i < length and text[i].isspace():
            i += 1
        if i >= length:
            return None
        if text[i] == '"':
            i += 1
            chars: List[str] = []
            while i < length and text[i] != '"':
                if text[i] == "\\" and i + 1 < length:
                    i += 1
                    chars.append(text[i])
                else:
                    chars.append(text[i])
                i += 1
            if i >= length:
                return None
            i += 1
            parts.append("".join(chars))
        elif text[i] == "'":
            end = text.find("'", i + 1)
            if end < 0:
                return None
            parts.append(text[i + 1 : end])
            i = end + 1
        else:
            match = re.match(r"[A-Za-z0-9_-]+", text[i:])
            if not match:
                return None
            parts.append(match.group(0))
            i += len(match.group(0))
        while i < length and text[i].isspace():
            i += 1
        if i < length:
            if text[i] != ".":
                return None
            i += 1
    return parts or None


def _table_header(line: str) -> Optional[Tuple[str, ...]]:
    stripped = line.strip()
    if not stripped.startswith("[") or stripped.startswith("[["):
        return None
    # Remove a trailing comment for ordinary headers. Quoted keys containing #
    # are rare for tables we manage; our generated headers never need quoting.
    inner = stripped[1:]
    depth = 0
    quote: Optional[str] = None
    escaped = False
    end = -1
    for i, ch in enumerate(inner):
        if quote:
            if quote == '"' and escaped:
                escaped = False
            elif quote == '"' and ch == "\\":
                escaped = True
            elif ch == quote:
                quote = None
        elif ch in ('"', "'"):
            quote = ch
        elif ch == "]":
            end = i
            break
    if end < 0:
        return None
    tail = inner[end + 1 :].strip()
    if tail and not tail.startswith("#"):
        return None
    parts = _split_dotted_key(inner[:end])
    return tuple(parts) if parts else None


def _scan_multiline(line: str, state: Optional[str]) -> Optional[str]:
    """Track TOML triple-quoted strings so bracketed text is not a table header."""
    i = 0
    length = len(line)
    while i < length:
        if state:
            index = line.find(state, i)
            if index < 0:
                return state
            # A triple double-quote delimiter preceded by an odd number of
            # backslashes is escaped.
            backslashes = 0
            j = index - 1
            while j >= 0 and line[j] == "\\":
                backslashes += 1
                j -= 1
            if state == '"""' and backslashes % 2:
                i = index + 3
                continue
            state = None
            i = index + 3
            continue

        ch = line[i]
        if ch == "#":
            return state
        if line.startswith('"""', i) or line.startswith("'''", i):
            state = line[i : i + 3]
            i += 3
            continue
        if ch == '"':
            i += 1
            while i < length:
                if line[i] == "\\":
                    i += 2
                elif line[i] == '"':
                    i += 1
                    break
                else:
                    i += 1
            continue
        if ch == "'":
            end = line.find("'", i + 1)
            if end < 0:
                return state
            i = end + 1
            continue
        i += 1
    return state


def _table_headers(lines: Sequence[str]) -> List[Tuple[int, Tuple[str, ...]]]:
    headers: List[Tuple[int, Tuple[str, ...]]] = []
    multiline: Optional[str] = None
    for index, line in enumerate(lines):
        if multiline is None:
            header = _table_header(line)
            if header is not None:
                headers.append((index, header))
        multiline = _scan_multiline(line, multiline)
    return headers


def _root_key(line: str) -> Optional[str]:
    match = re.match(r"^\s*([A-Za-z0-9_-]+)\s*=", line)
    return match.group(1) if match else None


def _strip_previous_managed_block(lines: List[str]) -> List[str]:
    result: List[str] = []
    end = None
    inside = False
    for line in lines:
        stripped = line.strip()
        if stripped in (MANAGED_BEGIN, LEGACY_MANAGED_BEGIN):
            end = (
                MANAGED_END
                if stripped == MANAGED_BEGIN
                else LEGACY_MANAGED_END
            )
            inside = True
            continue
        if inside and stripped == end:
            inside = False
            end = None
            continue
        if not inside:
            result.append(line)
    return result


def _strip_openai_model_overrides(
    backup_text: str, native_backup_text: Optional[str] = None
) -> str:
    """Return a ChatGPT-native config from a pre-takeover backup.

    Older installations may have captured a DeepSeek-configured file as their
    first backup.  Restoring that verbatim keeps the DeepSeek provider active.
    Preserve non-model settings (plugins, MCP servers, projects, desktop
    preferences), but remove third-party model routing and restore the native
    OpenAI root model values when the DeepSeek installer's own pre-install
    backup is available.
    """
    lines = _strip_previous_managed_block(backup_text.splitlines())
    headers = _table_headers(lines)
    first_header = headers[0][0] if headers else len(lines)
    prefix = lines[:first_header]
    rest = lines[first_header:]

    kept_prefix: List[str] = []
    multiline: Optional[str] = None
    skip = False
    for line in prefix:
        if skip:
            multiline = _scan_multiline(line, multiline)
            if multiline is None:
                skip = False
            continue
        key = _root_key(line) if multiline is None else None
        if key in ROOT_MANAGED_KEYS or key in ROOT_CONFLICT_KEYS:
            multiline = _scan_multiline(line, multiline)
            if multiline is not None:
                skip = True
            continue
        kept_prefix.append(line)
        multiline = _scan_multiline(line, multiline)

    kept_rest: List[str] = []
    rest_headers = _table_headers(rest)
    for header_index, (position, path) in enumerate(rest_headers):
        end = (
            rest_headers[header_index + 1][0]
            if header_index + 1 < len(rest_headers)
            else len(rest)
        )
        # Codex's built-in OpenAI provider and model catalog need no custom
        # provider table.  Remove every third-party/legacy provider table,
        # including its nested header segments.
        if path and path[0] == "model_providers":
            continue
        segment = rest[position:end]
        if path == ("features",):
            filtered = [segment[0]]
            for line in segment[1:]:
                if _root_key(line) == "standalone_web_search":
                    continue
                filtered.append(line)
            segment = filtered
        kept_rest.extend(segment)
    if not rest_headers:
        kept_rest = rest[:]

    native_values: List[str] = []
    if native_backup_text:
        native_lines = _strip_previous_managed_block(
            native_backup_text.splitlines()
        )
        native_headers = _table_headers(native_lines)
        native_prefix = native_lines[
            : native_headers[0][0] if native_headers else len(native_lines)
        ]
        parsed: Dict[str, str] = {}
        for key in ("model", "model_reasoning_effort"):
            for line in native_prefix:
                if _root_key(line) != key:
                    continue
                try:
                    value = _parse_toml_scalar(line.split("=", 1)[1])
                except (IndexError, ManagerError, ValueError):
                    break
                if isinstance(value, str) and value and "deepseek" not in value.lower():
                    parsed[key] = value
                break
        if any(
            header and header[0] == "model_providers" and len(header) >= 2
            and header[1] == "deepseek"
            for _, header in native_headers
        ):
            parsed = {}
        for key in ("model", "model_reasoning_effort"):
            if key in parsed:
                native_values.append(f"{key} = {_toml_string(parsed[key])}")

    output: List[str] = native_values[:]
    while kept_prefix and not kept_prefix[0].strip():
        kept_prefix.pop(0)
    if kept_prefix:
        output.extend(kept_prefix)
        if output and output[-1].strip():
            output.append("")
    while kept_rest and not kept_rest[0].strip():
        kept_rest.pop(0)
    if kept_rest:
        output.extend(kept_rest)
    return "\n".join(output).rstrip() + "\n"


def build_config_text(
    original: str,
    state: Dict[str, Any],
    catalog_path: Path,
    relay_base_url: str = DEFAULT_RELAY_URL,
) -> str:
    active_model = _codex_identifier_for_active_model(state)
    actual_provider_id = SERVICE_ID

    lines = _strip_previous_managed_block(original.splitlines())
    headers = _table_headers(lines)
    first_header = headers[0][0] if headers else len(lines)
    prefix = lines[:first_header]
    rest = lines[first_header:]

    kept_prefix: List[str] = []
    multiline: Optional[str] = None
    skip = False
    for line in prefix:
        if skip:
            multiline = _scan_multiline(line, multiline)
            if multiline is None:
                skip = False
            continue
        key = _root_key(line) if multiline is None else None
        if key in ROOT_MANAGED_KEYS or key in ROOT_CONFLICT_KEYS:
            multiline = _scan_multiline(line, multiline)
            if multiline is not None:
                skip = True
            continue
        kept_prefix.append(line)
        multiline = _scan_multiline(line, multiline)

    meta = state.get("meta", {})
    owned_provider_ids = {
        SERVICE_ID,
        meta.get("applied_provider_id"),
        meta.get("original_provider_id"),
    }
    owned_provider_ids = {
        item for item in owned_provider_ids if isinstance(item, str) and item
    }

    rest_headers = _table_headers(rest)
    kept_rest: List[str] = []
    cursor = 0
    for position, path in rest_headers:
        if position > cursor:
            kept_rest.extend(rest[cursor:position])
        owns_block = len(path) >= 2 and path[0] == "model_providers" and (
            path[1] in owned_provider_ids
            or path[1].startswith(LEGACY_MANAGED_PROVIDER_PREFIX)
        )
        next_positions = [p for p, _ in rest_headers if p > position]
        end = min(next_positions) if next_positions else len(rest)
        if not owns_block:
            kept_rest.extend(rest[position:end])
        cursor = end
    if cursor < len(rest):
        kept_rest.extend(rest[cursor:])
    # The loop above can append the same non-managed table more than once when
    # cursor skips ahead. Rebuild from segments to avoid that ambiguity.
    kept_rest = []
    for header_index, (position, path) in enumerate(rest_headers):
        end = (
            rest_headers[header_index + 1][0]
            if header_index + 1 < len(rest_headers)
            else len(rest)
        )
        owns_block = len(path) >= 2 and path[0] == "model_providers" and (
            path[1] in owned_provider_ids
            or path[1].startswith(LEGACY_MANAGED_PROVIDER_PREFIX)
        )
        if not owns_block:
            kept_rest.extend(rest[position:end])
    if not rest_headers:
        kept_rest = rest[:]

    managed = [
        MANAGED_BEGIN,
        f"model = {_toml_string(active_model)}",
        f"model_provider = {_toml_string(actual_provider_id)}",
        'forced_login_method = "api"',
        'model_reasoning_effort = "high"',
        "show_raw_agent_reasoning = true",
        "suppress_unstable_features_warning = true",
        f"model_catalog_json = {_toml_string(str(catalog_path))}",
        MANAGED_END,
    ]

    provider_block = [
        f"[model_providers.{actual_provider_id}]",
        f"name = {_toml_string(SERVICE_NAME)}",
        f"base_url = {_toml_string(relay_base_url)}",
        'wire_api = "responses"',
    ]

    output: List[str] = managed + [""]
    while kept_prefix and not kept_prefix[0].strip():
        kept_prefix.pop(0)
    if kept_prefix:
        output.extend(kept_prefix)
        if kept_prefix[-1].strip():
            output.append("")
    while kept_rest and not kept_rest[0].strip():
        kept_rest.pop(0)
    if kept_rest:
        output.extend(kept_rest)
        if output[-1].strip():
            output.append("")
    output.extend(provider_block)
    return "\n".join(output).rstrip() + "\n"


def codex_model_identifier(
    provider: Dict[str, Any], model: Dict[str, Any]
) -> str:
    """Return the identifier used for a model inside Codex.

    The same formatted value is used as the Codex catalog slug and as the
    model shown in Codex: 「服务商名称」模型名称(模态类型).
    """
    provider_name = str(provider.get("name") or "").strip() or "未知服务商"
    model_name = str(
        model.get("display_name") or model.get("id") or ""
    ).strip() or "未命名模型"
    modality = MODALITY_LABELS.get(model.get("modality", "text"), "纯文本")
    return f"「{provider_name}」{model_name}({modality})"


def codex_display_name(
    provider: Dict[str, Any], model: Dict[str, Any]
) -> str:
    """Backward-compatible alias for the Codex-facing model identifier."""
    return codex_model_identifier(provider, model)


def _codex_identifier_for_active_model(state: Dict[str, Any]) -> str:
    active_model = state.get("active_model")
    if active_model == AUTO_DISPATCH_ID:
        auto_route = auto_dispatch_model(state)
        if auto_route is not None:
            provider, model = auto_route
            return codex_model_identifier(provider, model)
        raise ManagerError("自动调度还没有可用的模型")
    for provider in state.get("providers", []):
        for model in provider.get("models", []):
            if model.get("id") != active_model:
                continue
            if (
                model.get("enabled") is True
                and isinstance(model.get("verification"), dict)
                and model["verification"].get("status") == "passed"
            ):
                return codex_model_identifier(provider, model)
    raise ManagerError("Codex 默认模型未启用或尚未通过可用性测试")


def build_model_catalog(state: Dict[str, Any]) -> Dict[str, Any]:
    models = []
    routes = _available_model_routes(state)
    auto_route = auto_dispatch_model(state)
    if auto_route is not None:
        routes.insert(0, auto_route)
    for priority, (provider, model) in enumerate(routes, start=1):
        multimodal = model.get("modality", "text") == "text_image"
        modalities = ["text"] + (["image"] if multimodal else [])
        identifier = codex_model_identifier(provider, model)
        models.append(
            {
                "slug": identifier,
                "prefer_websockets": False,
                "support_verbosity": True,
                "default_verbosity": "low",
                "apply_patch_tool_type": "freeform",
                "web_search_tool_type": "text",
                "input_modalities": modalities,
                "supports_image_detail_original": multimodal,
                "truncation_policy": {"mode": "tokens", "limit": 10000},
                "supports_parallel_tool_calls": True,
                "tool_mode": None,
                "multi_agent_version": "v2",
                "use_responses_lite": False,
                "include_skills_usage_instructions": False,
                "auto_review_model_override": None,
                "context_window": model["context_window"],
                "max_context_window": model["context_window"],
                "effective_context_window_percent": 95,
                "auto_compact_token_limit": None,
                "comp_hash": "3000",
                "reasoning_summary_format": "experimental",
                "default_reasoning_summary": "none",
                "display_name": identifier,
                "description": (
                    (
                        f"按顺序自动调度 {len(_auto_dispatch_routes(state))} 个模型 through {SERVICE_NAME}."
                        if model.get("id") == AUTO_DISPATCH_ID
                        else f"{model['display_name']} via {provider['name']} through {SERVICE_NAME}."
                    )
                ),
                "default_reasoning_level": "high",
                "supported_reasoning_levels": [
                    {
                        "effort": "low",
                        "description": "Fast responses with lighter reasoning",
                    },
                    {
                        "effort": "high",
                        "description": "Extra reasoning depth for complex problems",
                    },
                    {
                        "effort": "max",
                        "description": "Maximum reasoning depth for the hardest problems",
                    },
                ],
                "shell_type": "shell_command",
                "visibility": "list",
                "minimal_client_version": "0.164.0",
                "supported_in_api": True,
                "availability_nux": None,
                "upgrade": None,
                "priority": priority,
                "model_messages": {
                    "instructions_template": GENERIC_INSTRUCTIONS,
                    "instructions_variables": {
                        "personality_default": "",
                        "personality_friendly": "",
                        "personality_pragmatic": "",
                    },
                    "approvals": None,
                },
                "experimental_supported_tools": [],
                "supports_search_tool": False,
                "default_service_tier": None,
                "supports_reasoning_summaries": True,
                "base_instructions": GENERIC_INSTRUCTIONS,
                "node_repl_disabled": False,
                "node_repl_auto_review_required": False,
                "include_apps_usage_instructions": False,
                "include_plugin_usage_instructions": False,
            }
        )
    return {"models": models}


def _parse_toml_scalar(raw: str) -> Any:
    value = raw.strip()
    if not value:
        return ""
    if value.startswith('"'):
        try:
            return json.loads(value)
        except Exception:
            return ""
    if value.startswith("'") and value.endswith("'") and len(value) >= 2:
        return value[1:-1]
    if value in ("true", "false"):
        return value == "true"
    try:
        return int(value)
    except ValueError:
        return value


def _parse_simple_assignments(lines: Iterable[str]) -> Dict[str, Any]:
    values: Dict[str, Any] = {}
    for line in lines:
        match = re.match(r"^\s*([A-Za-z0-9_-]+)\s*=\s*(.*)$", line)
        if match:
            values[match.group(1)] = _parse_toml_scalar(match.group(2))
    return values


def _import_current_config(codex_home: Path) -> Dict[str, Any]:
    config_path = codex_home / "config.toml"
    if not config_path.is_file():
        return _empty_state()
    try:
        lines = config_path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError):
        return _empty_state()
    headers = _table_headers(lines)
    first_header = headers[0][0] if headers else len(lines)
    root = _parse_simple_assignments(lines[:first_header])
    original_provider = root.get("model_provider")
    if not isinstance(original_provider, str) or not original_provider:
        return _empty_state()

    block: List[str] = []
    for index, (position, path) in enumerate(headers):
        if path == ("model_providers", original_provider):
            end = headers[index + 1][0] if index + 1 < len(headers) else len(lines)
            block = lines[position + 1 : end]
            break
    provider_values = _parse_simple_assignments(block)
    base_url = provider_values.get("base_url")
    if not isinstance(base_url, str) or not base_url:
        return _empty_state()
    try:
        base_url = _normalize_legacy_responses_url(base_url)
    except ManagerError:
        return _empty_state()
    if original_provider == SERVICE_ID and urlsplit(base_url).hostname in {
        "127.0.0.1",
        "localhost",
        "::1",
    }:
        # Codex already points to Span Relay, but without Span Relay's private
        # state there is no safe way to reconstruct the third-party upstreams.
        return _empty_state()
    api_key = provider_values.get("experimental_bearer_token", "")
    api_key = api_key if isinstance(api_key, str) else ""

    catalog_slug = root.get("model_catalog_json")
    catalog_path: Optional[Path] = None
    if isinstance(catalog_slug, str) and catalog_slug:
        default_home = (Path.home() / ".codex").resolve()
        if (
            catalog_slug == "~/.codex/models.json"
            and codex_home.resolve() != default_home
            and (codex_home / "models.json").is_file()
        ):
            # A copied/default config may still mention ~/.codex while this
            # manager was explicitly pointed at another CODEX_HOME.
            catalog_path = codex_home / "models.json"
        else:
            catalog_path = Path(os.path.expanduser(catalog_slug))
            if not catalog_path.is_absolute():
                catalog_path = codex_home / catalog_path
    if catalog_path is None or not catalog_path.is_file():
        fallback = codex_home / "models.json"
        catalog_path = fallback if fallback.is_file() else None

    models: List[Dict[str, Any]] = []
    if catalog_path is not None:
        try:
            catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
            for raw in catalog.get("models", []):
                if not isinstance(raw, dict):
                    continue
                slug = raw.get("slug")
                if not isinstance(slug, str):
                    continue
                modalities = raw.get("input_modalities", ["text"])
                context = raw.get("context_window", 128000)
                if not isinstance(context, int):
                    context = 128000
                models.append(
                    {
                        "id": slug,
                        "display_name": raw.get("display_name") or slug,
                        "context_window": max(4096, min(context, 10_000_000)),
                        "modality": (
                            "text_image"
                            if isinstance(modalities, list) and "image" in modalities
                            else "text"
                        ),
                    }
                )
        except (OSError, ValueError, TypeError):
            models = []
    active_model = root.get("model")
    if not models and isinstance(active_model, str) and active_model:
        models = [
            {
                "id": active_model,
                "display_name": active_model,
                "context_window": 128000,
                "modality": "text",
            }
        ]
    if not models:
        return _empty_state()
    # Deduplicate catalog entries imported from custom files.
    unique: List[Dict[str, Any]] = []
    seen: set = set()
    for model in models:
        if model["id"] not in seen:
            seen.add(model["id"])
            unique.append(model)
    validated_key = _validate_api_key(api_key)
    for model in unique:
        model["enabled"] = False
        model["verification"] = {
            "status": "unverified",
            "fingerprint": _model_fingerprint(
                base_url, validated_key, model["id"]
            ),
            "tested_at": None,
            "latency_ms": None,
            "message": "需要测试可用性",
        }

    provider_id = "u_import_" + hashlib.sha256(
        original_provider.encode("utf-8")
    ).hexdigest()[:8]
    provider_name = provider_values.get("name")
    if not isinstance(provider_name, str) or not provider_name.strip():
        provider_name = original_provider
    state = {
        "version": STATE_VERSION,
        "active_model": active_model if active_model in seen else unique[0]["id"],
        "providers": [
            {
                "id": provider_id,
                "name": provider_name.strip()[:80],
                "base_url": base_url,
                "api_key": validated_key,
                "models": unique,
            }
        ],
        "meta": {
            "imported": True,
            "imported_at": _now(),
            "original_provider_id": original_provider
            if not original_provider.startswith(
                LEGACY_MANAGED_PROVIDER_PREFIX
            )
            and original_provider != SERVICE_ID
            else None,
        },
    }
    _select_active(state)
    return state


class ModelManager:
    def __init__(
        self,
        codex_home: Optional[Path] = None,
        data_dir: Optional[Path] = None,
        relay_base_url: Optional[str] = None,
    ) -> None:
        self.codex_home = Path(codex_home or _default_codex_home()).expanduser()
        self.data_dir = Path(data_dir or _default_data_dir()).expanduser()
        self.relay_base_url = _validate_base_url(
            relay_base_url or DEFAULT_RELAY_URL
        )
        self.state_path = self.data_dir / "state.json"
        self.verification_key_path = self.data_dir / "verification.key"
        self._verification_lock = threading.RLock()
        self.state_lock = threading.RLock()
        self.legacy_state_backup = self.data_dir / "state-legacy-backup.json"
        self.state_before_import = self.data_dir / "state-before-import.json"
        self.backup_dir = self.data_dir / "backup-original"
        self.backup_config = self.backup_dir / "config.toml"
        self.backup_models = self.backup_dir / "models.json"
        self.backup_manifest = self.backup_dir / "manifest.json"
        self.config_path = self.codex_home / "config.toml"
        self.models_path = self.codex_home / "models.json"

    def set_relay_base_url(self, relay_base_url: str) -> None:
        self.relay_base_url = _validate_base_url(relay_base_url)

    def _verification_secret(self, create: bool = False) -> Optional[bytes]:
        if not self.verification_key_path.is_file():
            if not create:
                return None
            _private_dir(self.data_dir)
            secret = os.urandom(32).hex()
            _atomic_write(self.verification_key_path, secret + "\n", 0o600)
        try:
            return self.verification_key_path.read_text(
                encoding="utf-8"
            ).strip().encode("ascii")
        except (OSError, UnicodeError):
            return None

    def issue_verification_token(
        self,
        provider: Dict[str, Any],
        model: Dict[str, Any],
        tested_at: Optional[str] = None,
        latency_ms: int = 0,
        message: str = "连接成功",
    ) -> Tuple[Dict[str, Any], str]:
        fingerprint = _model_fingerprint(
            provider["base_url"], provider.get("api_key", ""), model["id"]
        )
        record = {
            "status": "passed",
            "fingerprint": fingerprint,
            "tested_at": tested_at or _now(),
            "latency_ms": max(0, int(latency_ms)),
            "message": message[:300],
        }
        encoded = base64.urlsafe_b64encode(
            json.dumps(
                record, ensure_ascii=False, separators=(",", ":")
            ).encode("utf-8")
        ).decode("ascii").rstrip("=")
        with self._verification_lock:
            secret = self._verification_secret(create=True)
            if secret is None:
                raise ManagerError("无法创建 Span Relay 测试签名密钥")
            signature = hmac.new(
                secret, encoded.encode("ascii"), hashlib.sha256
            ).hexdigest()
        return record, f"v1.{encoded}.{signature}"

    def _decode_verification_token(
        self, fingerprint: str, token: Optional[str]
    ) -> Optional[Dict[str, Any]]:
        if not isinstance(token, str) or not token.startswith("v1."):
            return None
        try:
            _, encoded, signature = token.split(".", 2)
            secret = self._verification_secret(create=False)
            if secret is None:
                return None
            expected = hmac.new(
                secret, encoded.encode("ascii"), hashlib.sha256
            ).hexdigest()
            if not hmac.compare_digest(signature, expected):
                return None
            padded = encoded + "=" * (-len(encoded) % 4)
            record = json.loads(
                base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8")
            )
        except (
            ValueError,
            TypeError,
            UnicodeError,
            binascii.Error,
            json.JSONDecodeError,
        ):
            return None
        if record.get("fingerprint") != fingerprint:
            return None
        return {
            "status": "passed",
            "fingerprint": fingerprint,
            "tested_at": str(record.get("tested_at") or _now()),
            "latency_ms": max(0, int(record.get("latency_ms") or 0)),
            "message": str(record.get("message") or "连接成功")[:300],
        }

    def _resolve_verification(
        self,
        fingerprint: str,
        token: Optional[str],
        old_model: Optional[Dict[str, Any]],
    ) -> Optional[Dict[str, Any]]:
        issued = self._decode_verification_token(fingerprint, token)
        if issued is not None:
            return issued
        old_verification = (
            old_model.get("verification") if isinstance(old_model, dict) else None
        )
        if (
            isinstance(old_verification, dict)
            and old_verification.get("status") == "passed"
            and old_verification.get("fingerprint") == fingerprint
        ):
            return {
                "status": "passed",
                "fingerprint": fingerprint,
                "tested_at": old_verification.get("tested_at"),
                "latency_ms": old_verification.get("latency_ms"),
                "message": old_verification.get("message") or "连接成功",
            }
        return None

    def test_model(
        self,
        provider_input: Any,
        model_input: Any,
        request_input: Any = None,
    ) -> Dict[str, Any]:
        if not isinstance(provider_input, dict) or not isinstance(model_input, dict):
            raise ManagerError("测试请求格式无效")
        existing_state = self.load_state()
        old_id = provider_input.get("id")
        old = next(
            (
                provider
                for provider in existing_state["providers"]
                if provider["id"] == old_id
            ),
            None,
        )
        if provider_input.get("clear_key") is True:
            api_key = ""
        elif provider_input.get("api_key") not in (None, ""):
            api_key = _validate_api_key(provider_input.get("api_key"))
        else:
            api_key = old["api_key"] if old else ""
        provider = {
            "id": old["id"] if old else _new_provider_id(),
            "name": str(provider_input.get("name") or (old["name"] if old else "上游")).strip()[:80],
            "base_url": _validate_responses_url(provider_input.get("base_url")),
            "api_key": api_key,
        }
        self._validate_upstreams_do_not_loop({"providers": [provider]})
        model = _validate_model(model_input, set())
        if request_input is None:
            request_payload = {
                "model": model["id"],
                "instructions": "You are a helpful assistant.",
                "input": "OK",
                "max_output_tokens": 1,
                "reasoning": {"effort": "none"},
                "stream": False,
            }
        elif isinstance(request_input, dict):
            request_payload = copy.deepcopy(request_input)
            requested_model = request_payload.get("model")
            if requested_model not in (None, model["id"]):
                raise ManagerError(
                    "测试请求中的 model 必须与模型标识一致"
                )
            request_payload["model"] = model["id"]
        else:
            raise ManagerError("测试请求必须是 JSON 对象")
        try:
            encoded_request = json.dumps(
                request_payload, ensure_ascii=False, separators=(",", ":")
            ).encode("utf-8")
        except (TypeError, ValueError):
            raise ManagerError("测试请求包含无法序列化的内容")
        if len(encoded_request) > 256 * 1024:
            raise ManagerError("测试请求不能超过 256 KB")
        from .relay import PROBE_TIMEOUT_SECONDS, probe_upstream_model

        started = time.monotonic()
        probe_result: Dict[str, Any] = {}

        def run_probe() -> None:
            probe_result["value"] = probe_upstream_model(
                provider, model, request_payload
            )

        probe_thread = threading.Thread(
            target=run_probe,
            name="span-relay-model-probe",
            daemon=True,
        )
        probe_thread.start()
        probe_thread.join(PROBE_TIMEOUT_SECONDS + 0.5)
        if probe_thread.is_alive():
            result = {
                "ok": False,
                "status_code": None,
                "message": f"测试超过 {PROBE_TIMEOUT_SECONDS} 秒仍未返回，已停止等待",
                "request": request_payload,
                "response": {
                    "status_code": None,
                    "content_type": "",
                    "body": "",
                },
            }
        else:
            result = probe_result.get(
                "value",
                {
                    "ok": False,
                    "status_code": None,
                    "message": "上游测试未返回结果",
                    "request": request_payload,
                    "response": {
                        "status_code": None,
                        "content_type": "",
                        "body": "",
                    },
                },
            )
        latency_ms = int((time.monotonic() - started) * 1000)
        tested_at = _now()
        details = {
            "request": result.get("request") or request_payload,
            "response": result.get("response")
            or {"status_code": None, "content_type": "", "body": ""},
            "attempts": result.get("attempts") or [],
            "fallback_note": str(result.get("fallback_note") or ""),
        }
        if not result.get("ok"):
            return {
                "status": "failed",
                "tested_at": tested_at,
                "latency_ms": latency_ms,
                "message": str(result.get("message") or "上游测试失败")[:300],
                **details,
            }
        record, token = self.issue_verification_token(
            provider,
            model,
            tested_at=tested_at,
            latency_ms=latency_ms,
            message=str(result.get("message") or "连接成功"),
        )
        public = {
            key: value for key, value in record.items() if key != "fingerprint"
        }
        public["verification_token"] = token
        public.update(details)
        return public

    def _read_state_file(self) -> Optional[Dict[str, Any]]:
        if not self.state_path.is_file():
            return None
        try:
            raw = json.loads(self.state_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise ManagerError(f"管理台状态文件无法读取：{self.state_path}")
        state = _clean_existing_state(raw)
        _select_active(state)
        return state

    def load_state(self) -> Dict[str, Any]:
        state = self._read_state_file()
        if state is None:
            state = _import_current_config(self.codex_home)
        return state

    def _preserve_previous_state_format(self) -> None:
        """Keep the complete older state before first migration rewrite."""
        if self.legacy_state_backup.is_file() or not self.state_path.is_file():
            return
        try:
            raw = json.loads(self.state_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if raw.get("version") == STATE_VERSION:
            return
        _private_dir(self.data_dir)
        shutil.copy2(str(self.state_path), str(self.legacy_state_backup))
        os.chmod(str(self.legacy_state_backup), 0o600)

    def _validate_upstreams_do_not_loop(self, state: Dict[str, Any]) -> None:
        relay = urlsplit(self.relay_base_url)
        relay_port = relay.port or (443 if relay.scheme == "https" else 80)
        for provider in state["providers"]:
            upstream = urlsplit(provider["base_url"])
            upstream_port = upstream.port or (
                443 if upstream.scheme == "https" else 80
            )
            if (
                upstream.hostname in {"127.0.0.1", "localhost", "::1"}
                and upstream_port == relay_port
            ):
                raise ManagerError(
                    f"第三方服务商“{provider['name']}”的地址不能指回 Span Relay 自身"
                )

    def save_state(
        self,
        incoming: Dict[str, Any],
        allow_workbuddy_update: bool = False,
    ) -> Dict[str, Any]:
        existing = self.load_state()
        state = _merge_incoming(
            incoming,
            existing,
            self._resolve_verification,
            allow_workbuddy_update=allow_workbuddy_update,
        )
        self._validate_upstreams_do_not_loop(state)
        self._preserve_previous_state_format()
        _private_dir(self.data_dir)
        _atomic_write(
            self.state_path,
            json.dumps(state, ensure_ascii=False, indent=2) + "\n",
            0o600,
        )
        return state

    def export_configuration(self) -> Dict[str, Any]:
        with self.state_lock:
            state = self.load_state()
            providers = []
            for provider in state.get("providers", []):
                models = []
                for model in provider.get("models", []):
                    models.append(
                        {
                            "id": model.get("id", ""),
                            "display_name": model.get("display_name", ""),
                            "context_window": model.get("context_window", 128000),
                            "modality": model.get("modality", "text"),
                            # Quota-closed models are still enabled configuration.
                            # Import resets their quota cycle, so they are eligible
                            # for activation again after passing the startup test.
                            "enabled": bool(
                                model.get("enabled")
                                or model.get("auto_disabled")
                            ),
                            "token_quota": model.get("token_quota"),
                        }
                    )
                providers.append(
                    {
                        "id": provider.get("id", ""),
                        "name": provider.get("name", ""),
                        "kind": provider.get("kind", "responses"),
                        "base_url": provider.get("base_url", ""),
                        "api_key": provider.get("api_key", ""),
                        "models": models,
                    }
                )
            return {
                "format": "span-relay-config",
                "version": 1,
                "app_version": APP_VERSION,
                "exported_at": _now(),
                "providers": providers,
                "auto_dispatch": copy.deepcopy(
                    state.get("auto_dispatch", [])
                ),
                "active_model": state.get("active_model"),
            }

    def import_configuration(self, document: Any) -> Dict[str, Any]:
        if not isinstance(document, dict):
            raise ManagerError("模型配置清单必须是 JSON 对象")
        if document.get("format") != "span-relay-config":
            raise ManagerError("不是 Span Relay 模型配置清单")
        if document.get("version") != 1:
            raise ManagerError("不支持的模型配置清单版本")
        raw_providers = document.get("providers")
        if not isinstance(raw_providers, list) or not raw_providers:
            raise ManagerError("配置清单中没有服务商")
        incoming_providers = []
        for raw_provider in raw_providers:
            if not isinstance(raw_provider, dict):
                raise ManagerError("配置清单中的服务商格式无效")
            raw_models = raw_provider.get("models")
            if not isinstance(raw_models, list):
                raise ManagerError("配置清单中的模型列表格式无效")
            models = []
            for raw_model in raw_models:
                if not isinstance(raw_model, dict):
                    raise ManagerError("配置清单中的模型格式无效")
                models.append(
                    {
                        "id": raw_model.get("id"),
                        "display_name": raw_model.get(
                            "display_name", raw_model.get("id")
                        ),
                        "context_window": raw_model.get(
                            "context_window", 128000
                        ),
                        "modality": raw_model.get("modality", "text"),
                        "enabled": bool(raw_model.get("enabled")),
                        "token_quota": raw_model.get("token_quota"),
                        "reset_quota": True,
                    }
                )
            incoming_providers.append(
                {
                    "id": raw_provider.get("id"),
                    "name": raw_provider.get("name"),
                    "kind": raw_provider.get("kind", "responses"),
                    "base_url": raw_provider.get("base_url"),
                    "api_key": raw_provider.get("api_key", ""),
                    # Import replaces the whole configuration. An empty key in the
                    # file must not silently inherit one from the old state.
                    "clear_key": raw_provider.get("api_key") in (None, ""),
                    "models": models,
                }
            )
        incoming = {
            "providers": incoming_providers,
            "auto_dispatch": document.get("auto_dispatch", []),
            "active_model": document.get("active_model"),
        }
        with self.state_lock:
            existing = self.load_state()
            state = _merge_incoming(
                incoming,
                existing,
                verification_resolver=None,
                preserve_provider_ids=True,
            )
            state["meta"] = copy.deepcopy(existing.get("meta", {}))
            for key in (
                "applied_at",
                "applied_provider_id",
                "applied_relay_url",
                "applied_model",
            ):
                state["meta"].pop(key, None)
            preferred_active = document.get("active_model")
            if isinstance(preferred_active, str) and preferred_active:
                state["meta"]["preferred_active_model"] = preferred_active
            else:
                state["meta"].pop("preferred_active_model", None)
            state["meta"]["imported"] = False
            state["meta"]["config_imported_at"] = _now()
            for provider in state.get("providers", []):
                for model in provider.get("models", []):
                    fingerprint = _model_fingerprint(
                        provider["base_url"],
                        provider.get("api_key", ""),
                        model["id"],
                    )
                    model["quota_epoch"] = uuid.uuid4().hex
                    model["auto_disabled"] = False
                    model["auto_disabled_reason"] = ""
                    model["verification"] = {
                        "status": "pending",
                        "fingerprint": fingerprint,
                        "tested_at": None,
                        "latency_ms": None,
                        "message": "配置已导入，请在模型列表开启模型并完成检测",
                        # Imported enabled models (including quota-closed ones)
                        # activate after passing. Models deliberately disabled by
                        # the user stay disabled even though they are force-tested.
                        "activate_on_pass": bool(model.get("enabled")),
                    }
            _select_active(state)
            if self.state_path.is_file():
                _private_dir(self.data_dir)
                shutil.copy2(
                    str(self.state_path), str(self.state_before_import)
                )
                os.chmod(str(self.state_before_import), 0o600)
                try:
                    os.chmod(str(self.state_path), 0o600)
                except OSError:
                    pass
            self._write_state(state)
            return state

    def _write_state(self, state: Dict[str, Any]) -> None:
        _private_dir(self.data_dir)
        _atomic_write(
            self.state_path,
            json.dumps(state, ensure_ascii=False, indent=2) + "\n",
            0o600,
        )

    @staticmethod
    def _probe_reports_quota_exhausted(result: Dict[str, Any]) -> bool:
        if result.get("status_code") == 402:
            return True
        haystack = " ".join(
            [
                str(result.get("message") or ""),
                str((result.get("response") or {}).get("body") or ""),
            ]
        ).lower()
        return any(
            keyword in haystack
            for keyword in (
                "quota",
                "insufficient",
                "exhausted",
                "billing",
                "credit",
                "额度",
                "余额",
                "欠费",
                "后付费",
                "免费体验",
            )
        )

    def auto_disable_model(
        self,
        provider_id: str,
        model_id: str,
        reason: str,
        verification_status: Optional[str] = None,
        verification_message: Optional[str] = None,
    ) -> bool:
        with self.state_lock:
            state = self._read_state_file()
            if state is None:
                return False
            changed = False
            for provider in state.get("providers", []):
                if provider.get("id") != provider_id:
                    continue
                for model in provider.get("models", []):
                    if model.get("id") != model_id:
                        continue
                    if model.get("enabled") is not False:
                        model["enabled"] = False
                        changed = True
                    if model.get("auto_disabled") is not True:
                        model["auto_disabled"] = True
                        changed = True
                    normalized_reason = str(reason or "模型已自动关闭")[:300]
                    if model.get("auto_disabled_reason") != normalized_reason:
                        model["auto_disabled_reason"] = normalized_reason
                        changed = True
                    if verification_status:
                        verification = dict(model.get("verification") or {})
                        if verification.get("status") != verification_status:
                            verification["status"] = verification_status
                            changed = True
                        verification["tested_at"] = _now()
                        verification["message"] = str(
                            verification_message or normalized_reason
                        )[:300]
                        model["verification"] = verification
            if changed:
                _select_active(state)
                self._write_state(state)
            return changed

    def ensure_workbuddy_bridges(
        self, state: Optional[Dict[str, Any]] = None
    ) -> None:
        state = state if state is not None else self.load_state()
        from .workbuddy import (
            WORKBUDDY_PROVIDER_ID,
            ensure_workbuddy_bridge,
        )

        regions: List[str] = []
        token = ""
        for provider in state.get("providers", []):
            if provider.get("kind") != "workbuddy":
                continue
            token = str(provider.get("api_key") or "")
            for model in provider.get("models", []):
                model_id = str(model.get("id") or "")
                if model_id.startswith("workbuddy-cn/") and "cn" not in regions:
                    regions.append("cn")
                elif model_id.startswith(
                    "workbuddy-intl/"
                ) and "intl" not in regions:
                    regions.append("intl")
        if not regions or not token:
            return
        ensure_workbuddy_bridge(self.data_dir, token, regions)

    def import_workbuddy(
        self, regions: Optional[Sequence[str]] = None
    ) -> Dict[str, Any]:
        from .workbuddy import (
            WORKBUDDY_PROVIDER_ID,
            available_workbuddy_regions,
            build_workbuddy_provider,
            ensure_workbuddy_bridge,
            new_bridge_token,
        )

        requested = list(regions or available_workbuddy_regions())
        if not requested:
            raise ManagerError(
                "未找到 WorkBuddy 相关环境"
            )
        existing = self.load_state()
        old = next(
            (
                provider
                for provider in existing.get("providers", [])
                if provider.get("kind") == "workbuddy"
            ),
            None,
        )
        token = str(
            (old or {}).get("api_key")
            or new_bridge_token()
        )
        bridge = ensure_workbuddy_bridge(
            self.data_dir, token, requested
        )
        workbuddy_provider = build_workbuddy_provider(
            bridge, token, requested
        )
        if old is not None:
            workbuddy_provider["id"] = old["id"]

        providers = [
            provider
            for provider in existing.get("providers", [])
            if provider.get("kind") != "workbuddy"
        ]
        providers.append(workbuddy_provider)
        available = {
            (provider["id"], model["id"]): (provider, model)
            for provider in providers
            for model in provider.get("models", [])
        }
        auto_dispatch = []
        seen_auto = set()
        for item in existing.get("auto_dispatch", []):
            if not isinstance(item, dict):
                continue
            key = (
                str(item.get("provider_id") or ""),
                str(item.get("model_id") or ""),
            )
            if key in seen_auto or key not in available:
                continue
            seen_auto.add(key)
            auto_dispatch.append(
                {"provider_id": key[0], "model_id": key[1]}
            )
        incoming = {
            "providers": providers,
            "auto_dispatch": auto_dispatch,
            "active_model": existing.get("active_model"),
        }
        with self.state_lock:
            return self.save_state(
                incoming, allow_workbuddy_update=True
            )

    def sync_workbuddy_if_available(self) -> Optional[Dict[str, Any]]:
        from .workbuddy import available_workbuddy_regions

        if not available_workbuddy_regions():
            return None
        try:
            return self.import_workbuddy()
        except Exception as error:
            print(
                "[Span Relay] WorkBuddy 自动同步失败："
                f"{error.__class__.__name__}: {error}"
            )
            return None

    def run_startup_tests(
        self, usage_store: Any, only_pending: bool = False
    ) -> Dict[str, Any]:
        """Force-test configured models and reconcile Codex after startup."""
        from .relay import probe_upstream_model

        with self.state_lock:
            state = self.load_state()
            try:
                self.ensure_workbuddy_bridges(state)
            except Exception as error:
                print(
                    "[Span Relay] 无法启动 WorkBuddy 桥接器："
                    f"{error.__class__.__name__}: {error}"
                )
            targets = [
                (provider["id"], model["id"])
                for provider in state.get("providers", [])
                for model in provider.get("models", [])
                if (
                    not only_pending
                    or model.get("verification", {}).get("status")
                    != "passed"
                )
            ]
            meta = state.setdefault("meta", {})
            meta["startup_test"] = {
                "status": "running",
                "started_at": _now(),
                "finished_at": None,
                "total": len(targets),
                "completed": 0,
                "passed": 0,
                "closed": 0,
            }
            self._write_state(state)

        summary = {"total": len(targets), "passed": 0, "closed": 0}
        used_by_epoch = usage_store.quota_usage()
        for completed, (provider_id, model_id) in enumerate(targets, start=1):
            with self.state_lock:
                current = self._read_state_file()
                pair = None
                if current is not None:
                    for provider in current.get("providers", []):
                        if provider.get("id") != provider_id:
                            continue
                        for model in provider.get("models", []):
                            if model.get("id") == model_id:
                                pair = (provider, model)
                                break
                if pair is None:
                    continue
                provider, model = pair
                fingerprint = _model_fingerprint(
                    provider["base_url"],
                    provider.get("api_key", ""),
                    model["id"],
                )
                quota_epoch = str(model.get("quota_epoch") or "")
                quota_key = (provider_id, model_id, quota_epoch)
                limit = model.get("token_quota")
                locally_exhausted = (
                    isinstance(limit, int)
                    and int(used_by_epoch.get(quota_key, 0)) >= limit
                )

            if locally_exhausted:
                result = {
                    "ok": False,
                    "status_code": None,
                    "message": "Token 可用额度已归零",
                    "response": {"body": ""},
                }
                upstream_quota_exhausted = False
                latency_ms = 0
            else:
                probe_started = time.monotonic()
                result = probe_upstream_model(
                    {
                        "base_url": provider["base_url"],
                        "api_key": provider.get("api_key", ""),
                    },
                    model,
                )
                latency_ms = int((time.monotonic() - probe_started) * 1000)
                upstream_quota_exhausted = self._probe_reports_quota_exhausted(
                    result
                )
            passed = result.get("ok") is True

            with self.state_lock:
                latest = self._read_state_file()
                if latest is None:
                    continue
                for latest_provider in latest.get("providers", []):
                    if latest_provider.get("id") != provider_id:
                        continue
                    for latest_model in latest_provider.get("models", []):
                        if latest_model.get("id") != model_id:
                            continue
                        latest_fingerprint = _model_fingerprint(
                            latest_provider["base_url"],
                            latest_provider.get("api_key", ""),
                            latest_model["id"],
                        )
                        if latest_fingerprint != fingerprint:
                            break
                        verification = dict(
                            latest_model.get("verification") or {}
                        )
                        verification["fingerprint"] = fingerprint
                        verification["tested_at"] = _now()
                        previous_status = verification.get("status")
                        activate_on_pass = verification.pop(
                            "activate_on_pass", True
                        )
                        intended_enabled = bool(
                            latest_model.get("enabled") is True
                            or latest_model.get("auto_disabled") is True
                            or (
                                previous_status == "pending"
                                and activate_on_pass is not False
                            )
                        )
                        if passed:
                            verification.update(
                                {
                                    "status": "passed",
                                    "latency_ms": latency_ms,
                                    "message": str(
                                        result.get("message") or "连接成功"
                                    )[:300],
                                }
                            )
                            latest_model["enabled"] = intended_enabled
                            latest_model["auto_disabled"] = False
                            latest_model["auto_disabled_reason"] = ""
                            usage_store.clear_model_block(
                                provider_id, model_id, quota_epoch
                            )
                            summary["passed"] += 1
                        else:
                            reason = str(
                                result.get("message") or "启动强制测试失败"
                            )[:300]
                            if locally_exhausted:
                                status = "no_quota"
                                reason = "Token 可用额度已归零"
                            elif upstream_quota_exhausted:
                                status = "no_quota"
                                usage_store.block_model(
                                    provider_id,
                                    model_id,
                                    quota_epoch,
                                    reason,
                                )
                            else:
                                status = "failed"
                            verification.update(
                                {
                                    "status": status,
                                    "latency_ms": latency_ms,
                                    "message": reason,
                                }
                            )
                            latest_model["verification"] = verification
                            if intended_enabled:
                                latest_model["enabled"] = False
                                latest_model["auto_disabled"] = True
                                latest_model["auto_disabled_reason"] = reason
                            summary["closed"] += 1
                        latest_model["verification"] = verification
                        break
                startup = latest.setdefault("meta", {}).setdefault(
                    "startup_test", {}
                )
                startup.update(
                    {
                        "completed": completed,
                        "passed": summary["passed"],
                        "closed": summary["closed"],
                    }
                )
                _select_active(latest)
                latest_meta = latest.setdefault("meta", {})
                if completed == len(targets):
                    preferred_active = latest_meta.pop(
                        "preferred_active_model", None
                    )
                else:
                    preferred_active = latest_meta.get(
                        "preferred_active_model"
                    )
                available_active_ids = {
                    model["id"]
                    for provider in latest.get("providers", [])
                    for model in provider.get("models", [])
                    if model.get("enabled") is True
                    and isinstance(model.get("verification"), dict)
                    and model["verification"].get("status") == "passed"
                }
                if auto_dispatch_model(latest) is not None:
                    available_active_ids.add(AUTO_DISPATCH_ID)
                if preferred_active in available_active_ids:
                    latest["active_model"] = preferred_active
                self._write_state(latest)

        with self.state_lock:
            latest = self._read_state_file()
            if latest is None:
                latest = _empty_state()
            startup = latest.setdefault("meta", {}).setdefault(
                "startup_test", {}
            )
            startup.update(
                {
                    "status": "completed",
                    "finished_at": _now(),
                    "total": summary["total"],
                    "completed": summary["total"],
                    "passed": summary["passed"],
                    "closed": summary["closed"],
                }
            )
            self._write_state(latest)
            if any(
                model.get("enabled") is True
                and model.get("verification", {}).get("status") == "passed"
                for provider in latest.get("providers", [])
                for model in provider.get("models", [])
            ):
                self.apply()
            else:
                self.codex_home.mkdir(parents=True, exist_ok=True)
                _atomic_write(
                    self.models_path,
                    json.dumps({"models": []}, ensure_ascii=False, indent=2)
                    + "\n",
                    0o600,
                )
        return summary

    def _ensure_backup(self) -> None:
        if self.backup_manifest.is_file():
            return
        _private_dir(self.data_dir)
        _private_dir(self.backup_dir)
        manifest = {
            "created_at": _now(),
            "config_existed": self.config_path.is_file(),
            "models_existed": self.models_path.is_file(),
        }
        if manifest["config_existed"]:
            shutil.copy2(str(self.config_path), str(self.backup_config))
            os.chmod(str(self.backup_config), 0o600)
        if manifest["models_existed"]:
            shutil.copy2(str(self.models_path), str(self.backup_models))
            os.chmod(str(self.backup_models), 0o600)
        _atomic_write(
            self.backup_manifest,
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
            0o600,
        )

    def apply(self) -> Dict[str, Any]:
        state = self.load_state()
        if not state["providers"]:
            raise ManagerError("请先添加第三方服务商")
        _validate_codex_model_identifiers(state)
        enabled_model_count = sum(
            1
            for provider in state["providers"]
            for model in provider["models"]
            if model.get("enabled") is True
            and model.get("verification", {}).get("status") == "passed"
        )
        if not enabled_model_count or not state["active_model"]:
            raise ManagerError("请先在“配置模型”页启用至少一个已通过测试的模型")
        active_codex_model = _codex_identifier_for_active_model(state)

        self._ensure_backup()
        self.codex_home.mkdir(parents=True, exist_ok=True)
        original = ""
        if self.config_path.is_file():
            original = self.config_path.read_text(encoding="utf-8")
        config_text = build_config_text(
            original, state, self.models_path, self.relay_base_url
        )
        catalog_text = (
            json.dumps(build_model_catalog(state), ensure_ascii=False, indent=2)
            + "\n"
        )
        json.loads(catalog_text)

        # Replace the catalog before config. The original backup remains
        # available if a process interruption occurs between the two writes.
        _atomic_write(self.models_path, catalog_text, 0o600)
        _atomic_write(self.config_path, config_text, 0o600)

        state["meta"]["applied_at"] = _now()
        state["meta"]["applied_provider_id"] = (
            SERVICE_ID
        )
        state["meta"]["applied_relay_url"] = self.relay_base_url
        state["meta"]["applied_model"] = active_codex_model
        state["meta"]["imported"] = False
        state["meta"].pop("migrated_from_version", None)
        self._preserve_previous_state_format()
        _private_dir(self.data_dir)
        _atomic_write(
            self.state_path,
            json.dumps(state, ensure_ascii=False, indent=2) + "\n",
            0o600,
        )
        return state

    def restore(self) -> Dict[str, Any]:
        if not self.backup_manifest.is_file():
            raise ManagerError("还没有可恢复的备份")
        try:
            manifest = json.loads(
                self.backup_manifest.read_text(encoding="utf-8")
            )
        except (OSError, ValueError):
            raise ManagerError("备份清单损坏，无法恢复")

        self.codex_home.mkdir(parents=True, exist_ok=True)
        if manifest.get("config_existed"):
            if not self.backup_config.is_file():
                raise ManagerError("备份缺少 config.toml，无法恢复")
            original = self.backup_config.read_text(encoding="utf-8")
            native_backup = ""
            native_backup_path = (
                self.codex_home / "backup-deepseek" / "config.toml"
            )
            if native_backup_path.is_file():
                try:
                    native_backup = native_backup_path.read_text(
                        encoding="utf-8"
                    )
                except (OSError, UnicodeError):
                    native_backup = ""
            restored = _strip_openai_model_overrides(
                original, native_backup or None
            )
            _atomic_write(self.config_path, restored, 0o600)
        else:
            try:
                self.config_path.unlink()
            except FileNotFoundError:
                pass

        # The backup catalog can belong to DeepSeek or another third party.
        # Official Codex desktop supplies its own OpenAI catalog, so remove the
        # custom override instead of restoring that stale catalog.
        try:
            self.models_path.unlink()
        except FileNotFoundError:
            pass

        state = self.load_state()
        state["meta"].pop("applied_at", None)
        state["meta"].pop("applied_provider_id", None)
        state["meta"].pop("applied_relay_url", None)
        state["meta"].pop("applied_model", None)
        state["meta"].pop("migrated_from_version", None)
        self._preserve_previous_state_format()
        _private_dir(self.data_dir)
        _atomic_write(
            self.state_path,
            json.dumps(state, ensure_ascii=False, indent=2) + "\n",
            0o600,
        )
        return state

    def public_state(self, state: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        state = state if state is not None else self.load_state()
        result = sanitized_state(state)
        meta = result["meta"]
        result["runtime"] = {
            "app_version": APP_VERSION,
            "service_name": SERVICE_NAME,
            "service_id": SERVICE_ID,
            "relay_base_url": self.relay_base_url,
            "codex_home": str(self.codex_home),
            "data_dir": str(self.data_dir),
            "config_path": str(self.config_path),
            "models_path": str(self.models_path),
            "backup_available": self.backup_manifest.is_file(),
            "config_exists": self.config_path.is_file(),
            "imported": bool(meta.get("imported")),
            "migration_pending": "migrated_from_version" in meta,
        }
        return result
