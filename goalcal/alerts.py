"""Zero-dependency Feishu custom bot alerting for GoalCal server anomalies.

Delivers interactive cards asynchronously with per-key cooldown deduplication so
repeated outages (SMTP, LLM provider, background sync, unhandled 500s) alert the
operator promptly without flooding the group or blocking user requests.
"""
from __future__ import annotations

import base64
from datetime import datetime, timezone
import hashlib
import hmac
import json
import logging
import os
import threading
import time
import urllib.error
import urllib.request

from .config import settings

_LOG = logging.getLogger("goalcal.alerts")

_LEVEL_COLORS = {
    "info": "blue",
    "ok": "green",
    "warn": "orange",
    "error": "red",
}

DEFAULT_COOLDOWN_SECONDS = 300
_MAX_STATE_KEYS = 256
_lock = threading.Lock()
# dedupe_key -> (last_sent_monotonic, suppressed_count)
_dedupe_state: dict[str, tuple[float, int]] = {}


def webhook_config() -> tuple[str, str]:
    """Return (webhook_url, optional_secret) if alerting is enabled for this process."""
    if settings.desktop:
        return "", ""
    url = (
        os.getenv("GOALCAL_FEISHU_WEBHOOK_URL")
        or os.getenv("FEISHU_WEBHOOK_GOALCAL")
        or ""
    ).strip()
    if not url:
        return "", ""
    secret = (
        os.getenv("GOALCAL_FEISHU_WEBHOOK_SECRET")
        or os.getenv("FEISHU_WEBHOOK_SECRET_GOALCAL")
        or ""
    ).strip()
    return url, secret


def configured() -> bool:
    return bool(webhook_config()[0])


def _default_cooldown() -> int:
    raw = os.getenv("GOALCAL_ALERT_COOLDOWN_SECONDS", "").strip()
    if raw:
        try:
            return max(0, min(86400, int(raw)))
        except ValueError:
            pass
    return DEFAULT_COOLDOWN_SECONDS


def _admin_url() -> str:
    base = os.getenv("GOALCAL_PUBLIC_URL", "").strip().rstrip("/")
    if not base:
        return ""
    return f"{base}/admin/"


def _env_label() -> str:
    return "production" if settings.production else "dev"


def reset_dedupe_state() -> None:
    """Clear in-memory deduplication state (used in tests)."""
    with _lock:
        _dedupe_state.clear()


def _check_dedupe(dedupe_key: str | None, cooldown_seconds: int) -> tuple[bool, int]:
    """Return (should_send, suppressed_since_last)."""
    if not dedupe_key or cooldown_seconds <= 0:
        return True, 0
    now = time.monotonic()
    with _lock:
        entry = _dedupe_state.get(dedupe_key)
        if entry is not None:
            last_sent, suppressed = entry
            if now - last_sent < cooldown_seconds:
                _dedupe_state[dedupe_key] = (last_sent, suppressed + 1)
                return False, 0
            _dedupe_state[dedupe_key] = (now, 0)
            return True, suppressed
        if len(_dedupe_state) >= _MAX_STATE_KEYS:
            # Evict oldest entry to keep memory strictly bounded.
            oldest = min(_dedupe_state.items(), key=lambda kv: kv[1][0])[0]
            _dedupe_state.pop(oldest, None)
        _dedupe_state[dedupe_key] = (now, 0)
        return True, 0


def build_payload(
    title: str,
    body: str,
    *,
    level: str = "error",
    url: str = "",
    url_label: str = "打开管理后台",
    source: str = "GoalCal",
    secret: str = "",
) -> dict:
    """Build Feishu interactive card payload matching ~/.local/bin/notify."""
    template = _LEVEL_COLORS.get(level, "red")
    clean_title = (title or "GoalCal 异常告警").strip()[:120]
    clean_body = (body or "").strip()[:3000]
    elements: list[dict] = [{"tag": "markdown", "content": clean_body}]
    if url:
        elements.append({
            "tag": "action",
            "actions": [{
                "tag": "button",
                "text": {"tag": "plain_text", "content": (url_label or "打开查看")[:40]},
                "type": "primary",
                "url": url,
            }],
        })
    ts_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    note = f"来源项目：{source} · 环境：{_env_label()} · {ts_utc}"
    elements.append({
        "tag": "note",
        "elements": [{"tag": "plain_text", "content": note}],
    })
    payload: dict = {
        "msg_type": "interactive",
        "card": {
            "config": {"wide_screen_mode": True},
            "header": {
                "template": template,
                "title": {"tag": "plain_text", "content": clean_title},
            },
            "elements": elements,
        },
    }
    if secret:
        ts = str(int(time.time()))
        string_to_sign = f"{ts}\n{secret}".encode("utf-8")
        sig = hmac.new(string_to_sign, digestmod=hashlib.sha256).digest()
        payload["timestamp"] = ts
        payload["sign"] = base64.b64encode(sig).decode("utf-8")
    return payload


