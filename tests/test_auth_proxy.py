"""The public login gateway uses pure email OTP and keeps session cookies out of URLs and scripts."""

import asyncio
import re
import time
import uuid

import httpx2
import pytest

from dataclasses import replace

from goalcal import alerts, auth, config, db, mailer, storage
from goalcal import auth_proxy
from goalcal.auth_proxy import COOKIE_NAME, app


@pytest.fixture(autouse=True)
def _isolated_auth_db(tmp_path, monkeypatch):
    path = tmp_path / "auth.db"
    url = f"sqlite:///{path}"
    orig_settings = db.settings
    db.init_db(url)
    monkeypatch.setattr(db, "settings", replace(orig_settings, db_url=url))
    monkeypatch.setattr(storage, "database_path", lambda url=None: path)
    alerts.reset_dedupe_state()
    yield
    db.get_engine(orig_settings.db_url)


def _account():
    name = "cookie_" + uuid.uuid4().hex[:12]
    email = f"{name}@example.com"
    auth.create_user(name, "test-password-long", admin=True, email=email)
    return name, email


def _csrf(page):
    return re.search(r'name="csrf" value="([^"]+)"', page.text).group(1)


async def _otp_login(client, email, *, next_target=None, tz="Asia/Shanghai", headers=None):
    page_url = f"/_goalcal/login?next={next_target}" if next_target else "/_goalcal/login"
    page = await client.get(page_url, headers=headers or {"Accept": "text/html"})
    csrf = _csrf(page)
    _, code, _ = auth.request_login_code(email)
    data = {"email": email, "code": code, "csrf": csrf, "tz": tz}
    if next_target:
        data["next"] = next_target
    resp = await client.post(
        "/_goalcal/login",
        data=data,
        headers={"Origin": str(client.base_url)},
        follow_redirects=False,
    )
    return page, resp


def test_public_landing_and_authenticated_root_redirect(monkeypatch, tmp_path):
    monkeypatch.setenv("GOALCAL_ROOT_APP", "1")
    dist = tmp_path / "frontend" / "dist"
    dist.mkdir(parents=True)
    (dist / "intro.html").write_text('<!doctype html><html lang="en"><title>GoalCal intro</title><main>Big goals. One small next step.</main>')
    monkeypatch.setattr(config, "ROOT", tmp_path)

    async def scenario():
        transport = httpx2.ASGITransport(app=app)
        async with httpx2.AsyncClient(transport=transport, base_url="https://goalcal.example") as client:
            page = await client.get("/")
            assert page.status_code == 200
            assert "Big goals. One small next step." in page.text
            assert 'action="/_goalcal/login"' not in page.text
            assert page.headers["cache-control"] == "no-store"
            assert "script-src 'self'" in page.headers["content-security-policy"]

            _name, email = _account()
            _, login = await _otp_login(client, email, next_target="/app/")
            assert login.status_code == 303
            root = await client.get("/", follow_redirects=False)
            assert root.status_code == 307
            assert root.headers["location"] == "/app/"

            client.cookies.clear()
            client.cookies.set(COOKIE_NAME, "invalid-session")
            invalid = await client.get("/")
            assert invalid.status_code == 200
            assert "GoalCal intro" in invalid.text

    asyncio.run(scenario())


