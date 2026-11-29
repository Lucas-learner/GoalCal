"""Remote account identity and optional hosted AI for the local desktop profile."""
from dataclasses import dataclass, replace
from threading import Lock
from time import monotonic
from urllib.parse import urlsplit
from urllib.request import getproxies, proxy_bypass

import httpx2

from .desktop_model import complete_model_setup, read_credentials, read_model, write_credentials
from .storage import database_path

_ORIGIN = "https://goalcal.zhang.sarl"
_FILE = "account.credentials"
_lock = Lock()
_failure: tuple[str, str, float] = ("", "", 0)


@dataclass(frozen=True)
class Account:
    username: str = ""
    token: str = ""
    mode: str = "personal"
    can_manage: bool = False
    email: str | None = None


class HostedError(RuntimeError):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def read_account() -> Account:
    account = Account(**read_credentials(_FILE))
    if account.token and account.mode == "personal" and not (database_path().parent / "model.credentials").is_file():
        return replace(account, mode="managed")
    return account


def active_account() -> Account | None:
    account = read_account()
    return account if account.token and account.mode == "managed" else None


def _call(action, *, body=None, token="", timeout=6):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    # Match macOS's HTTPS proxy without trying to initialize unrelated SOCKS
    # transports present in the same system settings.
    host = urlsplit(_ORIGIN).hostname
    proxy = None if proxy_bypass(host) else getproxies().get("https")
    try:
        with httpx2.Client(timeout=timeout, proxy=proxy, follow_redirects=False, trust_env=False) as client:
            response = client.request(
                "GET" if body is None else "POST", f"{_ORIGIN}/_goalcal/desktop-ai/{action}",
                json=body, headers=headers,
            )
    except httpx2.HTTPError:
        raise HostedError("offline") from None
    if response.status_code == 401:
        raise HostedError("credentials_rejected" if action == "login" else "session_expired")
    if response.status_code == 429 and action != "status":
        raise HostedError("quota_exhausted")
    try:
        data = response.json()
        if response.is_success and isinstance(data, dict):
            return data
        if response.status_code == 429 and action == "status" and data.get("error", {}).get("code") == "quota_exhausted":
            return {**data, "available": False, "quota_exhausted": True}
        if response.status_code == 422 and data.get("error", {}).get("code") == "output_truncated":
            raise HostedError("output_truncated")
    except (ValueError, AttributeError):
        pass
    raise HostedError("unavailable" if response.status_code != 404 else "offline")


def _public(account: Account, status: str):
    result = {"username": account.username, "mode": account.mode, "status": status}
    if account.email and status != "session_expired":
        result["email"] = account.email
    if account.can_manage and status != "session_expired":
        result["can_manage"] = True
    return result


def _with_profile(account: Account, payload: dict) -> Account:
    email = payload.get("email", account.email)
    return replace(account, email=email if isinstance(email, str) else None,
                   can_manage=payload.get("can_manage") is True)


def sign_in(username: str, password: str):
    payload = _call("login", body={"username": username, "password": password})
    if not isinstance(payload.get("token"), str) or not isinstance(payload.get("username"), str):
        raise HostedError("unavailable")
    with _lock:
        # Keep a user's chosen personal provider if they already set it up.
        mode = "personal" if read_model().api_key else "managed"
        account = _with_profile(Account(payload["username"], payload["token"], mode), payload)
        write_credentials(_FILE, vars(account))
        complete_model_setup()
    return _public(account, "available" if payload.get("available") else "unavailable")


def sign_out():
    with _lock:
        account = read_account()
        (database_path().parent / _FILE).unlink(missing_ok=True)
    if account.token:
        try:
            _call("logout", body={}, token=account.token, timeout=3)
        except HostedError:
            pass
    return _public(Account(), "signed_out")


def set_mode(mode: str):
    with _lock:
        account = read_account()
        if not account.token:
            raise HostedError("session_expired")
        if mode == "personal" and not read_model().api_key:
            raise HostedError("personal_key_required")
        write_credentials(_FILE, vars(replace(account, mode=mode)))
    return status()


def status():
    global _failure
    account = read_account()
    if not account.token:
        return _public(account, "signed_out")
    try:
        payload = _call("status", token=account.token, timeout=4)
    except HostedError as exc:
        return _public(account, exc.code)
    online = "available" if payload.get("available") else "unavailable"
    if payload.get("quota_exhausted"):
        online = "quota_exhausted"
    with _lock:
        current = Account(**read_credentials(_FILE))
        if current.token != account.token:
            return _public(current, "unavailable" if current.token else "signed_out")
        updated = _with_profile(current, payload)
        if current != updated:
            write_credentials(_FILE, vars(updated))
        account = replace(account, can_manage=updated.can_manage, email=updated.email)
        token, last, retry_after = _failure
        if online == "available" and token == account.token and last == "quota_exhausted":
            _failure = ("", "", 0)
            return _public(account, online)
    if online == "available" and token == account.token and retry_after > monotonic():
        online = last
    return _public(account, online)


def complete(account: Account, *, system, user, temperature, json_mode, max_tokens, timeout):
    global _failure
    with _lock:
        token, reason, retry_after = _failure
        if token == account.token and retry_after > monotonic():
            raise HostedError(reason)
    try:
        payload = _call(
            "complete", token=account.token, timeout=timeout,
            body={
                "system": system, "user": user, "temperature": temperature,
                "json_mode": json_mode, "max_tokens": min(max_tokens or 2048, 4096),
            },
        )
        if not isinstance(payload.get("content"), str):
            raise HostedError("unavailable")
        return payload["content"]
    except HostedError as exc:
        if exc.code != "output_truncated":
            with _lock:
                _failure = (account.token, exc.code, monotonic() + 30)
        raise