def _post_feishu(webhook_url: str, payload: dict, *, timeout: float = 8.0) -> dict:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        webhook_url,
        data=data,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", "replace")
    parsed = json.loads(raw) if raw else {}
    code = parsed.get("code", parsed.get("StatusCode", 0))
    if code not in (0, None):
        raise RuntimeError(f"Feishu error ({code}): {parsed.get('msg') or parsed.get('StatusMessage') or raw[:120]}")
    return parsed


def _deliver(webhook_url: str, payload: dict, timeout: float) -> bool:
    try:
        _post_feishu(webhook_url, payload, timeout=timeout)
        return True
    except (urllib.error.URLError, RuntimeError, OSError, ValueError) as exc:
        _LOG.warning("feishu_alert_delivery_failed error_type=%s detail=%s", type(exc).__name__, str(exc)[:160])
        return False


def notify(
    title: str,
    body: str,
    *,
    level: str = "error",
    category: str = "general",
    dedupe_key: str | None = None,
    url: str | None = None,
    url_label: str = "打开管理后台",
    cooldown_seconds: int | None = None,
    blocking: bool = False,
    timeout: float = 8.0,
) -> bool:
    """Send a Feishu alert card if configured and not suppressed by cooldown.

    Returns True if delivery was dispatched (or succeeded when blocking=True).
    Never raises exceptions to callers.
    """
    webhook_url, secret = webhook_config()
    if not webhook_url:
        return False

    effective_cooldown = _default_cooldown() if cooldown_seconds is None else max(0, int(cooldown_seconds))
    key = dedupe_key or f"{category}:{title}"
    should_send, suppressed = _check_dedupe(key, effective_cooldown)
    if not should_send:
        return False

    full_body = body.strip()
    if suppressed > 0:
        full_body = f"{full_body}\n\n> 过去冷却窗口内已折叠同类告警 **{suppressed}** 次。"

    target_url = _admin_url() if url is None else url
    payload = build_payload(
        title,
        full_body,
        level=level,
        url=target_url,
        url_label=url_label,
        source=f"GoalCal/{category}",
        secret=secret,
    )
    if blocking:
        return _deliver(webhook_url, payload, timeout)
    threading.Thread(
        target=_deliver,
        args=(webhook_url, payload, timeout),
        name="goalcal-feishu-alert",
        daemon=True,
    ).start()
    return True


def notify_exception(
    *,
    category: str,
    title: str,
    exc: BaseException,
    context: dict[str, object] | None = None,
    level: str = "error",
    dedupe_key: str | None = None,
    blocking: bool = False,
) -> bool:
    """Format a sanitized exception alert without leaking secrets or user content."""
    exc_type = type(exc).__name__
    detail = str(exc).strip().replace("\n", " ")[:220]
    lines = [
        f"**异常类型**：`{exc_type}`",
        f"**摘要**：{detail or '(无详细信息)'}",
    ]
    if context:
        for k, v in context.items():
            if v is not None and str(v).strip() != "":
                lines.append(f"**{k}**：`{str(v).strip()[:120]}`")
    key = dedupe_key or f"{category}:{exc_type}"
    return notify(
        title,
        "\n".join(lines),
        level=level,
        category=category,
        dedupe_key=key,
        blocking=blocking,
    )


__all__ = [
    "DEFAULT_COOLDOWN_SECONDS",
    "build_payload",
    "configured",
    "notify",
    "notify_exception",
    "reset_dedupe_state",
    "webhook_config",
]