def test_email_otp_auto_register_and_login_flow(monkeypatch):
    sent_messages = []
    monkeypatch.setattr(mailer, "smtp_capabilities", lambda: {"configured": True, "from_address": "noreply@goalcal.example"})
    monkeypatch.setattr(mailer, "send_email", lambda **kwargs: sent_messages.append(kwargs))

    new_email = f"newuser_{uuid.uuid4().hex[:8]}@example.com"

    async def scenario():
        transport = httpx2.ASGITransport(app=app)
        async with httpx2.AsyncClient(transport=transport, base_url="https://goalcal.example") as client:
            # /_goalcal/register redirects cleanly to /_goalcal/login preserving next
            reg = await client.get("/_goalcal/register?next=/app/", follow_redirects=False)
            assert reg.status_code == 302
            assert reg.headers["location"] == "/_goalcal/login?next=/app/"

            # Legacy password reset endpoints are removed
            assert (await client.get("/_goalcal/forgot-password")).status_code == 404
            assert (await client.get("/_goalcal/reset-password")).status_code == 404

            page = await client.get("/_goalcal/login?next=/app/", headers={"Accept": "text/html"})
            assert page.status_code == 200
            assert 'action="/_goalcal/login"' in page.text
            assert 'id="otp-email"' in page.text
            assert 'id="otp-code"' in page.text
            assert 'type="password"' not in page.text
            assert "Invitation code" not in page.text
            csrf = _csrf(page)

            # Cross-site send-code is rejected
            bad_origin = await client.post(
                "/_goalcal/login-code/send",
                json={"email": new_email, "csrf": csrf},
                headers={"Origin": "https://evil.example"},
            )
            assert bad_origin.status_code == 403

            # Send OTP code via JSON endpoint
            send_resp = await client.post(
                "/_goalcal/login-code/send",
                json={"email": new_email.upper(), "csrf": csrf},
                headers={"Origin": "https://goalcal.example"},
            )
            assert send_resp.status_code == 200
            payload = send_resp.json()
            assert payload["ok"] is True
            assert payload["email"] == new_email
            assert payload["cooldown"] == auth.OTP_COOLDOWN_SECONDS
            assert payload["dev_mode"] is False
            assert len(sent_messages) == 1
            assert sent_messages[0]["to_address"] == new_email

            code_match = re.search(r"\b(\d{6})\b", sent_messages[0]["text_body"])
            assert code_match is not None
            code = code_match.group(1)

            # Immediate resend hits 60s cooldown
            again = await client.post(
                "/_goalcal/login-code/send",
                json={"email": new_email, "csrf": csrf},
                headers={"Origin": "https://goalcal.example"},
            )
            assert again.status_code == 400
            assert "try again in" in again.json()["error"]

            # Wrong code renders error and preserves email
            wrong = await client.post(
                "/_goalcal/login",
                data={"email": new_email, "code": "000000" if code != "000000" else "999999", "tz": "America/New_York", "csrf": csrf, "next": "/app/"},
                headers={"Origin": "https://goalcal.example"},
                follow_redirects=False,
            )
            assert wrong.status_code == 200
            assert "Incorrect verification code" in wrong.text
            assert f'value="{new_email}"' in wrong.text

            # Correct code auto-creates user with detected timezone and sets HttpOnly cookie
            login = await client.post(
                "/_goalcal/login",
                data={"email": new_email, "code": code, "tz": "America/New_York", "csrf": csrf, "next": "/app/"},
                headers={"Origin": "https://goalcal.example"},
                follow_redirects=False,
            )
            assert login.status_code == 303
            assert login.headers["location"] == "/app/"
            cookie = login.headers["set-cookie"]
            assert all(flag in cookie for flag in ("HttpOnly", "Secure", "SameSite=lax", f"Max-Age={auth.SESSION_SECONDS}"))
            token = client.cookies.get(COOKIE_NAME)
            assert token and token not in login.headers["location"] and token not in page.text
            principal = auth.authenticate(token)
            assert principal.email == new_email
            assert principal.tz == "America/New_York"
            assert principal.username

            # Logout revokes session
            logout = await client.post(
                "/_goalcal/logout",
                content=b"unneeded-body" * 400,
                headers={"Origin": "https://goalcal.example"},
                follow_redirects=False,
            )
            assert logout.status_code == 303
            assert "Max-Age=0" in logout.headers["set-cookie"]
            with pytest.raises(auth.AuthError):
                auth.authenticate(token)

    asyncio.run(scenario())


