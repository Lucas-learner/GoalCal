"""Owner-only console using the existing browser sign-in."""
from functools import lru_cache
from pathlib import Path
import secrets
from urllib.parse import parse_qsl

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import HTMLResponse, PlainTextResponse, RedirectResponse

from .. import auth, quota
from ..config import ROOT
from ..crypto import scoped_token
from . import admin_data as data
from .admin_auth import can_manage, owner
from .http import COOKIE, valid_origin

HOME = "/admin/"
VIEWS = {"overview": "运营概览", "users": "用户管理", "ai": "AI 额度", "feedback": "用户反馈"}
HEADERS = {
    # Cloudflare's HTML rewriting depends on a decoder script, which the console's CSP blocks.
    "Cache-Control": "private, no-store, no-transform",
    "Referrer-Policy": "same-origin",
    "X-Content-Type-Options": "nosniff",
    "X-Robots-Tag": "noindex, nofollow",
    "X-Frame-Options": "DENY",
}


@lru_cache(maxsize=1)
def _template():
    from jinja2 import Environment, FileSystemLoader, select_autoescape

    directory = Path(__file__).with_name("templates")
    tokens = ROOT / "frontend/dist/theme-tokens.css"
    if not tokens.is_file():
        tokens = ROOT / "frontend/src/styles/tokens.css"
    style = tokens.read_text(encoding="utf-8") + "\n" + (directory / "admin.css").read_text(encoding="utf-8")
    env = Environment(loader=FileSystemLoader(directory), autoescape=select_autoescape())
    return env.get_template("admin.html"), style


def _render(request, principal, allowed, csrf, *, message=None, status=200):
    query = request.query_params
    view = query.get("view") or "overview"
    if view not in VIEWS:
        view = "overview"
    params = {
        "principal": principal, "allowed": allowed, "views": VIEWS, "view": view,
        "csrf": csrf, "message": message, "saved": query.get("saved") == "1",
        "max_per_user": quota.MAX_PER_USER, "max_total": quota.MAX_TOTAL,
    }
    if view == "overview":
        accounts, connected, usage = data.overview()
        params.update(accounts=accounts, connected=connected, usage=usage)
    elif view == "ai":
        policies, usage = data.quotas()
        params.update(policies=policies, usage=usage)
    elif view == "feedback":
        params.update(rows=data.feedback_rows())
    else:
        user_id = data.positive_id(query.get("uid"))
        search = (query.get("q") or "").strip()[:128]
        state = query.get("state") if query.get("state") in {"active", "disabled"} else ""
        page = data.positive_id(query.get("page")) or 1
        if user_id is not None:
            # The default dashboard only loads the account summaries requested by the admin.
            params.update(user=data.user_detail(user_id))
            if not params["user"] and not message:
                params.update(message="找不到这个账号。")
                status = 404
        else:
            users, count, page, pages = data.users(search, state, page)
            params.update(user=None, users=users, count=count, page=page, pages=pages, search=search, state=state)
        params.update(user_id=user_id)
    template, style = _template()
    nonce = secrets.token_urlsafe(24)
    theme = request.cookies.get("goalcal_theme", "")
    html = template.render(style=style, nonce=nonce, theme=theme if theme in {"light", "dark"} else "", **params)
    headers = {**HEADERS, "Content-Security-Policy": (
        f"default-src 'none'; style-src 'nonce-{nonce}'; img-src 'self'; form-action 'self'; "
        "base-uri 'none'; frame-ancestors 'none'"
    )}
    return HTMLResponse(html, status_code=status, headers=headers)


async def _form(request):
    if request.headers.get("content-type", "").split(";", 1)[0] != "application/x-www-form-urlencoded":
        raise ValueError("Expected an HTML form")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > 4096:
            raise ValueError("Form too large")
        body.extend(chunk)
    pairs = parse_qsl(body.decode("utf-8"), keep_blank_values=True, strict_parsing=True, max_num_fields=12)
    form = dict(pairs)
    if len(form) != len(pairs):
        raise ValueError("Duplicate form fields")
    return form


async def console(request: Request):
    configured = owner()
    if configured is None:
        return PlainTextResponse("Not found", status_code=404, headers=HEADERS)
    owner_id, _ = configured
    token = request.cookies.get(COOKIE)
    try:
        principal = await run_in_threadpool(auth.authenticate, token)
    except auth.AuthError:
        if request.method == "POST":
            return PlainTextResponse("请重新登录 GoalCal。", status_code=401, headers=HEADERS)
        return RedirectResponse("/_goalcal/login?next=/admin/", status_code=303, headers=HEADERS)
    if not await run_in_threadpool(can_manage, principal.user_id):
        return PlainTextResponse("此账号没有管理员权限。", status_code=403, headers=HEADERS)

    csrf = await run_in_threadpool(scoped_token, "admin-form", token)
    if request.method != "POST":
        if request.url.path == "/admin":
            return RedirectResponse(HOME, status_code=307, headers=HEADERS)
        return await run_in_threadpool(_render, request, principal, {owner_id}, csrf)
    try:
        if not valid_origin(request):
            raise ValueError("Invalid origin")
        form = await _form(request)
        presented = form.get("csrf", "")
        if not presented.isascii() or not secrets.compare_digest(csrf, presented):
            raise ValueError("Invalid form token")
    except ValueError:
        return PlainTextResponse("表单验证失败，请刷新后台后重试。", status_code=403, headers=HEADERS)

    try:
        target = await run_in_threadpool(_change, form, principal.user_id, {owner_id})
    except data.AdminInputError as exc:
        return await run_in_threadpool(_render, request, principal, {owner_id}, csrf, message=str(exc), status=422)
    return RedirectResponse(HOME + target, status_code=303, headers=HEADERS)


def _change(form, actor_id, allowed):
    action = form.get("action")
    if action == "policy":
        data.save_policy(form, actor_id)
        return "?view=ai&saved=1"
    target = data.positive_id(form.get("target"))
    if target is None:
        raise data.AdminInputError("无效的记录编号。")
    if action == "user_policy":
        data.save_user_limits(form, actor_id, target)
    elif action in {"disable", "enable"}:
        if target in allowed:
            raise data.AdminInputError("请在服务器上变更管理员账号状态。")
        data.set_account_state(actor_id, target, disabled=action == "disable")
    elif action == "resolve":
        data.resolve_feedback(actor_id, target)
        return "?view=feedback&saved=1"
    else:
        raise data.AdminInputError("找不到这项操作。")
    return f"?view=users&uid={target}&saved=1"
