"""Goal planning and rolling step refill orchestration."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from . import metrics
from .data.goal_templates import first_batch, full_steps, milestones, pick_template
from .domain import planner, refine
from .llm.plan import generate_outline_plan
from .models import Goal, Step


@dataclass
class GoalDraft:
    brief: planner.GoalBrief
    deadline: date
    outline: list[str]
    step_defs: list[dict]
    source: str
    draft_id: str = field(default_factory=lambda: uuid.uuid4().hex)


def plan_refill(
    session: Session,
    user_id: int,
    goal: Goal,
    now: datetime,
    *,
    use_llm: bool = True,
    completing: Step | None = None,
    lang: str | None = None,
) -> list[dict]:
    """Plan the next batch of steps before writing (read-only).

    LLM calls are blocked once a write transaction starts (see llm/client.py),
    so callers must run plan_refill before mutating and apply_refill afterwards.
    """
    if goal.status != "active":
        return []
    pending = [s for s in goal.steps if s.status == "todo" and s is not completing]
    if len(pending) >= 2:
        return []
    return refine.plan_upcoming_defs(
        session, goal, use_llm=use_llm, today=now.date(), completing=completing, lang=lang
    )


def apply_refill(
    session: Session,
    user_id: int,
    goal: Goal,
    now: datetime,
    defs: list[dict],
) -> str:
    """Apply planned refill steps and return a short confirmation message (or "")."""
    if not defs:
        return ""
    created = refine.refine_upcoming(session, goal, defs=defs)
    if not created:
        return ""
    metrics.record(
        session,
        user_id,
        metrics.PLAN_REFINED,
        now,
        goal_id=goal.id,
        payload={"created": len(created), "auto": True},
    )
    titles = ", ".join(f'"{s.title}"' for s in created)
    return f"You're almost out of steps, so I added {len(created)} more from the phase outline: {titles}."


def prepare_goal_draft(
    session: Session,
    user_id: int,
    brief: planner.GoalBrief,
    now: datetime,
    tz: str = "Asia/Shanghai",
    *,
    use_llm: bool = True,
    lang: str | None = None,
    instruction: str = "",
    current_steps: list[dict] | None = None,
    current_outline: list[str] | None = None,
) -> GoalDraft:
    brief = planner.fill_defaults(brief, today=now.date())
    deadline = brief.deadline or (now.date() + timedelta(days=90))
    plan = generate_outline_plan(
        brief.title,
        deadline,
        today=now.date(),
        level=brief.level,
        target=brief.target,
        complexity=brief.complexity,
        raw=brief.raw,
        tz=tz,
        instruction=instruction,
        current_steps=current_steps,
        current_outline=current_outline,
        lang=lang,
        use_llm=use_llm,
    )
    if plan:
        outline, step_defs = plan
        return GoalDraft(brief, deadline, outline, step_defs, "llm")
    if instruction and current_steps:
        revised = [dict(s) for s in current_steps]
        if any(k in instruction.lower() for k in ("短", "shorter", "20", "15", "轻松", "gentler")):
            for step in revised:
                step["est_min"] = max(10, min(int(step.get("est_min", 30)), 20))
        outline = list(current_outline or dict.fromkeys(s.get("milestone", "") for s in revised if s.get("milestone")))
        if not outline:
            outline = milestones(pick_template(brief.title), lang=lang or "en")
        return GoalDraft(brief, deadline, outline, revised, "revised")
    template_key = pick_template(brief.title)
    tpl_lang = lang or "en"
    return GoalDraft(
        brief,
        deadline,
        milestones(template_key, lang=tpl_lang),
        first_batch(full_steps(template_key, lang=tpl_lang)),
        template_key,
    )