def test_otp_security_limits_expiry_and_smtp_failure_rollback(monkeypatch):
    email = f"limits_{uuid.uuid4().hex[:8]}@example.com"
    alerted = []
    monkeypatch.setattr(alerts, "notify", lambda *args, **kwargs: alerted.append((args, kwargs)) or True)
    monkeypatch.setattr(alerts, "notify_exception", lambda **kwargs: alerted.append(((), kwargs)) or True)
    monkeypatch.setattr(mailer, "smtp_capabilities", lambda: {"configured": True, "from_address": "noreply@goalcal.example"})
    monkeypatch.setattr(mailer, "send_email", lambda **_kwargs: (_ for _ in ()).throw(mailer.MailerError("SMTP down")))

    async def scenario():
        transport = httpx2.ASGITransport(app=app)
        async with httpx2.AsyncClient(transport=transport, base_url="https://goalcal.example") as client:
            page = await client.get("/_goalcal/login", headers={"Accept": "text/html"})
            csrf = _csrf(page)

            # SMTP failure alerts Feishu and clears cooldown row so retry isn't blocked for 60s
            failed = await client.post(
                "/_goalcal/login-code/send",
                json={"email": email, "csrf": csrf},
                headers={"Origin": "https://goalcal.example"},
            )
            assert failed.status_code == 502
            assert any(kw.get("category") == "auth_otp" for _, kw in alerted)
            with storage.connect() as con:
                assert con.execute("SELECT 1 FROM login_codes WHERE email=?", (email,)).fetchone() is None

    asyncio.run(scenario())

    # Max attempts burns the code
    _, code, _ = auth.request_login_code(email)
    bad_code = "111111" if code != "111111" else "222222"
    for _ in range(auth.OTP_MAX_ATTEMPTS):
        with pytest.raises(auth.AuthError, match="验证码不正确"):
            auth.verify_login_code(email, bad_code)
    with pytest.raises(auth.AuthError, match="错误次数过多"):
        auth.verify_login_code(email, code)

    # Expired code is rejected
    _, code2, _ = auth.request_login_code(email)
    with storage.connect() as con:
        con.execute("UPDATE login_codes SET expires_at=? WHERE email=?", (time.time() - 5, email))
    with pytest.raises(auth.AuthError, match="验证码已过期"):
        auth.verify_login_code(email, code2)

    # Disabled account cannot request or verify code
    name, disabled_email = _account()
    auth.manage(name, disabled=True)
    with pytest.raises(auth.AuthError, match="停用"):
        auth.request_login_code(disabled_email)


def test_account_disable_invalidates_existing_cookie():
    name, email = _account()

    async def scenario():
        transport = httpx2.ASGITransport(app=app)
        async with httpx2.AsyncClient(transport=transport, base_url="http://127.0.0.1:8512") as client:
            _, login = await _otp_login(client, email, next_target="/app/")
            assert login.status_code == 303
            assert "Secure" not in login.headers["set-cookie"]
            token = client.cookies.get(COOKIE_NAME)
            auth.manage(name, disabled=True)
            with pytest.raises(auth.AuthError):
                auth.authenticate(token)
            api_resp = await client.get("/api/v1/today")
            assert api_resp.status_code == 401
            assert (await client.post("/_stcore/upload_file", headers={"Origin": "http://127.0.0.1:8512"})).status_code == 404

    asyncio.run(scenario())


def test_logout_ignores_expired_form_cookie_and_clears_stale_session():
    _name, email = _account()

    async def scenario():
        transport = httpx2.ASGITransport(app=app)
        async with httpx2.AsyncClient(transport=transport, base_url="https://goalcal.example") as client:
            _, login = await _otp_login(client, email, next_target="/app/")
            assert login.status_code == 303
            token = client.cookies.get(COOKIE_NAME)

            client.cookies.delete(auth_proxy.FORM_COOKIE_NAME)
            logout = await client.post("/_goalcal/logout", data={}, follow_redirects=False)
            assert logout.status_code == 303
            assert "Max-Age=0" in logout.headers["set-cookie"]
            with pytest.raises(auth.AuthError):
                auth.authenticate(token)

            client.cookies.set(COOKIE_NAME, "garbage-token")
            stale = await client.post("/_goalcal/logout", data={}, follow_redirects=False)
            assert stale.status_code == 303

    asyncio.run(scenario())


