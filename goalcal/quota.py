"""Per-channel daily limits on server-billed AI requests."""
from dataclasses import dataclass
from datetime import datetime
import os
from zoneinfo import ZoneInfo

from .storage import connect

CHANNELS = ("web", "desktop")
MAX_PER_USER = 500
MAX_TOTAL = 20_000


@dataclass(frozen=True)
class Limits:
    per_user: int | None
    total: int | None


def today():
    return datetime.now(ZoneInfo("Asia/Shanghai")).date()


def default_limits(channel: str) -> Limits:
    if channel == "web":
        return Limits(None, None)

    def number(key, default, ceiling):
        try:
            return min(max(int(os.environ.get(key, str(default))), 1), ceiling)
        except ValueError:
            return default

    return Limits(
        number("GOALCAL_DESKTOP_AI_DAILY_LIMIT", 30, MAX_PER_USER),
        number("GOALCAL_DESKTOP_AI_TOTAL_DAILY_LIMIT", 300, MAX_TOTAL),
    )


def limits(con, channel: str) -> Limits:
    row = con.execute("SELECT per_user, total FROM ai_limits WHERE channel = ?", (channel,)).fetchone()
    return Limits(*row) if row else default_limits(channel)


def _available(user_id: int, channel: str, *, reserve: bool = False) -> bool:
    day = f"{channel}:{today().isoformat()}"
    with connect() as con:
        con.execute("BEGIN IMMEDIATE" if reserve else "BEGIN")
        policy = limits(con, channel)
        individual = con.execute(
            "SELECT daily_limit FROM ai_user_limits WHERE user_id = ? AND channel = ?", (user_id, channel),
        ).fetchone()
        per_user = individual[0] if individual is not None else policy.per_user
        if per_user is not None:
            used = con.execute(
                "SELECT count FROM ai_usage WHERE user_id = ? AND day = ?", (user_id, day)
            ).fetchone()
            if (used[0] if used else 0) >= per_user:
                return False
        if policy.total is not None:
            total = con.execute("SELECT COALESCE(SUM(count), 0) FROM ai_usage WHERE day = ?", (day,)).fetchone()[0]
            if total >= policy.total:
                return False
        if reserve:
            con.execute(
                "INSERT INTO ai_usage VALUES (?, ?, 1) ON CONFLICT(user_id, day) DO UPDATE SET count = count + 1",
                (user_id, day),
            )
    return True


def consume(user_id: int) -> None:
    if not _available(user_id, "web", reserve=True):
        raise RuntimeError("Daily AI limit reached")


def desktop_quota(user_id: int, *, reserve: bool = False) -> bool:
    return _available(user_id, "desktop", reserve=reserve)
