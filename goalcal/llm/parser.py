"""Date reconciliation for LLM turn outputs.

Dates belong to deterministic rules: LLM outputs only verbatim when_text,
and natdate computes start/deadline/window.
"""

from __future__ import annotations

from datetime import datetime

from .action import Action
from .natdate import extract_time, extract_window
from .rules import extract_dates

LLM_DATE_PENALTY = 0.2


def reconcile_dates(action: Action, text: str, now: datetime) -> Action:
    """Recompute start/deadline/window from natdate; keep LLM time only when rules miss."""
    if action.intent in {"schedule_step", "schedule_all"}:
        phrase = action.when_text or text
        window = extract_window(phrase, now)
        if window is not None:
            action.window = window
            return action
        if action.intent == "schedule_step":
            found = extract_dates(phrase, now)
            if found and extract_time(phrase):
                action.start = found[-1][1]
        return action
    if action.intent not in {"add_event", "move_event", "create_goal", "query_events"}:
        return action
    found = extract_dates(action.when_text or text, now)
    if action.intent == "create_goal":
        if found:
            action.deadline = max(d for _, d in found).date()
        elif action.deadline is not None:
            action.confidence = max(0.0, action.confidence - LLM_DATE_PENALTY)
        return action
    if found:
        picked = found[-1][1] if action.intent == "move_event" else found[0][1]
        action.start = picked
        action.end = None  # normalized recomputes end from duration
    elif action.start is not None:
        action.confidence = max(0.0, action.confidence - LLM_DATE_PENALTY)
    return action