def test_logout_rejects_cross_site_post_without_revoking_session():
    name, email = _account()

    async def scenario():
        transport = httpx2.ASGITransport(app=app)
        async with httpx2.AsyncClient(transport=transport, base_url="https://goalcal.example") as client:
            await _otp_login(client, email, next_target="/app/")
            token = client.cookies.get(COOKIE_NAME)
            rejected = await client.post(
                "/_goalcal/logout",
                data={},
                headers={"Origin": "https://attacker.example", "Sec-Fetch-Site": "cross-site"},
                follow_redirects=False,
            )
            assert rejected.status_code == 403
            assert auth.authenticate(token).username == name

    asyncio.run(scenario())


def test_login_page_timezone_detection_and_nonce_csp():
    async def scenario():
        transport = httpx2.ASGITransport(app=app)
        async with httpx2.AsyncClient(transport=transport, base_url="https://goalcal.example") as client:
            page1 = await client.get("/_goalcal/login", headers={"Accept": "text/html"})
            csp1 = page1.headers.get("content-security-policy", "")
            match1 = re.search(r"script-src 'nonce-([^']+)'", csp1)
            assert match1, f"Expected nonce in CSP: {csp1}"
            assert "connect-src 'self'" in csp1
            nonce1 = match1.group(1)
            assert f'<script nonce="{nonce1}">' in page1.text
            assert "Intl.DateTimeFormat().resolvedOptions().timeZone" in page1.text
            assert '<input type="hidden" name="tz" value="Asia/Shanghai">' in page1.text

            page2 = await client.get("/_goalcal/login?next=/app/", headers={"Accept": "text/html"})
            nonce2 = re.search(r"script-src 'nonce-([^']+)'", page2.headers.get("content-security-policy", "")).group(1)
            assert nonce2 != nonce1

    asyncio.run(scenario())


def test_auth_pages_follow_accept_language_and_cookie_override():
    async def scenario():
        transport = httpx2.ASGITransport(app=app)
        async with httpx2.AsyncClient(transport=transport, base_url="https://goalcal.example") as client:
            zh_login = await client.get("/_goalcal/login?next=/app/", headers={"Accept": "text/html", "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8"})
            assert zh_login.status_code == 200
            assert '<html lang="zh-CN">' in zh_login.text
            assert "让计划适应你的生活节奏" in zh_login.text
            assert "邮箱验证码登录" in zh_login.text
            assert "发送验证码" in zh_login.text

            en_login = await client.get("/_goalcal/login?next=/app/", headers={"Accept": "text/html", "Accept-Language": "en-US,en;q=0.9,zh;q=0.5"})
            assert en_login.status_code == 200
            assert '<html lang="en">' in en_login.text
            assert "Plans that adapt to the rhythm of your life" in en_login.text
            assert "Sign in with email" in en_login.text
            assert "Send code" in en_login.text

            switched = await client.get("/_goalcal/lang?lang=zh&next=/", follow_redirects=False)
            assert switched.status_code == 303
            assert switched.headers["location"] == "/"
            overridden = await client.get("/_goalcal/login?next=/app/", headers={"Accept": "text/html", "Accept-Language": "en-US,en;q=0.9"})
            assert "让计划适应你的生活节奏" in overridden.text

            # Selecting a language on the login page persists it onto the user account on login.
            _name, email = _account()
            await client.get("/_goalcal/lang?lang=en&next=/_goalcal/login?next=/app/", follow_redirects=False)
            _, logged = await _otp_login(client, email, next_target="/app/")
            assert logged.status_code == 303
            token = client.cookies.get(COOKIE_NAME)
            assert token
            from datetime import datetime, timezone
            from goalcal.web.core import Service
            from goalcal.web.http import scoped
            with scoped(token) as (session, principal):
                me = Service(session, principal.user_id, principal.tz, datetime.now(timezone.utc)).me()
                assert me["lang"] == "en"

    asyncio.run(scenario())


