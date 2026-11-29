"""Google's installed-app OAuth session between the WKWebView and system browser."""
import json
import os
from pathlib import Path
from threading import Lock
from time import monotonic
from typing import NamedTuple

from .config import ROOT
from .storage import database_path


def credentials() -> tuple[str, str]:
    configured = os.environ.get("GOALCAL_GOOGLE_DESKTOP_CLIENT_FILE")
    bundled = ROOT / "google-desktop-oauth.json"
    path = Path(configured) if configured else bundled
    if not configured and not bundled.is_file():
        path = database_path().parent / "google-desktop-oauth.json"
    try:
        client = json.loads(path.read_text(encoding="utf-8"))["installed"]
        client_id, secret = client["client_id"], client["client_secret"]
        if isinstance(client_id, str) and client_id.endswith(".apps.googleusercontent.com") and isinstance(secret, str):
            return client_id, secret
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return "", ""


class Pending(NamedTuple):
    state: str
    token: str
    verifier: str
    expires: float


_lock = Lock()
_pending: Pending | None = None


def begin(state: str, token: str, verifier: str) -> None:
    global _pending
    with _lock:
        _pending = Pending(state, token, verifier, monotonic() + 600)


def consume(state: str) -> Pending | None:
    import secrets

    global _pending
    with _lock:
        if _pending is None:
            return None
        if monotonic() >= _pending.expires:
            _pending = None
            return None
        if not state or not state.isascii() or not secrets.compare_digest(_pending.state, state):
            return None
        pending, _pending = _pending, None
        return pending
