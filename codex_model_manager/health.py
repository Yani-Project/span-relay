from __future__ import annotations

import http.client
import json
import time
from typing import Any, Dict
from urllib import error as urlerror
from urllib import request as urlrequest
from urllib.parse import urlsplit, urlunsplit


def relay_health_url(relay_base_url: str) -> str:
    parsed = urlsplit(relay_base_url)
    return urlunsplit((parsed.scheme, parsed.netloc, "/healthz", "", ""))


def check_relay_health(
    relay_base_url: str, timeout: float = 1.5
) -> Dict[str, Any]:
    """Check only the local Span Relay process and forwarding port.

    This deliberately does not contact any third-party model provider and
    therefore cannot consume upstream quota.
    """
    url = relay_health_url(relay_base_url)
    started = time.monotonic()
    response = None
    try:
        request = urlrequest.Request(
            url,
            headers={"Accept": "application/json"},
            method="GET",
        )
        response = urlrequest.urlopen(request, timeout=timeout)
        status_code = response.status
        raw = response.read(64 * 1024)
        server_header = response.headers.get("Server", "")
        payload = json.loads(raw.decode("utf-8"))
        elapsed = int((time.monotonic() - started) * 1000)
        healthy = (
            200 <= status_code < 300
            and isinstance(payload, dict)
            and payload.get("ok") is True
            and payload.get("service") == "Span Relay"
        )
        version = payload.get("version") if isinstance(payload, dict) else ""
        if not version and server_header.startswith("SpanRelay/"):
            version = server_header.split("/", 1)[1].split(" ", 1)[0]
        return {
            "reachable": True,
            "healthy": healthy,
            "status_code": status_code,
            "latency_ms": elapsed,
            "version": str(version or ""),
            "message": "Span Relay 本机转发服务正常"
            if healthy
            else "端口有响应，但返回内容不是 Span Relay 健康信息",
        }
    except urlerror.HTTPError as exc:
        elapsed = int((time.monotonic() - started) * 1000)
        return {
            "reachable": True,
            "healthy": False,
            "status_code": exc.code,
            "latency_ms": elapsed,
            "version": "",
            "message": f"Span Relay 健康接口返回 HTTP {exc.code}",
        }
    except (
        OSError,
        urlerror.URLError,
        http.client.HTTPException,
        ValueError,
        UnicodeDecodeError,
    ) as exc:
        elapsed = int((time.monotonic() - started) * 1000)
        return {
            "reachable": False,
            "healthy": False,
            "status_code": None,
            "latency_ms": elapsed,
            "version": "",
            "message": f"无法连接本机 Span Relay（{exc.__class__.__name__}）",
        }
    finally:
        if response is not None:
            response.close()
