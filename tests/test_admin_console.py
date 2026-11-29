from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import re

import pytest
from starlette.testclient import TestClient

from goalcal import auth, config, db, feedback, quota, storage
from goalcal.auth_proxy import app
from goalcal.web.http import scoped

SITE = "https://example.test"
PASSWORD = "test-account-password"


@pytest.fixture
def accounts(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'admin.db'}"
    monkeypatch.setenv("GOALCAL_DB_URL", url)
    monkeypatch.setenv("GOALCAL_CREDENTIAL_KEY", "test-only-key")
    monkeypatch.setenv("GOALCAL_SYNC_WORKER", "0")
    for module in (config, db, storage):
        monkeypatch.setattr(module, "settings", replace(module.settings, db_url=url))
    db.init_db()
    ids = {
        "owner": auth.create_user("owner", PASSWORD, admin=True, email="owner@example.test"),
        "member": auth.create_user("member", PASSWORD, admin=True, email="member@example.test"),
    }
    monkeypatch.setenv("GOALCAL_ADMIN_USER_ID", str(ids["owner"]))
    monkeypatch.setenv("GOALCAL_ADMIN_EMAIL", "owner@example.test")
    tokens = {name: auth.login(name, PASSWORD) for name in ids}
    return ids, tokens


def _client(token, base_url=SITE):
    return TestClient(app, base_url=base_url, cookies={"goalcal_session": token})


def _form_token(page):
    return re.search(r'name="csrf" value="([a-f0-9]{64})"', page.text)[1]


def test_only_pinned_owner_can_see_and_open_console(accounts, monkeypatch):
    ids, tokens = accounts
    with TestClient(app, base_url=SITE) as anonymous, _client(tokens["owner"]) as owner, _client(tokens["member"]) as member:
        assert anonymous.get("/admin/", follow_redirects=False).headers["location"] == "/_goalcal/login?next=/admin/"
        assert 'name="next" value="/admin/"' in anonymous.get("/_goalcal/login?next=/admin/").text
        assert member.get("/admin/").status_code == 403
        assert "can_manage" not in member.get("/api/v1/me").json()
        assert owner.get("/api/v1/me").json()["can_manage"] is True
        assert owner.get("/admin/").headers["cache-control"] == "private, no-store, no-transform"
        listing = owner.get("/admin/?view=users&q=member")
        detail = owner.get(f"/admin/?view=users&uid={ids['member']}")
        for page in (listing, detail):
            assert page.status_code == 200
            assert "no-transform" in page.headers["cache-control"]
            assert "member@example.test" in page.text

        monkeypatch.setenv("GOALCAL_ADMIN_EMAIL", "member@example.test")
        assert owner.get("/admin/").status_code == 403
        assert member.get("/admin/").status_code == 403
        monkeypatch.delenv("GOALCAL_ADMIN_USER_ID")
        assert owner.get("/admin/").status_code == 404


def test_local_access_and_csrf_protected_account_actions(accounts):
    ids, tokens = accounts
    origin = "http://127.0.0.1:8521"
    target = f"/admin/?view=users&uid={ids['member']}"
    with _client(tokens["owner"], origin) as owner, _client(tokens["member"], origin) as member:
        page = owner.get(target)
        assert page.status_code == 200
        form = {"csrf": _form_token(page), "action": "disable", "target": str(ids["member"])}
        assert owner.post(target, data=form).status_code == 403
        assert owner.post(target, data=form, headers={"Origin": "https://other.test"}).status_code == 403
        assert member.post(target, data=form, headers={"Origin": origin}).status_code == 403
        assert owner.post(target, data={**form, "csrf": "wrong"}, headers={"Origin": origin}).status_code == 403
        protected = {**form, "target": str(ids["owner"])}
        assert owner.post(target, data=protected, headers={"Origin": origin}).status_code == 422
        assert owner.post(target, data=form, headers={"Origin": origin}, follow_redirects=False).status_code == 303
        assert member.get("/api/v1/me").status_code == 401
        assert owner.post(target, data={**form, "action": "enable"}, headers={"Origin": origin}).status_code == 200
        assert auth.login("member", PASSWORD)


def test_admin_limits_apply_atomically_and_keep_channels_separate(accounts):
    ids, tokens = accounts
    with _client(tokens["owner"]) as owner:
        settings_url = "/admin/?view=ai"
        form = {
            "csrf": _form_token(owner.get(settings_url)), "action": "policy",
            "web_per_user": "1", "web_total": "2", "desktop_per_user": "10", "desktop_total": "2",
        }
        assert owner.post(settings_url, data={**form, "desktop_total": "-1"}, headers={"Origin": SITE}).status_code == 422
        assert owner.post(settings_url, data=form, headers={"Origin": SITE}, follow_redirects=False).status_code == 303
        with ThreadPoolExecutor(max_workers=8) as pool:
            decisions = list(pool.map(lambda _: quota.desktop_quota(ids["member"], reserve=True), range(10)))
        assert sum(decisions) == 2
        assert not quota.desktop_quota(ids["owner"])
        unlimited = {**form, "desktop_per_user": "", "desktop_total": ""}
        assert owner.post(settings_url, data=unlimited, headers={"Origin": SITE}, follow_redirects=False).status_code == 303
        with storage.connect() as con:
            assert quota.limits(con, "desktop") == quota.Limits(None, None)
        assert quota.desktop_quota(ids["member"], reserve=True)
        quota.consume(ids["member"])
        with pytest.raises(RuntimeError, match="Daily AI limit"):
            quota.consume(ids["member"])
        user_url = f"/admin/?view=users&uid={ids['member']}"
        user_form = {
            "csrf": form["csrf"], "action": "user_policy", "target": str(ids["member"]),
            "web_limit": "5", "desktop_limit": "",
        }
        assert owner.post(user_url, data=user_form, headers={"Origin": SITE}, follow_redirects=False).status_code == 303
        quota.consume(ids["member"])
        with pytest.raises(RuntimeError, match="Daily AI limit"):
            quota.consume(ids["member"])


def test_feedback_is_escaped_and_can_be_resolved(accounts):
    _, tokens = accounts
    message = '<script>alert("feedback")</script>'
    with scoped(tokens["member"], write=True) as (session, _):
        feedback_id = feedback.submit(session, "功能问题", message)
    with _client(tokens["owner"]) as owner:
        url = "/admin/?view=feedback"
        page = owner.get(url)
        assert page.status_code == 200
        assert message not in page.text and "&lt;script&gt;" in page.text
        assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
        form = {"csrf": _form_token(page), "action": "resolve", "target": str(feedback_id)}
        assert owner.post(url, data=form, headers={"Origin": SITE}).status_code == 200
        assert "已处理" in owner.get(url).text
