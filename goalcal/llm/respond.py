"""Read-only conversation context snapshot builder for the L1 turn engine."""

from __future__ import annotations

import json
from datetime import datetime, timedelta

from sqlalchemy import select

from ..domain import calendar_service as cal
from ..domain import goals as goal_svc
from ..timeutil import as_local, as_utc_naive


def _format_recent_messages(messages: list[dict], limit: int = 6) -> list[str]:
    formatted: list[str] = []
    for msg in messages[-limit:]:
        if not isinstance(msg, dict):
            continue
        text = str(msg.get("content") or msg.get("text") or "").strip()
        if not text:
            continue
        role = str(msg.get("role") or "user")
        formatted.append(f"{role}: {text[:120]}")
    return formatted


def context_snapshot(
    session,
    user_id: int,
    now: datetime,
    tz: str,
    *,
    recent_messages: list[dict] | None = None,
) -> dict:
    """Build compact read-only snapshot (recent messages, active goals, upcoming events)."""
    if recent_messages is None:
        from ..web.transport_models import WebThread

        row = session.scalar(select(WebThread).where(WebThread.user_id == user_id))
        if row and row.messages_json:
            try:
                loaded = json.loads(row.messages_json)
                recent_messages = loaded if isinstance(loaded, list) else []
            except (TypeError, ValueError):
                recent_messages = []
        else:
            recent_messages = []
    recent = _format_recent_messages(recent_messages, limit=6)
    goals = []
    for goal in goal_svc.active_goals(session, user_id):
        step = goal_svc.next_step(goal)
        goals.append(
            {
                "title": goal.title,
                "progress_pct": round(goal_svc.progress(goal) * 100),
                "next_step": step.title if step is not None else None,
                "days_left": (goal.deadline - now.date()).days if goal.deadline else None,
            }
        )
    start_utc = as_utc_naive(now, tz)
    events = cal.events_between(session, user_id, start_utc, start_utc + timedelta(days=3))
    upcoming = [
        {"title": e.title, "start": as_local(e.start_utc, tz).strftime("%a %b %d %H:%M")}
        for e in events[:8]
    ]
    return {
        "now": now.strftime("%Y-%m-%d %H:%M"),
        "recent_conversation": recent,
        "goals": goals,
        "upcoming_events": upcoming,
    }
