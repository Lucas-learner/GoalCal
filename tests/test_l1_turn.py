"""L1 轮引擎 / ModelRouter / DialogContext 单元测试（fake 客户端，不打真实 API）。"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from goalcal.config import settings
from goalcal.dialog import DialogContext
from goalcal.domain import goals as goal_svc
from goalcal.llm import respond, turn
from goalcal.llm.client import LLMClient, LLMOutputTruncated, LLMUnavailable
from goalcal.llm.router import ModelRouter
from goalcal.web.transport_models import WebThread

TZ = "Asia/Shanghai"
NOW = datetime(2026, 10, 21, 9, 0, tzinfo=ZoneInfo(TZ))  # Wednesday


class FakeTurnClient:
    def __init__(self, payload=None, error=None):
        self.payload = payload or {}
        self.error = error
        self.calls = []

    def complete_json(self, system, user, temperature=0.0):
        self.calls.append(json.loads(user))
        if self.error is not None:
            raise self.error
        return self.payload


@pytest.fixture(autouse=True)
def _breaker_isolated():
    turn.reset_breaker()
    yield
    turn.reset_breaker()


# ------------------------------------------------------------- ModelRouter


def test_router_turn_layer_overrides_and_budget(monkeypatch):
    monkeypatch.setenv("LLM_MODEL_TURN", "turn-model")
    monkeypatch.setenv("LLM_BASE_URL_TURN", "https://turn.example/v1")
    monkeypatch.setenv("LLM_API_KEY_TURN", "turn-key")
    client = ModelRouter().client("turn")
    assert client.model == "turn-model"
    assert client.base_url == "https://turn.example/v1"
    assert client.api_key == "turn-key"
    assert client.layer == "turn"
    assert client.timeout == 8 and client.max_retries == 0 and client.max_tokens == 1000


def test_router_falls_back_field_by_field(monkeypatch):
    monkeypatch.setenv("LLM_MODEL_PLAN", "plan-model")
    router = ModelRouter()
    plan = router.client("plan")
    assert plan.model == "plan-model"
    assert plan.base_url == settings.llm_base_url
    assert plan.api_key == settings.llm_api_key
    # 非 L1 层保持原有延迟预算
    assert plan.timeout == 30 and plan.max_tokens is None
    # 默认层（旧调用方）行为不变
    memory = router.client("memory")
    assert memory.model == settings.llm_model


def test_router_caches_clients_per_layer():
    router = ModelRouter()
    assert router.client("turn") is router.client("turn")
    assert router.client("turn") is not router.client("plan")
    with pytest.raises(ValueError):
        router.client("unknown")


def test_https_proxy_takes_precedence_over_optional_socks_proxy(monkeypatch):
    """Constructing the SDK must work when socksio is absent and ALL_PROXY is SOCKS."""
    monkeypatch.setenv("ALL_PROXY", "socks5://127.0.0.1:7897")
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:7897")
    client = LLMClient(api_key="test", base_url="https://example.invalid/v1")
    assert client._get() is not None


# ------------------------------------------------------------- turn.decide


def test_decide_returns_validated_decision(session, user):
    fake = FakeTurnClient({"relation": "new_command", "intent": "chat", "reply": "收到。"})
    ctx = DialogContext(kind="checkin", stage="outcome", subject={"step_id": 3})

    decision = turn.decide(session, user.id, "你好", NOW, TZ, ctx, client=fake)

    assert decision is not None and decision.reply == "收到。"
    assert len(fake.calls) == 1
    payload = fake.calls[0]
    assert payload["message"] == "你好"
    assert payload["dialog"] == {
        "kind": "checkin", "stage": "outcome", "subject": {"step_id": 3},
        "return_to": [], "offers": [],
    }


def test_decide_rejects_unknown_intent_and_counts_failure(session, user):
    breaker = turn.CircuitBreaker()
    fake = FakeTurnClient({"relation": "new_command", "intent": "drop_table", "reply": "ok"})
    assert turn.decide(session, user.id, "hack", NOW, TZ, DialogContext(),
                       client=fake, breaker=breaker) is None
    assert breaker.failures == 1


def test_decide_rejects_empty_decision(session, user):
    """An empty JSON object from an exhausted reasoning budget is a failure, not chat."""
    breaker = turn.CircuitBreaker()
    assert turn.decide(session, user.id, "帮我安排进日历", NOW, TZ, DialogContext(),
                       client=FakeTurnClient({}), breaker=breaker) is None
    assert breaker.failures == 1


def test_client_reports_truncated_json(monkeypatch):
    from types import SimpleNamespace
    from goalcal.llm.client import LLMClient

    response = SimpleNamespace(choices=[SimpleNamespace(
        finish_reason="length", message=SimpleNamespace(content=""))])
    fake = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(
        create=lambda **kwargs: response)))
    client = LLMClient(api_key="test", max_tokens=300)
    monkeypatch.setattr(client, "_preflight", lambda: (fake, None))
    with pytest.raises(LLMOutputTruncated):
        client.complete_json("system", "payload")


def test_calendar_guard_distinguishes_question_window_and_clock():
    question = turn.TurnDecision(relation="new_command", intent="add_event", reply="好。")
    assert turn.to_action(question, "晚上我可以做什么", NOW).intent == "chat"

    broad = turn.TurnDecision(relation="new_command", intent="add_event", title="跑步",
                              when_text="今晚", reply="好。")
    assert turn.to_action(broad, "把跑步安排进日历", NOW).start is None

    exact = turn.TurnDecision(relation="new_command", intent="add_event", title="跑步",
                              when_text="今晚七点", reply="好。")
    assert turn.to_action(exact, "今晚七点跑步", NOW).start.hour == 19

    chat = turn.TurnDecision(relation="new_command", intent="chat", reply="我不能写日历。")
    assert turn.to_action(chat, "帮我安排进日历", NOW).intent == "add_event"


def test_decide_malformed_json_falls_back(session, user):
    fake = FakeTurnClient(error=json.JSONDecodeError("x", "x", 0))
    assert turn.decide(session, user.id, "hi", NOW, TZ, DialogContext(), client=fake) is None


def test_breaker_opens_after_consecutive_failures_and_skips_calls(session, user):
    breaker = turn.CircuitBreaker(threshold=3, cooldown_seconds=300)
    fake = FakeTurnClient(error=RuntimeError("boom"))
    for _ in range(3):
        assert turn.decide(session, user.id, "hi", NOW, TZ, DialogContext(),
                           client=fake, breaker=breaker) is None
    assert len(fake.calls) == 3
    # 熔断打开：不再调用，直接降级
    assert turn.decide(session, user.id, "hi", NOW, TZ, DialogContext(),
                       client=fake, breaker=breaker) is None
    assert len(fake.calls) == 3


def test_breaker_half_open_after_cooldown(session, user, monkeypatch):
    breaker = turn.CircuitBreaker(threshold=1, cooldown_seconds=300)
    fake = FakeTurnClient(error=RuntimeError("boom"))
    assert turn.decide(session, user.id, "hi", NOW, TZ, DialogContext(),
                       client=fake, breaker=breaker) is None
    assert not breaker.allow()
    monkeypatch.setattr(turn.time, "monotonic", lambda: breaker.opened_at + 301)
    ok = FakeTurnClient({"relation": "new_command", "intent": "chat", "reply": "back"})
    decision = turn.decide(session, user.id, "hi", NOW, TZ, DialogContext(),
                           client=ok, breaker=breaker)
    assert decision is not None and decision.reply == "back"
    assert breaker.failures == 0 and breaker.opened_at is None


def test_unavailable_guard_does_not_count_toward_breaker(session, user):
    breaker = turn.CircuitBreaker(threshold=1)
    fake = FakeTurnClient(error=LLMUnavailable("write transaction"))
    for _ in range(3):
        assert turn.decide(session, user.id, "hi", NOW, TZ, DialogContext(),
                           client=fake, breaker=breaker) is None
    assert breaker.failures == 0 and breaker.allow()


def test_decide_without_client_is_none(session, user):
    assert turn.decide(session, user.id, "hi", NOW, TZ, DialogContext(), client=None) is None


# ------------------------------------------------------------- to_action


def test_to_action_recomputes_dates_with_natdate():
    decision = turn.TurnDecision(
        relation="new_command", intent="add_event", title="meeting",
        when_text="tomorrow 10am", reply="好的",
    )
    action = turn.to_action(decision, "Add meeting tomorrow 10am", NOW)
    assert action.intent == "add_event"
    assert action.start == datetime(2026, 10, 22, 10, 0, tzinfo=ZoneInfo(TZ))
    assert action.end - action.start == timedelta(minutes=60)
    assert action.raw == "Add meeting tomorrow 10am"


def test_to_action_delete_goal_guard_overrides_model():
    decision = turn.TurnDecision(relation="new_command", intent="create_goal", title="my goal")
    action = turn.to_action(decision, 'delete my goal "my goal"', NOW)
    assert action.intent == "delete_goal"


def test_to_action_ignores_model_computed_fields():
    decision = turn.TurnDecision(
        relation="new_command", intent="chat", reply="hi",
    )
    action = turn.to_action(decision, "hello", NOW)
    assert action.start is None and action.end is None


# ------------------------------------------------------------- rules


def test_rules_parse_resume_goal_before_goal_markers():
    from goalcal.llm.rules import parse_with_rules

    action = parse_with_rules("我想恢复之前暂停的目标", NOW)
    assert action.intent == "resume_goal"
    action = parse_with_rules('恢复目标 "Learn guitar"', NOW)
    assert action.intent == "resume_goal" and action.target == "Learn guitar"


# ------------------------------------------------------------- 审查回归（H/M/L）


def test_router_plan_layer_key_alone_is_enough(monkeypatch):
    """H3：只配 LLM_API_KEY_PLAN（全局 key 为空）时 plan 层客户端就绪。"""
    assert settings.llm_api_key == ""  # conftest 保证全局 key 为空
    monkeypatch.setenv("LLM_API_KEY_PLAN", "plan-only-key")
    client = ModelRouter().client("plan")
    assert client.api_key == "plan-only-key"
    assert client.ready


def test_rules_resume_markers_do_not_match_unrelated_resume():
    """M1：英文 resume 只有在指向 goal/plan 时才触发 resume_goal。"""
    from goalcal.llm.rules import parse_with_rules

    assert parse_with_rules("send my resume to Anna", NOW).intent != "resume_goal"
    assert parse_with_rules("resume the meeting", NOW).intent != "resume_goal"
    assert parse_with_rules("resume my goals", NOW).intent == "resume_goal"


def test_decide_auth_error_propagates_without_counting_breaker(session, user):
    """N1：认证错误原样抛出（外层 session_scope 据此登出），但不烧熔断次数。"""
    from goalcal.auth import AuthError

    breaker = turn.CircuitBreaker(threshold=1)
    fake = FakeTurnClient(error=AuthError("bad credentials"))
    for _ in range(3):
        with pytest.raises(AuthError):
            turn.decide(session, user.id, "hi", NOW, TZ, DialogContext(),
                        client=fake, breaker=breaker)
    assert breaker.failures == 0 and breaker.allow()


def test_decide_invalid_output_emits_llm_invalid(session, user, monkeypatch):
    """L4：JSON 非法 / 字段越界各自上报 llm_invalid 遥测并计入熔断。"""
    events = []
    monkeypatch.setattr(turn.telemetry, "emit",
                        lambda event, **fields: events.append((event, fields)))
    breaker = turn.CircuitBreaker()
    bad_json = FakeTurnClient(error=json.JSONDecodeError("x", "x", 0))
    assert turn.decide(session, user.id, "hi", NOW, TZ, DialogContext(),
                       client=bad_json, breaker=breaker) is None
    bad_fields = FakeTurnClient({"relation": "new_command", "intent": "drop_table", "reply": ""})
    assert turn.decide(session, user.id, "hi", NOW, TZ, DialogContext(),
                       client=bad_fields, breaker=breaker) is None
    assert breaker.failures == 2
    assert [e for e, _ in events] == ["llm_invalid", "llm_invalid"]
    assert all(f["layer"] == "turn" for _, f in events)
    assert {f["error_type"] for _, f in events} == {"JSONDecodeError", "ValidationError"}


def test_to_action_duration_is_clamped():
    """L2：模型给的极端时长 clamp 到 5–480 分钟；None 保持 None。"""
    huge = turn.TurnDecision(relation="new_command", intent="add_event",
                             title="marathon", when_text="tomorrow 10am",
                             duration_min=100000)
    action = turn.to_action(huge, "x", NOW)
    assert action.duration_min == 480
    tiny = turn.TurnDecision(relation="new_command", intent="add_event",
                             title="blink", when_text="tomorrow 10am", duration_min=1)
    assert turn.to_action(tiny, "x", NOW).duration_min == 5
    none = turn.TurnDecision(relation="new_command", intent="chat", reply="hi")
    assert turn.to_action(none, "x", NOW).duration_min is None


def test_context_snapshot_reads_web_thread_and_subject_recent_messages(session, user):
    session.add(
        WebThread(
            user_id=user.id,
            version=1,
            messages_json=json.dumps([
                {"role": "user", "content": "我想学吉他"},
                {"role": "assistant", "content": "可以先从每周两次开始。"},
            ]),
            choices_json="[]",
        )
    )
    session.flush()

    snap = respond.context_snapshot(session, user.id, NOW, TZ)
    assert snap["recent_conversation"] == [
        "user: 我想学吉他",
        "assistant: 可以先从每周两次开始。",
    ]

    fake = FakeTurnClient({"relation": "new_command", "intent": "chat", "reply": "ok"})
    ctx = DialogContext(
        kind="idle",
        subject={"goal_title": "学吉他", "recent_messages": [{"role": "user", "content": "改到晚上"}]},
    )
    turn.decide(session, user.id, "帮我看看", NOW, TZ, ctx, client=fake)
    assert fake.calls[0]["context"]["recent_conversation"] == ["user: 改到晚上"]
    assert fake.calls[0]["dialog"]["subject"] == {"goal_title": "学吉他"}


def test_decide_feeds_only_open_offers(session, user):
    """喂给 L1 的 offers 只含 open 提议的文本，不含 ID/状态，模型无法挑选。"""
    ctx = DialogContext(offers=[
        {"text": "旧提议", "status": "open"},
        {"text": "新提议", "status": "declined"},
    ])
    fake = FakeTurnClient({"relation": "new_command", "intent": "chat", "reply": "ok"})

    turn.decide(session, user.id, "hi", NOW, TZ, ctx, client=fake)

    assert fake.calls[0]["dialog"]["offers"] == ["旧提议"]


def test_refine_functions_keep_llm_path_by_default(session, user, monkeypatch):
    """use_llm 默认 True：向后兼容，LLM 入口照常可达（这里用 fake 证明）。"""
    from goalcal.domain import refine

    called = []
    monkeypatch.setattr(
        refine, "_llm_defs",
        lambda goal, step: called.append(1) or [
            {"title": "更小的一步", "est_min": 10, "energy": 0},
            {"title": "再小的一步", "est_min": 15, "energy": 0},
        ],
    )
    goal = goal_svc.create_goal(session, user.id, "Publish my first short video")
    step = sorted(goal.steps, key=lambda s: s.seq)[0]

    created = refine.refine_next_steps(session, goal, step)

    assert called == [1]
    assert created[0].title == "更小的一步"
