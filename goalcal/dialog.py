"""Lightweight dialog context structure passed into the L1 turn engine."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class DialogContext:
    kind: str = "idle"
    stage: str | None = None
    subject: dict = field(default_factory=dict)
    offers: list[dict] = field(default_factory=list)
    return_to: list[dict] = field(default_factory=list)
    clarify_count: int = 0