def test_auth_pages_support_theme_cookie_and_system_dark_mode():
    async def scenario():
        transport = httpx2.ASGITransport(app=app)
        async with httpx2.AsyncClient(transport=transport, base_url="https://goalcal.example") as client:
            auto_page = await client.get("/_goalcal/login?next=/app/", headers={"Accept": "text/html"})
            assert auto_page.status_code == 200
            assert "prefers-color-scheme:dark" in auto_page.text

            dark_page = await client.get("/_goalcal/login?next=/app/", headers={"Accept": "text/html"}, cookies={"goalcal_theme": "dark"})
            assert '<html lang="en" data-theme="dark">' in dark_page.text

            light_page = await client.get("/_goalcal/login?next=/app/", headers={"Accept": "text/html"}, cookies={"goalcal_theme": "light"})
            assert '<html lang="en" data-theme="light">' in light_page.text

    asyncio.run(scenario())


def test_login_reuses_form_cookie_across_tabs_and_recovers_from_missing_cookie(monkeypatch):
    monkeypatch.setenv("GOALCAL_ROOT_APP", "1")
    name, email = _account()

    async def scenario():
        transport = httpx2.ASGITransport(app=app)
        async with httpx2.AsyncClient(transport=transport, base_url="https://goalcal.example") as client:
            tab1 = await client.get("/_goalcal/login", headers={"Accept": "text/html"})
            assert tab1.status_code == 200
            form_cookie = tab1.headers["set-cookie"]
            assert "SameSite=lax" in form_cookie
            assert f"Max-Age={auth_proxy.FORM_COOKIE_SECONDS}" in form_cookie
            tab1_csrf = _csrf(tab1)

            tab2 = await client.get("/_goalcal/login?next=/app/", headers={"Accept": "text/html"})
            assert _csrf(tab2) == tab1_csrf

            _, code, _ = auth.request_login_code(email)
            client.cookies.delete(auth_proxy.FORM_COOKIE_NAME)
            expired = await client.post(
                "/_goalcal/login",
                data={"email": email, "code": code, "csrf": tab1_csrf},
                headers={"Origin": "https://goalcal.example"},
                follow_redirects=False,
            )
            assert expired.status_code == 403
            assert "Form session expired. Please try again." in expired.text
            assert client.cookies.get(COOKIE_NAME) is None

            retried = await client.post(
                "/_goalcal/login",
                data={"email": email, "code": code, "csrf": _csrf(expired)},
                headers={"Origin": "https://goalcal.example"},
                follow_redirects=False,
            )
            assert retried.status_code == 303
            assert retried.headers["location"] == "/app/"
            assert auth.authenticate(client.cookies.get(COOKIE_NAME)).username == name

    asyncio.run(scenario())


