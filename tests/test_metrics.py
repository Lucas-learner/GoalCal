"""阶段 3：埋点写入与三个指标（建议接受率 / 72h 恢复率 / 推进率）。"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select

from goalcal import metrics
from goalcal.domain import calendar_service as cal
from goalcal.domain import goals as goal_svc
from goalcal.domain import recovery
from goalcal.models import Event, Interaction, RescheduleLog
from goalcal.timeutil import as_local, as_utc_naive

TZ = "Asia/Shanghai"
NOW = datetime(2026, 10, 21, 9, 0, tzinfo=ZoneInfo(TZ))  # Wednesday


def _interactions(session, kind):
    return list(
        session.scalars(
            select(Interaction).where(Interaction.kind == kind).order_by(Interaction.id)
        )
    )


def _payload(row):
    return json.loads(row.payload)


def _goal_with_steps(session, user, defs):
    step_defs = [
        {
            "seq": i + 1,
            "milestone": "M",
            "title": title,
            "outcome": "",
            "est_min": est,
            "energy": energy,
            "kind": "deep",
        }
        for i, (title, est, energy) in enumerate(defs)
    ]
    return goal_svc.create_goal(
        session, user.id, "My project",
        deadline=NOW.date() + timedelta(days=30),
        step_defs=step_defs, template_key="llm",
    )


def _overdue_block(session, user, step, start=None):
    start = start or NOW - timedelta(hours=16)  # 昨天 17:00
    return cal.create_event(
        session, user.id, f"{step.goal.title}: {step.title}",
        start, start + timedelta(minutes=step.est_min),
        kind="block", source="proposal", step_id=step.id, tz=TZ,
    )


def _resolved_block(session, user, status, start, minutes=60, end=None):
    ev = cal.create_event(
        session, user.id, "block", start, end or start + timedelta(minutes=minutes),
        kind="block", tz=TZ,
    )
    ev.status = status
    ev.resolved_at = as_utc_naive(NOW, TZ)
    session.flush()
    return ev


def _reschedule(session, old_ev, new_start):
    """new_start 传 timedelta 时按 原块 end + 偏移 计算（aware，避免被当成UTC）。"""
    if isinstance(new_start, timedelta):
        new_start = as_local(old_ev.end_utc, TZ) + new_start
    new_ev = cal.create_event(
        session, old_ev.user_id, old_ev.title, new_start,
        new_start + (old_ev.end_utc - old_ev.start_utc),
        kind="block", source="proposal", step_id=old_ev.step_id, tz=TZ,
    )
    session.add(
        RescheduleLog(event_id=old_ev.id, new_event_id=new_ev.id, reason="tired", auto=False)
    )
    session.flush()
    return new_ev


# ------------------------------------------------------------ 埋点写入


def test_record_writes_ts_sim_and_wall(session, user):
    metrics.record(session, user.id, metrics.PARSE, NOW, payload={"intent": "chat"})

    row = session.scalar(select(Interaction))
    assert row.user_id == user.id
    assert row.ts_sim == as_utc_naive(NOW, TZ)  # 时间机器口径，UTC naive
    assert row.ts_wall is not None
    assert _payload(row) == {"intent": "chat"}


def test_block_outcome_recorded_and_reason_backfilled(session, user):
    goal = _goal_with_steps(session, user, [("写脚本", 60, 1)])
    step = sorted(goal.steps, key=lambda s: s.seq)[0]
    ev = _overdue_block(session, user, step)

    recovery.resolve_block(session, ev, "missed", as_utc_naive(NOW, TZ))

    rows = _interactions(session, metrics.BLOCK_OUTCOME)
    assert len(rows) == 1
    assert rows[0].event_id == ev.id and rows[0].step_id == step.id
    assert _payload(rows[0]) == {"outcome": "missed"}

    recovery.attach_reason(session, ev.id, "tired")
    assert _payload(rows[0]) == {"outcome": "missed", "reason": "tired"}


# ------------------------------------------------------------ 建议接受率


def test_acceptance_rate_none_without_proposals(session, user):
    assert metrics.acceptance_rate(session, user.id, NOW) is None


def test_acceptance_rate_counts_only_window(session, user):
    # 8 天前（窗口外）的展示不计入分母
    metrics.record(session, user.id, metrics.PROPOSAL_SHOWN, NOW - timedelta(days=8))
    metrics.record(session, user.id, metrics.PROPOSAL_SHOWN, NOW)
    metrics.record(session, user.id, metrics.PROPOSAL_ACCEPTED, NOW)

    assert metrics.acceptance_rate(session, user.id, NOW) == 1.0
    assert metrics.acceptance_rate(session, user.id, NOW, days=10) == 0.5


# ------------------------------------------------------------ 72h 恢复率


def test_recovery_rate_none_without_missed_blocks(session, user):
    assert metrics.recovery_rate_72h(session, user.id, NOW) is None


def test_recovery_rate_72h_boundary_counts(session, user):
    old = _resolved_block(session, user, "missed", NOW - timedelta(hours=20))
    # 新块 start - 原块 end 正好 72h：算恢复
    _reschedule(session, old, timedelta(hours=72))

    assert metrics.recovery_rate_72h(session, user.id, NOW) == 1.0


def test_recovery_rate_over_72h_does_not_count(session, user):
    old = _resolved_block(session, user, "missed", NOW - timedelta(hours=20))
    _reschedule(session, old, timedelta(hours=72, minutes=1))
    no_log = _resolved_block(session, user, "partial", NOW - timedelta(hours=10))
    assert no_log.status == "partial"

    assert metrics.recovery_rate_72h(session, user.id, NOW) == 0.0


def test_recovery_rate_uses_resolved_at_window(session, user):
    old = _resolved_block(session, user, "missed", NOW - timedelta(hours=20))
    _reschedule(session, old, NOW + timedelta(hours=2))

    assert metrics.recovery_rate_72h(session, user.id, NOW) == 1.0
    # 快进到 8 天后：签到时刻落在窗口外，分母为 0
    assert metrics.recovery_rate_72h(session, user.id, NOW + timedelta(days=8)) is None


# ------------------------------------------------------------ 推进率


def test_progress_rate_done_over_all_resolved(session, user):
    _resolved_block(session, user, "done", NOW - timedelta(hours=3), minutes=60)
    _resolved_block(session, user, "partial", NOW - timedelta(hours=2), minutes=30)
    _resolved_block(session, user, "missed", NOW - timedelta(hours=1), minutes=30)

    assert metrics.progress_rate(session, user.id, NOW) == 0.5


def test_progress_rate_none_without_resolved_blocks(session, user):
    _resolved_block(session, user, "planned", NOW - timedelta(hours=1))
    assert metrics.progress_rate(session, user.id, NOW) is None
