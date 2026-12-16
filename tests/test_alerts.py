"""Tests for Feishu anomaly alerting, deduplication, and server error hooks."""

from dataclasses import replace

from goalcal import alerts, config


def test_build_payload_includes_card_and_optional_signature():
    payload = alerts.build_payload(
        "SMTP 发送失败",
        "**异常类型**：`MailerError`",
        level="error",
        url="https://goalcal.zhang.sarl/admin/",
        source="GoalCal/auth_otp",
        secret="SEC-test-secret",
    )
    assert payload["msg_type"] == "interactive"
    assert payload["card"]["header"]["template"] == "red"
    assert payload["card"]["header"]["title"]["content"] == "SMTP 发送失败"
    assert payload["timestamp"] and payload["sign"]
    assert any(el.get("tag") == "action" for el in payload["card"]["elements"])


def test_notify_deduplicates_within_cooldown_and_reports_suppressed(monkeypatch):
    alerts.reset_dedupe_state()
    monkeypatch.setenv("GOALCAL_FEISHU_WEBHOOK_URL", "https://open.feishu.cn/open-apis/bot/v2/hook/test-hook")
    monkeypatch.setenv("GOALCAL_PUBLIC_URL", "https://goalcal.zhang.sarl")
    monkeypatch.setattr(alerts, "settings", replace(config.settings, desktop=False, production=True))

    now = [1000.0]
    monkeypatch.setattr(alerts.time, "monotonic", lambda: now[0])
    sent = []
    monkeypatch.setattr(alerts, "_post_feishu", lambda url, payload, timeout=8.0: sent.append((url, payload)) or {"code": 0})

    assert alerts.notify("AI 故障", "详情 1", category="llm", dedupe_key="llm:turn:Timeout", cooldown_seconds=60, blocking=True)
    assert not alerts.notify("AI 故障", "详情 2", category="llm", dedupe_key="llm:turn:Timeout", cooldown_seconds=60, blocking=True)
    assert not alerts.notify("AI 故障", "详情 3", category="llm", dedupe_key="llm:turn:Timeout", cooldown_seconds=60, blocking=True)
    assert len(sent) == 1

    now[0] += 61.0
    assert alerts.notify("AI 故障", "详情 4", category="llm", dedupe_key="llm:turn:Timeout", cooldown_seconds=60, blocking=True)
    assert len(sent) == 2
    markdown = sent[1][1]["card"]["elements"][0]["content"]
    assert "已折叠同类告警 **2** 次" in markdown


def test_notify_disabled_in_desktop_mode_or_when_unconfigured(monkeypatch):
    alerts.reset_dedupe_state()
    monkeypatch.delenv("GOALCAL_FEISHU_WEBHOOK_URL", raising=False)
    monkeypatch.delenv("FEISHU_WEBHOOK_GOALCAL", raising=False)
    assert not alerts.configured()
    assert not alerts.notify("test", "body", blocking=True)

    monkeypatch.setenv("GOALCAL_FEISHU_WEBHOOK_URL", "https://open.feishu.cn/open-apis/bot/v2/hook/test-hook")
    monkeypatch.setattr(alerts, "settings", replace(config.settings, desktop=True))
    assert not alerts.configured()
    assert not alerts.notify("test", "body", blocking=True)


def test_llm_failure_triggers_feishu_alert(monkeypatch):
    from types import SimpleNamespace
    from goalcal.llm.client import LLMClient

    alerts.reset_dedupe_state()
    called = []
    monkeypatch.setattr(alerts, "notify_exception", lambda **kwargs: called.append(kwargs) or True)

    client = LLMClient(api_key="test-key", layer="turn")
    client._client = SimpleNamespace(
        chat=SimpleNamespace(
            completions=SimpleNamespace(
                create=lambda **_kw: (_ for _ in ()).throw(RuntimeError("upstream 502"))
            )
        )
    )
    try:
        client.complete_text("sys", "usr")
    except RuntimeError:
        pass
    assert len(called) == 1
    assert called[0]["category"] == "llm"
    assert called[0]["level"] == "warn"
