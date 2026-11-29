"""Account summaries and administrative actions for the server database."""
from datetime import timedelta
import logging

from .. import auth, feedback, quota
from ..db import session_scope
from ..storage import connect

PAGE_SIZE = 25
log = logging.getLogger("goalcal.audit")


class AdminInputError(ValueError):
    pass


def _nullable_limit(form: dict, key: str, maximum: int) -> int | None:
    if key not in form:
        raise AdminInputError("缺少额度字段。")
    value = form[key].strip()
    if not value:
        return None
    if len(value) > 5 or not value.isascii() or not value.isdigit() or int(value) > maximum:
        raise AdminInputError(f"请输入 0 到 {maximum:,} 之间的整数。")
    return int(value)


def positive_id(value: str | None) -> int | None:
    if value and len(value) <= 18 and value.isascii() and value.isdigit() and int(value) > 0:
        return int(value)
    return None


def _day(start=None):
    return (start or quota.today()).isoformat()


def _usage(con, user_id=None):
    days = [quota.today() - timedelta(days=offset) for offset in reversed(range(7))]
    placeholders = ",".join("?" for _ in range(len(days) * 3))
    keys = [f"{channel}:{_day(day)}" for channel in quota.CHANNELS for day in days]
    keys.extend(_day(day) for day in days)
    query = f"SELECT day, SUM(count) FROM ai_usage WHERE day IN ({placeholders})"
    if user_id is not None:
        query += " AND user_id = ?"
        keys.append(user_id)
    usage = dict(con.execute(query + " GROUP BY day", keys))
    return [
        {"date": _day(day), "web": usage.get(f"web:{_day(day)}", 0),
         "desktop": usage.get(f"desktop:{_day(day)}", 0), "legacy": usage.get(_day(day), 0)}
        for day in days
    ]


def quotas():
    with connect() as con:
        current = {channel: quota.limits(con, channel) for channel in quota.CHANNELS}
        usage = _usage(con)[-1]
    return current, usage


def overview():
    with connect() as con:
        accounts = con.execute(
            "SELECT COUNT(*) AS total, COALESCE(SUM(disabled), 0) AS disabled, "
            "COALESCE(SUM(created_at >= datetime('now', '-7 days')), 0) AS new "
            "FROM users WHERE username IS NOT NULL",
        ).fetchone()
        connected = con.execute(
            "SELECT COUNT(DISTINCT user_id) FROM calendar_connections WHERE status='active'",
        ).fetchone()[0]
        usage = _usage(con)
    return accounts, connected, usage


def users(query: str, state: str, page: int):
    conditions = ["username IS NOT NULL"]
    params = []
    if query:
        phrase = "%" + query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        conditions.append(
            "(username LIKE ? ESCAPE '\\' OR email LIKE ? ESCAPE '\\' OR name LIKE ? ESCAPE '\\' OR id = ?)"
        )
        params.extend([phrase, phrase, phrase, positive_id(query)])
    if state in {"active", "disabled"}:
        conditions.append("disabled = ?")
        params.append(int(state == "disabled"))
    where = " AND ".join(conditions)
    with connect() as con:
        count = con.execute(f"SELECT COUNT(*) FROM users WHERE {where}", params).fetchone()[0]
        pages = max(1, (count + PAGE_SIZE - 1) // PAGE_SIZE)
        page = min(page, pages)
        rows = con.execute(
            "SELECT id, name, username, email, created_at, last_login_at, disabled, "
            "COALESCE((SELECT count FROM ai_usage WHERE user_id=users.id AND day=?), 0) AS web, "
            "COALESCE((SELECT count FROM ai_usage WHERE user_id=users.id AND day=?), 0) AS desktop "
            f"FROM users WHERE {where} ORDER BY id DESC LIMIT ? OFFSET ?",
            (f"web:{_day()}", f"desktop:{_day()}", *params, PAGE_SIZE, (page - 1) * PAGE_SIZE),
        ).fetchall()
    return rows, count, page, pages


def user_detail(user_id: int):
    with connect() as con:
        account = con.execute(
            "SELECT id, username, name, email, tz, disabled, created_at, last_login_at, "
            "(SELECT COUNT(*) FROM goals WHERE user_id = users.id) AS goals, "
            "(SELECT COUNT(*) FROM habits WHERE user_id = users.id) AS habits, "
            "(SELECT COUNT(*) FROM events WHERE user_id = users.id AND sync_source_id IS NULL) AS events, "
            "(SELECT COUNT(*) FROM calendar_connections WHERE user_id = users.id AND status = 'active') AS calendars "
            "FROM users WHERE id = ? AND username IS NOT NULL",
            (user_id,),
        ).fetchone()
        if account is None:
            return None
        overrides = dict(con.execute(
            "SELECT channel, daily_limit FROM ai_user_limits WHERE user_id = ?", (user_id,),
        ))
        policies = {channel: quota.limits(con, channel) for channel in quota.CHANNELS}
        return account, overrides, policies, _usage(con, user_id)


def feedback_rows():
    with session_scope() as session:
        return feedback.list_feedback(session, limit=100)


def save_policy(form: dict, actor_id: int):
    values = []
    for channel in quota.CHANNELS:
        per_user = _nullable_limit(form, f"{channel}_per_user", quota.MAX_PER_USER)
        total = _nullable_limit(form, f"{channel}_total", quota.MAX_TOTAL)
        values.append((channel, per_user, total))
    with connect() as con:
        con.execute("BEGIN IMMEDIATE")
        con.executemany(
            "INSERT INTO ai_limits VALUES (?, ?, ?) ON CONFLICT (channel) "
            "DO UPDATE SET per_user = excluded.per_user, total = excluded.total",
            values,
        )
    log.info("admin_ai_settings_updated actor_id=%s", actor_id)


def save_user_limits(form: dict, actor_id: int, user_id: int):
    values = {channel: _nullable_limit(form, f"{channel}_limit", quota.MAX_PER_USER) for channel in quota.CHANNELS}
    with connect() as con:
        con.execute("BEGIN IMMEDIATE")
        exists = con.execute("SELECT 1 FROM users WHERE id=? AND username IS NOT NULL", (user_id,)).fetchone()
        if not exists:
            raise AdminInputError("找不到这个账号。")
        for channel, value in values.items():
            if value is None:
                con.execute("DELETE FROM ai_user_limits WHERE user_id = ? AND channel = ?", (user_id, channel))
            else:
                con.execute(
                    "INSERT INTO ai_user_limits VALUES (?, ?, ?) ON CONFLICT (user_id, channel) "
                    "DO UPDATE SET daily_limit = excluded.daily_limit", (user_id, channel, value),
                )
    log.info("admin_user_ai_limits_updated actor_id=%s user_id=%s", actor_id, user_id)


def set_account_state(actor_id: int, user_id: int, disabled: bool):
    with connect() as con:
        target = con.execute("SELECT username FROM users WHERE id = ?", (user_id,)).fetchone()
    if not target or not target["username"]:
        raise AdminInputError("找不到这个账号。")
    auth.manage(target["username"], disabled=disabled)
    log.info("admin_user_state_updated actor_id=%s user_id=%s disabled=%s", actor_id, user_id, disabled)


def resolve_feedback(actor_id: int, feedback_id: int):
    with session_scope() as session:
        try:
            feedback.resolve(session, feedback_id)
        except ValueError:
            raise AdminInputError("找不到这条反馈。") from None
    log.info("admin_feedback_resolved actor_id=%s feedback_id=%s", actor_id, feedback_id)
