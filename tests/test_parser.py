from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from goalcal.llm import parser as parser_mod
from goalcal.llm.action import Action

TZ = ZoneInfo("Asia/Shanghai")
NOW = datetime(2026, 10, 21, 9, 0, tzinfo=TZ)


def test_reconcile_start_is_overwritten_by_natdate():
    action = Action(
        intent="add_event",
        title="开会",
        when_text="明天10点",
        start=datetime(2026, 11, 5, 10, 0, tzinfo=TZ),
        confidence=0.9,
    )
    out = parser_mod.reconcile_dates(action, "明天10点开会", NOW).normalized(NOW)
    assert out.start == datetime(2026, 10, 22, 10, 0, tzinfo=TZ)
    assert out.confidence == 0.9


def test_reconcile_date_kept_with_lower_confidence_when_natdate_fails():
    llm_start = datetime(2026, 10, 30, 9, 0, tzinfo=TZ)
    action = Action(
        intent="add_event",
        title="review",
        when_text="after my class",
        start=llm_start,
        confidence=0.9,
    )
    out = parser_mod.reconcile_dates(action, "add a review after my class", NOW).normalized(NOW)
    assert out.start == llm_start
    assert out.confidence == 0.9 - parser_mod.LLM_DATE_PENALTY


def test_reconcile_goal_deadline_comes_from_natdate():
    action = Action(
        intent="create_goal",
        title="Publish my first short video",
        when_text="in 30 days",
        deadline=datetime(2026, 12, 25).date(),
        confidence=0.9,
    )
    out = parser_mod.reconcile_dates(
        action, "I want to publish my first short video in 30 days", NOW
    ).normalized(NOW)
    assert out.deadline.isoformat() == "2026-11-20"


def test_normalized_fills_missing_end():
    action = Action(
        intent="add_event",
        title="x",
        start=datetime(2026, 10, 22, 10, 0),
    ).normalized(NOW)
    assert action.start.tzinfo is not None
    assert action.duration_min == 60
    assert action.end.hour == 11