def test_session_lifetime_and_sliding_renewal(monkeypatch, tmp_path):
    assert auth.SESSION_SECONDS == 30 * 24 * 60 * 60
    assert auth.session_ttl_seconds() == 30 * 24 * 60 * 60

    monkeypatch.setenv("GOALCAL_SESSION_DAYS", "45")
    assert auth.session_ttl_seconds() == 45 * 24 * 60 * 60
    monkeypatch.setenv("GOALCAL_SESSION_DAYS", "999")
    assert auth.session_ttl_seconds() == 365 * 24 * 60 * 60
    monkeypatch.setenv("GOALCAL_SESSION_DAYS", "0")
    assert auth.session_ttl_seconds() == 1 * 24 * 60 * 60
    monkeypatch.setenv("GOALCAL_SESSION_DAYS", "invalid")
    assert auth.session_ttl_seconds() == 30 * 24 * 60 * 60
    monkeypatch.delenv("GOALCAL_SESSION_DAYS", raising=False)

    name, email = _account()
    dist = tmp_path / "site" / "frontend" / "dist"
    dist.mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><title>GoalCal</title>")
    from goalcal.web import http as web_http
    monkeypatch.setattr(web_http, "ROOT", tmp_path / "site")

    async def scenario():
        transport = httpx2.ASGITransport(app=app)
        async with httpx2.AsyncClient(transport=transport, base_url="https://goalcal.example") as client:
            _, login = await _otp_login(client, email, next_target="/app/")
            assert login.status_code == 303
            assert f"Max-Age={auth.SESSION_SECONDS}" in login.headers["set-cookie"]
            token = client.cookies.get(COOKIE_NAME)
            assert token

            with storage.connect() as con:
                row = con.execute("SELECT expires FROM auth_sessions WHERE digest=?", (auth.digest(token),)).fetchone()
                initial_exp = float(row["expires"])
            assert initial_exp - time.time() > 29 * 24 * 60 * 60

            me_fresh = await client.get("/api/v1/me")
            assert me_fresh.status_code == 200
            assert "set-cookie" not in me_fresh.headers

            stale_exp = time.time() + (auth.SESSION_SECONDS - auth.SESSION_RENEW_INTERVAL_SECONDS - 60)
            with storage.connect() as con:
                con.execute("UPDATE auth_sessions SET expires=? WHERE digest=?", (stale_exp, auth.digest(token)))

            me_renewed = await client.get("/api/v1/me")
            assert me_renewed.status_code == 200
            assert f"Max-Age={auth.SESSION_SECONDS}" in me_renewed.headers.get("set-cookie", "")
            with storage.connect() as con:
                new_exp = float(
                    con.execute("SELECT expires FROM auth_sessions WHERE digest=?", (auth.digest(token),)).fetchone()["expires"]
                )
            assert new_exp > stale_exp + 23 * 60 * 60

            with storage.connect() as con:
                con.execute("UPDATE auth_sessions SET expires=? WHERE digest=?", (stale_exp, auth.digest(token)))
            app_renewed = await client.get("/app/goals")
            assert app_renewed.status_code == 200
            assert f"Max-Age={auth.SESSION_SECONDS}" in app_renewed.headers.get("set-cookie", "")

            with storage.connect() as con:
                con.execute("UPDATE auth_sessions SET expires=? WHERE digest=?", (time.time() - 10, auth.digest(token)))
            assert auth.renew_session_if_needed(token) is None
            auth.manage(name, disabled=True)
            assert auth.renew_session_if_needed(token) is None

    asyncio.run(scenario())


def test_login_preserves_deep_app_next_and_blocks_open_redirects():
    _name, email = _account()

    async def scenario():
        transport = httpx2.ASGITransport(app=app)
        async with httpx2.AsyncClient(transport=transport, base_url="https://goalcal.example") as client:
            deep_login = await client.get("/_goalcal/login?next=/app/calendar%3Fview%3Dweek", headers={"Accept": "text/html"})
            assert deep_login.status_code == 200
            assert 'name="next" value="/app/calendar?view=week"' in deep_login.text

            lang_switch = await client.get(
                "/_goalcal/lang?lang=zh&next=/_goalcal/login%3Fnext%3D%2Fapp%2Fcalendar%253Fview%253Dweek",
                follow_redirects=False,
            )
            assert lang_switch.status_code == 303
            assert lang_switch.headers["location"] == "/_goalcal/login?next=/app/calendar%3Fview%3Dweek"

            _, code, _ = auth.request_login_code(email)
            logged = await client.post(
                "/_goalcal/login",
                data={"email": email, "code": code, "csrf": _csrf(deep_login), "next": "/app/calendar?view=week"},
                headers={"Origin": "https://goalcal.example"},
                follow_redirects=False,
            )
            assert logged.status_code == 303
            assert logged.headers["location"] == "/app/calendar?view=week"

            for bad_next in ("https://evil.test/app/", "//evil.test/app/", "/app/../secret", "/app/foo\r\nbar"):
                page = await client.get("/_goalcal/login", headers={"Accept": "text/html"})
                _, bad_code, _ = auth.request_login_code(f"bad_{uuid.uuid4().hex[:6]}@example.com")
                bad_email = f"bad_{uuid.uuid4().hex[:6]}@example.com"
                _, bad_code, _ = auth.request_login_code(bad_email)
                bad_resp = await client.post(
                    "/_goalcal/login",
                    data={"email": bad_email, "code": bad_code, "csrf": _csrf(page), "next": bad_next},
                    headers={"Origin": "https://goalcal.example"},
                    follow_redirects=False,
                )
                assert bad_resp.status_code == 303
                assert bad_resp.headers["location"] == "/"

    asyncio.run(scenario())


