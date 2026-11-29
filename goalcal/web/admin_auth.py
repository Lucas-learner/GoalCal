"""A single server account, pinned to both its database ID and email."""
import os

from .. import auth, config
from ..storage import connect


def owner() -> tuple[int, str] | None:
    if config.settings.desktop:
        return None
    raw_id = os.environ.get("GOALCAL_ADMIN_USER_ID", "").strip()
    if not raw_id.isascii() or not raw_id.isdigit() or len(raw_id) > 18 or int(raw_id) < 1:
        return None
    try:
        email = auth.normalize_email(os.environ.get("GOALCAL_ADMIN_EMAIL"))
    except auth.AuthError:
        return None
    return (int(raw_id), email) if email else None


def can_manage(user_id: int) -> bool:
    configured = owner()
    if configured is None or configured[0] != user_id:
        return False
    with connect() as con:
        return con.execute(
            "SELECT 1 FROM users WHERE id = ? AND email = ? AND disabled = 0", configured,
        ).fetchone() is not None
