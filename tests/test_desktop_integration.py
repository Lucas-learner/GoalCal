from dataclasses import replace
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest
from starlette.testclient import TestClient

from goalcal import auth, config, db, desktop_account, storage
from goalcal.auth_proxy import app
from goalcal.domain.sync_providers import GoogleCalendarAdapter, RemoteCalendar
from goalcal.llm.client import LLMClient, LLMUnavailable
from goalcal.web import hosted_ai, http


@pytest.fixture
def isolated(monkeypatch, tmp_path):
    url = f"sqlite:///{tmp_path / 'goalcal.db'}"
    monkeypatch.setenv("GOALCAL_DB_URL", url)
    monkeypatch.setenv("GOALCAL_CREDENTIAL_KEY", "test-only-credential-key")
    monkeypatch.setenv("GOALCAL_SYNC_WORKER", "0")
    for module in (config, db, storage):
        monkeypatch.setattr(module, "settings", replace(module.settings, db_url=url))
    db.init_db()
    user_id = auth.create_user("desktop_user", "test-password", admin=True, email="desktop@example.test")
    return user_id


def test_google_oauth_desktop_system_browser_callback(monkeypatch, tmp_path, isolated):
    desktop = replace(config.settings, desktop=True)
    monkeypatch.setattr(config, "settings", desktop)
    client_file = tmp_path / "google-desktop-oauth.json"
    client_file.write_text(
        '{"installed":{"client_id":"test.apps.googleusercontent.com","client_secret":"test-client-secret"}}'
    )
    monkeypatch.setenv("GOALCAL_GOOGLE_DESKTOP_CLIENT_FILE", str(client_file))
    local_origin = "http://127.0.0.1:41921"
    path = "/_goalcal/oauth/google"
    token = auth.login("desktop_user", "test-password")

    with TestClient(app, base_url=local_origin) as desktop_view, TestClient(app, base_url=local_origin) as browser:
        start = desktop_view.get(path + "/start", cookies={"goalcal_session": token}, follow_redirects=False)
        assert start.status_code == 302
        assert "goalcal_oauth_state" not in start.cookies
        provider_url = urlsplit(start.headers["location"])
        query = parse_qs(provider_url.query)
        assert provider_url.netloc == "accounts.google.com"
        assert query["code_challenge_method"] == ["S256"]
        assert query["redirect_uri"] == [local_origin + path + "/callback"]
        assert "include_granted_scopes" not in query

        def exchange(**kwargs):
            assert kwargs["code"] == "google-test-code"
            assert kwargs["redirect_uri"] == query["redirect_uri"][0]
            assert kwargs["code_verifier"] != query["code_challenge"][0]
            return {"refresh_token": "refresh-test"}, None

        monkeypatch.setattr(GoogleCalendarAdapter, "exchange_code", exchange)
        monkeypatch.setattr(GoogleCalendarAdapter, "userinfo_email", lambda *_: "owner@example.test")
        monkeypatch.setattr(
            GoogleCalendarAdapter, "discover",
            lambda *_args, **_kw: [RemoteCalendar("google-goalcal", "GoalCal", writable=True, is_goalcal=True)],
        )
        callback = path + "/callback"
        assert browser.get(callback, params={"code": "google-test-code", "state": "wrong"}).status_code == 400
        params = {"code": "google-test-code", "state": query["state"][0]}
        assert browser.get(callback, params=params).status_code == 200
        assert browser.get(callback, params=params).status_code == 400
        sync = desktop_view.get("/api/v1/calendar/sync", cookies={"goalcal_session": token}).json()
        assert sync["providers"]["google"]["configured"]
        assert sync["connections"][0]["account_label"] == "owner@example.test"
        assert sync["sources"][0]["is_goalcal_calendar"]