def test_migrate_v14_to_latest_creates_login_codes(tmp_path):
    import sqlite3
    from sqlalchemy import create_engine
    from goalcal import migrations

    db_path = tmp_path / "v14.db"
    with sqlite3.connect(db_path) as con:
        con.executescript(
            """
            CREATE TABLE users (id INTEGER PRIMARY KEY, username TEXT, email TEXT, password_hash TEXT, disabled BOOLEAN NOT NULL DEFAULT 0, name TEXT NOT NULL DEFAULT 'demo', tz TEXT NOT NULL DEFAULT 'Asia/Shanghai', created_at DATETIME);
            CREATE TABLE goals (id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), draft_id TEXT, title TEXT, outcome TEXT, deadline DATE, status TEXT, pinned BOOLEAN NOT NULL DEFAULT 0, created_at DATETIME, template_key TEXT, outline TEXT);
            CREATE TABLE web_executions (id VARCHAR(32) NOT NULL PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), event_id INTEGER NOT NULL, step_id INTEGER, habit_occurrence_id VARCHAR(40), status VARCHAR(20) NOT NULL, started_at DATETIME NOT NULL, expected_end_at DATETIME NOT NULL, resolved_at DATETIME, version INTEGER NOT NULL);
            CREATE TABLE habits (id INTEGER PRIMARY KEY, pinned BOOLEAN NOT NULL DEFAULT 0);
            CREATE TABLE events (id INTEGER PRIMARY KEY, sync_source_id INTEGER, all_day BOOLEAN NOT NULL DEFAULT 0);
            INSERT INTO users (id, username, email, name, tz) VALUES (1, 'bob', 'bob@example.com', 'Bob', 'Asia/Shanghai');
            PRAGMA user_version = 14;
            """
        )

    engine = create_engine(f"sqlite:///{db_path}")
    try:
        migrations.migrate(engine)
    finally:
        engine.dispose()

    with sqlite3.connect(db_path) as con:
        assert con.execute("PRAGMA user_version").fetchone()[0] == migrations.VERSION
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        assert "login_codes" in tables
        assert con.execute("SELECT email FROM users WHERE id=1").fetchone()[0] == "bob@example.com"


def test_public_brand_icons_and_auth_page_logo():
    async def scenario():
        transport = httpx2.ASGITransport(app=app)
        async with httpx2.AsyncClient(transport=transport, base_url="https://goalcal.example") as client:
            login_page = await client.get("/_goalcal/login", headers={"Accept": "text/html"})
            assert login_page.status_code == 200
            assert 'class="brand-mark"' in login_page.text
            assert "<svg " in login_page.text
            assert 'href="/favicon.svg"' in login_page.text
            assert 'href="/apple-touch-icon.png"' in login_page.text
            assert "img-src 'self'" in login_page.headers.get("content-security-policy", "")

            for path, expected_prefix in (
                ("/favicon.svg", "image/svg+xml"),
                ("/favicon.ico", "image/x-icon"),
                ("/apple-touch-icon.png", "image/png"),
            ):
                resp = await client.get(path)
                assert resp.status_code == 200
                assert resp.headers["content-type"].startswith(expected_prefix)
                assert resp.headers["x-content-type-options"] == "nosniff"
                head_resp = await client.head(path)
                assert head_resp.status_code == 200

    asyncio.run(scenario())