def test_hosted_ai_token_boundary_and_quota(monkeypatch, isolated):
    import re
    from goalcal import mailer

    monkeypatch.setattr(hosted_ai, "settings", replace(hosted_ai.settings, production=True, llm_enabled=True, llm_api_key="server-only"))
    monkeypatch.setenv("GOALCAL_DESKTOP_AI_ENABLED", "1")
    monkeypatch.setenv("GOALCAL_DESKTOP_AI_DAILY_LIMIT", "1")
    sent = []
    monkeypatch.setattr(mailer, "smtp_capabilities", lambda: {"configured": True, "from_address": "noreply@goalcal.example"})
    monkeypatch.setattr(mailer, "send_email", lambda **kwargs: sent.append(kwargs))
    called = []

    def complete(self, system, user, temperature, as_json, max_tokens):
        called.append((system, user, max_tokens))
        return '{"ok":true}'

    monkeypatch.setattr(LLMClient, "complete", complete)
    with TestClient(app, base_url="https://example.test") as service:
        path = "/_goalcal/desktop-ai/"
        assert service.post(path + "send-code", json={"email": "desktop@example.test"}, headers={"Origin": "https://other.test"}).status_code == 403
        send_resp = service.post(path + "send-code", json={"email": "desktop@example.test"})
        assert send_resp.status_code == 200 and send_resp.json()["ok"] is True
        code = re.search(r"\b(\d{6})\b", sent[0]["text_body"]).group(1)

        assert service.post(path + "verify-code", json={"email": "desktop@example.test", "code": "000000" if code != "000000" else "999999"}).status_code == 401
        login = service.post(path + "verify-code", json={"email": "desktop@example.test", "code": code, "tz": "Asia/Shanghai"})
        assert login.status_code == 200 and login.json()["available"]
        assert login.json()["email"] == "desktop@example.test"
        wire_token = login.json()["token"]
        headers = {"Authorization": f"Bearer {wire_token}"}
        assert service.get("/api/v1/me", cookies={"goalcal_session": wire_token}).status_code == 401
        status = service.get(path + "status", headers=headers)
        assert status.json()["available"] and status.json()["email"] == "desktop@example.test"
        prompt = {"system": "system", "user": "example", "json_mode": True, "max_tokens": 1024}
        assert service.post(path + "complete", json={**prompt, "model": "other"}, headers=headers).status_code == 422
        assert service.post(path + "complete", json=prompt, headers=headers).json() == {"content": '{"ok":true}'}
        assert service.post(path + "complete", json=prompt, headers=headers).status_code == 429
        exhausted = service.get(path + "status", headers=headers)
        assert exhausted.status_code == 429
        assert exhausted.json()["available"] is False
        assert exhausted.json()["email"] == "desktop@example.test"
        assert exhausted.json()["error"]["code"] == "quota_exhausted"
        assert called == [("system", "example", 1024)]
        assert service.post(path + "logout", headers=headers, json={}).status_code == 200
        assert service.get(path + "status", headers=headers).status_code == 401


def test_desktop_ai_switch_and_outage(monkeypatch, isolated):
    from goalcal.llm import client as llm

    settings = replace(config.settings, desktop=True)
    monkeypatch.setattr(llm, "settings", settings)
    monkeypatch.setattr(config, "settings", settings)
    monkeypatch.setattr(http, "settings", settings)
    calls = []
    online = True

    def remote(action, **kwargs):
        calls.append(action)
        if not online:
            raise desktop_account.HostedError("offline")
        return {
            "send-code": {"ok": True, "email": "desktop@example.test", "expires_in": 600, "cooldown": 60},
            "verify-code": {"username": "desktop_user", "email": "desktop@example.test", "token": "remote-account-token", "available": True},
            "status": {"available": True, "email": "desktop@example.test"},
            "complete": {"content": "managed reply"},
            "logout": {"ok": True},
        }[action]

    monkeypatch.setattr(desktop_account, "_call", remote)
    fake = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(
        create=lambda **_: SimpleNamespace(choices=[
            SimpleNamespace(finish_reason="stop", message=SimpleNamespace(content="personal reply")),
        ]),
    )))
    monkeypatch.setattr(LLMClient, "_get", lambda self: fake)
    local_token = auth.login("desktop_user", "test-password")
    origin = "http://127.0.0.1:41922"
    with TestClient(app, base_url=origin, cookies={"goalcal_session": local_token}) as desktop_view:
        path = "/api/v1/desktop/account"
        headers = {"Origin": origin, "Idempotency-Key": "desktop-test-id"}
        send_resp = desktop_view.post(path + "/send-code", json={"email": "desktop@example.test"}, headers=headers)
        assert send_resp.status_code == 200 and send_resp.json()["ok"] is True
        login = desktop_view.post(path, json={"email": "desktop@example.test", "code": "123456", "tz": "Asia/Shanghai"}, headers=headers)
        assert login.json() == {"username": "desktop_user", "email": "desktop@example.test", "mode": "managed", "status": "available"}
        assert desktop_view.get(path).json() == {"username": "desktop_user", "email": "desktop@example.test", "mode": "managed", "status": "available"}
        assert not desktop_view.get("/api/v1/me").json()["desktop_setup_required"]
        assert LLMClient().complete_text("system", "example") == "managed reply"
        online = False
        assert desktop_view.get(path).json()["status"] == "offline"
        with pytest.raises(LLMUnavailable):
            LLMClient().complete_text("system", "example")
        personal = {"base_url": "https://api.example.test/v1", "model": "personal", "api_key": "personal-key"}
        assert desktop_view.put("/api/v1/desktop/model", json=personal, headers=headers).status_code == 200
        assert LLMClient().complete_text("system", "example") == "personal reply"
        assert desktop_view.put(path + "/mode", json={"mode": "personal"}, headers=headers).json()["mode"] == "personal"
        online = True
        assert LLMClient().complete_text("system", "example") == "personal reply"
        assert desktop_view.request("DELETE", path, json={}, headers=headers).json()["status"] == "signed_out"
        assert LLMClient().complete_text("system", "example") == "personal reply"
