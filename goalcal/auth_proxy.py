"""Same-origin authentication, React frontend and Web API gateway.

The gateway owns the HttpOnly browser cookie and authenticates the Web API.
Session tokens are never sent into page JavaScript or a URL.
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import html
import json
import logging
import os
import re
import secrets
from urllib.parse import quote, urlsplit

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.middleware.gzip import GZipMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, PlainTextResponse, RedirectResponse, Response, JSONResponse
from starlette.routing import Route, Mount

from . import auth
from .i18n import normalize_lang
from .web.auth_pages import (
    COOKIE_NAME,
    FORM_COOKIE_NAME,
    LANG_COOKIE_NAME,
    THEME_COOKIE_NAME,
    SESSION_SECONDS,
    FORM_COOKIE_SECONDS,
    _AUTH_COPY,
    _auth_shell_response,
    _forgot_password_page,
    _form_token_for,
    _login_page,
    _request_lang,
    _request_theme,
    _reset_password_page,
    _secure_cookie,
    english_auth_error,
    localize_auth_error,
)

_PUBLIC_BRAND_ICONS = {
    "/favicon.svg": ("favicon.svg", "image/svg+xml"),
    "/favicon.ico": ("favicon.ico", "image/x-icon"),
    "/apple-touch-icon.png": ("apple-touch-icon.png", "image/png"),
}


async def _small_form(request: Request) -> bool:
    try:
        size = int(request.headers.get("content-length", "0"))
    except ValueError:
        return False
    return 0 <= size <= 4096 and len(await request.body()) <= 4096


def _valid_form_token(request: Request, form) -> bool:
    cookie = request.cookies.get(FORM_COOKIE_NAME, "")
    submitted = str(form.get("csrf", ""))
    return bool(cookie and submitted and secrets.compare_digest(cookie, submitted))


def _browser_token(request: Request) -> str | None:
    token = request.cookies.get(COOKIE_NAME)
    try:
        auth.authenticate(token)
    except auth.AuthError:
        return None
    return token


def _same_origin_post(request: Request) -> bool:
    """Reject cross-site form posts while allowing clients without Origin."""
    if request.headers.get("sec-fetch-site", "").lower() == "cross-site":
        return False
    origin = request.headers.get("origin")
    if not origin:
        return True
    parsed = urlsplit(origin)
    hosts = {request.headers.get("host", "").lower()}
    forwarded = request.headers.get("x-forwarded-host", "").split(",", 1)[0].strip().lower()
    if forwarded:
        hosts.add(forwarded)
    return parsed.scheme in {"http", "https"} and parsed.netloc.lower() in hosts


def _root_app_enabled() -> bool:
    return os.getenv("GOALCAL_ROOT_APP", "1").strip().lower() in {"1", "true", "yes", "on"}


async def health(request: Request) -> Response:
    """Readiness checks the actual Web database and built frontend, not Streamlit."""
    from .config import ROOT
    from .db import get_engine
    from .migrations import VERSION

    def ready():
        try:
            with get_engine().connect() as con:
                schema = con.exec_driver_sql('PRAGMA user_version').scalar()
            return (
                schema == VERSION
                and (ROOT / 'frontend/dist/index.html').is_file()
                and (ROOT / 'frontend/dist/intro.html').is_file()
            )
        except Exception:
            return False

    ok = await run_in_threadpool(ready)
    return JSONResponse({'status': 'ok' if ok else 'unavailable', 'application': 'goalcal-web'},
                        status_code=200 if ok else 503, headers={'Cache-Control': 'no-store'})


def _resolve_app_next(next_value: str | None) -> str | None:
    if next_value is None or next_value == "":
        return "/app/" if _root_app_enabled() else None
    if any(ch in next_value for ch in ("\r", "\n", "\\")):
        return None
    parsed = urlsplit(next_value)
    if parsed.scheme or parsed.netloc or parsed.fragment or parsed.path.startswith("//"):
        return None
    if parsed.path in {"/admin", "/admin/"} and not parsed.query:
        return "/admin/"
    if parsed.path != "/app" and not parsed.path.startswith("/app/"):
        return None
    if ".." in parsed.path.split("/"):
        return None
    path = "/app/" if parsed.path == "/app" else parsed.path
    return path + (f"?{parsed.query}" if parsed.query else "")


def _is_app_target(next_value: str | None) -> bool:
    return bool(_resolve_app_next(next_value))


def _apply_login_lang(token: str, lang: str) -> None:
    if lang not in {"zh", "en"}:
        return
    from .web.core import Service
    from .web.http import scoped

    with scoped(token, write=True) as (session, principal):
        Service(
            session, principal.user_id, principal.tz, datetime.now(timezone.utc), lang=lang
        ).update_me({"lang": lang})


async def _parse_auth_form(request: Request, *, register: bool = False):
    if not _same_origin_post(request) or not await _small_form(request):
        return None, PlainTextResponse("Invalid form submission", status_code=403)
    form = await request.form()
    next_target = _resolve_app_next(str(form.get("next")) if form.get("next") is not None else None)
    lang = _request_lang(request)
    if not _valid_form_token(request, form):
        return None, _login_page(
            request,
            _AUTH_COPY[lang]["form_expired"],
            register=register,
            next_target=next_target,
            status_code=403,
        )
    return (form, next_target, lang), None


async def login(request: Request) -> Response:
    if request.method == "GET":
        return _login_page(request, next_target=_resolve_app_next(request.query_params.get("next")))
    parsed, error_response = await _parse_auth_form(request)
    if error_response is not None:
        return error_response
    form, next_target, lang = parsed
    try:
        token = await run_in_threadpool(
            auth.login, str(form.get("username", "")), str(form.get("password", ""))
        )
    except auth.AuthError as exc:
        return _login_page(request, localize_auth_error(str(exc), lang), next_target=next_target)
    cookie_lang = normalize_lang(request.cookies.get(LANG_COOKIE_NAME))
    if cookie_lang:
        await run_in_threadpool(_apply_login_lang, token, cookie_lang)
    response = RedirectResponse(next_target or "/", status_code=303)
    response.set_cookie(
        COOKIE_NAME, token, max_age=auth.session_ttl_seconds(), path="/",
        secure=_secure_cookie(request), httponly=True, samesite="lax",
    )
    response.headers["Cache-Control"] = "no-store"
    return response


async def register(request: Request) -> Response:
    if request.method == "GET":
        return _login_page(request, register=True, next_target=_resolve_app_next(request.query_params.get("next")))
    parsed, error_response = await _parse_auth_form(request, register=True)
    if error_response is not None:
        return error_response
    form, next_target, lang = parsed
    try:
        await run_in_threadpool(
            auth.create_user,
            str(form.get("username", "")), str(form.get("password", "")),
            str(form.get("tz", "Asia/Shanghai")), str(form.get("invitation", "")),
            email=str(form.get("email", "")) if form.get("email") is not None else None,
        )
    except auth.AuthError as exc:
        return _login_page(request, localize_auth_error(str(exc), lang), register=True, next_target=next_target)
    return _login_page(request, _AUTH_COPY[lang]["created"], next_target=next_target, info_notice=True)


def _build_password_reset_email(reset_url: str, username: str) -> tuple[str, str, str]:
    subject = "GoalCal 密码重置 / Password Reset"
    safe_user = html.escape(username)
    safe_url = html.escape(reset_url, quote=True)
    text_body = (
        f"你好 {username}：\n\n"
        "我们收到了你的 GoalCal 密码重置请求。请点击下方链接设置新密码（30 分钟内有效，仅可使用一次）：\n"
        f"{reset_url}\n\n"
        "如果这不是你本人操作，请忽略此邮件，你的密码不会发生任何变化。\n\n"
        "—\n"
        f"Hi {username},\n\n"
        "We received a request to reset your GoalCal password. Open the link below to set a new password "
        "(valid for 30 minutes, one-time use):\n"
        f"{reset_url}\n\n"
        "If you did not request this, you can safely ignore this email."
    )
    html_body = (
        '<!doctype html><html><body style="margin:0;padding:24px;background:#fafaf8;color:#1d1d1f;'
        'font-family:-apple-system,BlinkMacSystemFont,\'SF Pro Display\',\'PingFang SC\',Arial,sans-serif;">'
        '<div style="max-width:520px;margin:0 auto;background:#fffefd;border:1px solid rgba(29,29,31,0.1);'
        'border-radius:13px;padding:24px;">'
        '<div style="font-size:16px;font-weight:700;margin-bottom:12px;">GoalCal</div>'
        f'<p style="font-size:14px;line-height:1.6;margin:0 0 12px;">你好 {safe_user}，</p>'
        '<p style="font-size:14px;line-height:1.6;margin:0 0 18px;color:#4a4a4f;">'
        '请点击下方按钮重置你的 GoalCal 密码（链接 <strong>30 分钟</strong>内有效，仅可使用一次）：</p>'
        f'<p style="margin:0 0 18px;"><a href="{safe_url}" '
        'style="display:inline-block;padding:10px 18px;background:#303638;color:#ffffff;'
        'text-decoration:none;border-radius:9px;font-size:13px;font-weight:600;">重置密码 / Reset password</a></p>'
        f'<p style="font-size:12px;line-height:1.5;color:#6e6e73;word-break:break-all;margin:0 0 16px;">{safe_url}</p>'
        '<p style="font-size:12px;line-height:1.5;color:#6e6e73;margin:0;">'
        '如果这不是你本人发起的请求，请直接忽略本邮件。<br>'
        'If you did not request a password reset, you can safely ignore this email.</p>'
        '</div></body></html>'
    )
    return subject, text_body, html_body


async def forgot_password(request: Request) -> Response:
    from . import mailer

    caps = mailer.smtp_capabilities()
    smtp_ok = bool(caps.get("configured"))
    if request.method == "GET":
        return _forgot_password_page(
            request,
            smtp_configured=smtp_ok,
            next_target=_resolve_app_next(request.query_params.get("next")),
        )
    if not _same_origin_post(request) or not await _small_form(request):
        return PlainTextResponse("Invalid form submission", status_code=403)
    form = await request.form()
    next_target = _resolve_app_next(str(form.get("next")) if form.get("next") is not None else None)
    lang = _request_lang(request)
    copy = _AUTH_COPY[lang]
    email_raw = str(form.get("email", ""))
    if not _valid_form_token(request, form):
        return _forgot_password_page(
            request,
            copy["form_expired"],
            smtp_configured=smtp_ok,
            email_value=email_raw,
            next_target=next_target,
            status_code=403,
        )
    if not smtp_ok:
        return _forgot_password_page(
            request,
            copy["forgot_smtp_missing"],
            smtp_configured=False,
            email_value=email_raw,
            next_target=next_target,
            status_code=503,
        )
    try:
        issued = await run_in_threadpool(auth.request_password_reset, email_raw)
    except auth.AuthError as exc:
        return _forgot_password_page(
            request,
            localize_auth_error(str(exc), lang),
            smtp_configured=smtp_ok,
            email_value=email_raw,
            next_target=next_target,
        )

    if issued is not None:
        token, to_email, username = issued
        public_base = os.getenv("GOALCAL_PUBLIC_URL", "").strip().rstrip("/") or _public_base_url(request).rstrip("/")
        reset_url = f"{public_base}/_goalcal/reset-password?token={quote(token, safe='')}"
        if next_target:
            reset_url += f"&next={quote(next_target, safe='')}"
        subject, text_body, html_body = _build_password_reset_email(reset_url, username)
        try:
            await run_in_threadpool(
                mailer.send_email,
                to_address=to_email,
                subject=subject,
                text_body=text_body,
                html_body=html_body,
            )
        except mailer.MailerError:
            logging.getLogger("goalcal.audit").warning("password_reset_email_failed", exc_info=True)
            return _forgot_password_page(
                request,
                copy["forgot_send_failed"],
                smtp_configured=smtp_ok,
                email_value=email_raw,
                next_target=next_target,
                status_code=502,
            )

    return _forgot_password_page(
        request,
        copy["forgot_sent"],
        info_notice=True,
        smtp_configured=smtp_ok,
        next_target=next_target,
    )


async def reset_password(request: Request) -> Response:
    if request.method == "GET":
        token = request.query_params.get("token", "").strip()
        next_target = _resolve_app_next(request.query_params.get("next"))
        valid = await run_in_threadpool(auth.verify_password_reset_token, token)
        return _reset_password_page(
            request,
            token=token,
            token_valid=valid,
            next_target=next_target,
        )
    if not _same_origin_post(request) or not await _small_form(request):
        return PlainTextResponse("Invalid form submission", status_code=403)
    form = await request.form()
    next_target = _resolve_app_next(str(form.get("next")) if form.get("next") is not None else None)
    token = str(form.get("token", "")).strip()
    lang = _request_lang(request)
    copy = _AUTH_COPY[lang]
    if not _valid_form_token(request, form):
        valid = await run_in_threadpool(auth.verify_password_reset_token, token)
        return _reset_password_page(
            request,
            copy["form_expired"],
            token=token,
            token_valid=valid,
            next_target=next_target,
            status_code=403,
        )
    password = str(form.get("password", ""))
    confirm_password = str(form.get("confirm_password", ""))
    if password != confirm_password:
        valid = await run_in_threadpool(auth.verify_password_reset_token, token)
        return _reset_password_page(
            request,
            localize_auth_error("两次输入的密码不一致", lang),
            token=token,
            token_valid=valid,
            next_target=next_target,
        )
    try:
        await run_in_threadpool(auth.complete_password_reset, token, password)
    except auth.AuthError as exc:
        msg = str(exc)
        is_token_err = "重置链接无效" in msg
        return _reset_password_page(
            request,
            localize_auth_error(msg, lang),
            token="" if is_token_err else token,
            token_valid=not is_token_err,
            next_target=next_target,
        )
    response = _login_page(
        request,
        copy["password_reset_done"],
        next_target=next_target,
        info_notice=True,
    )
    response.delete_cookie(COOKIE_NAME, path="/")
    return response


def _safe_auth_next(target: str | None) -> str:
    if not target:
        return "/"
    parsed = urlsplit(target)
    if parsed.scheme or parsed.netloc or not parsed.path.startswith("/") or parsed.path.startswith("//"):
        return "/"
    return parsed.path + (f"?{parsed.query}" if parsed.query else "")


async def set_language(request: Request) -> Response:
    raw_lang = request.query_params.get("lang", "")
    lang = normalize_lang(raw_lang)
    target = _safe_auth_next(request.query_params.get("next"))
    response = RedirectResponse(target, status_code=303)
    if lang:
        response.set_cookie(
            LANG_COOKIE_NAME, lang, max_age=365 * 24 * 60 * 60, path="/",
            secure=_secure_cookie(request), httponly=False, samesite="lax",
        )
    else:
        response.delete_cookie(LANG_COOKIE_NAME, path="/")
    response.headers["Cache-Control"] = "no-store"
    return response


async def logout(request: Request) -> Response:
    # 登出不读取表单正文或依赖登录 CSRF cookie；始终清掉浏览器 session。
    if not _same_origin_post(request):
        return PlainTextResponse("Invalid request origin", status_code=403)
    token = _browser_token(request)
    if token is not None:
        auth.logout(token)
    target = "/_goalcal/login?next=/app/" if _is_app_target(request.query_params.get("next")) else "/"
    response = RedirectResponse(target, status_code=303)
    response.delete_cookie(COOKIE_NAME, path="/")
    response.headers["Cache-Control"] = "no-store"
    return response


async def public_brand_icon(request: Request) -> Response:
    spec = _PUBLIC_BRAND_ICONS.get(request.url.path)
    if spec is None:
        return PlainTextResponse("Not found", status_code=404)
    filename, media_type = spec
    from .config import ROOT
    for directory in (ROOT / "frontend" / "dist", ROOT / "frontend" / "public"):
        candidate = directory / filename
        if candidate.is_file():
            return FileResponse(candidate, media_type=media_type, headers={
                "Cache-Control": "public, max-age=86400",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "same-origin",
            })
    return PlainTextResponse("Not found", status_code=404)


async def landing(request: Request) -> Response:
    token = _browser_token(request)
    if token is not None:
        try:
            await run_in_threadpool(auth.authenticate, token)
            return RedirectResponse("/app/", status_code=307)
        except auth.AuthError:
            pass
    from .config import ROOT
    page = ROOT / "frontend" / "dist" / "intro.html"
    if not page.is_file():
        return PlainTextResponse("Frontend not built. Run npm ci && npm run build in frontend/.", status_code=503)
    return FileResponse(page, headers={
        "Cache-Control": "no-store",
        "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "same-origin",
    })


async def root_or_not_found(request: Request) -> Response:
    if _root_app_enabled() and request.url.path == "/" and request.method in {"GET", "HEAD"}:
        return await landing(request)
    return PlainTextResponse("Not found", status_code=404)


_FEED_TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{32,128}")


def _public_base_url(request: Request) -> str:
    scheme = request.url.scheme
    if request.client is None or request.client.host in {"127.0.0.1", "::1"}:
        forwarded = request.headers.get("x-forwarded-proto", "").split(",", 1)[0].strip().lower()
        if forwarded in {"http", "https"}:
            scheme = forwarded
    host = request.headers.get("host") or request.url.netloc
    return f"{scheme}://{host}" if host else ""


async def calendar_feed(request: Request) -> Response:
    """Public token-authenticated read-only .ics subscription feed."""
    filename = request.path_params.get("filename", "")
    if not filename.endswith(".ics"):
        return PlainTextResponse("Not found", status_code=404)
    token = filename[:-4]
    if not _FEED_TOKEN_RE.fullmatch(token):
        return PlainTextResponse("Not found", status_code=404)
    from .domain.calendar_sync import serve_feed_by_token

    status, body, etag = await run_in_threadpool(
        serve_feed_by_token,
        token,
        if_none_match=request.headers.get("if-none-match"),
        base_url=_public_base_url(request),
    )
    if status == 404:
        return PlainTextResponse("Not found", status_code=404, headers={"Cache-Control": "no-store"})
    headers = {
        "Cache-Control": "private, no-cache",
        "X-Content-Type-Options": "nosniff",
        "X-Robots-Tag": "noindex, nofollow",
    }
    if etag:
        headers["ETag"] = etag
    if status == 304:
        return Response(b"", status_code=304, headers=headers)
    headers["Content-Disposition"] = 'inline; filename="goalcal.ics"'
    return Response(
        b"" if request.method == "HEAD" else body,
        status_code=200,
        media_type="text/calendar; charset=utf-8",
        headers=headers,
    )


def _sync_worker_enabled() -> bool:
    return os.getenv("GOALCAL_SYNC_WORKER", "1").strip().lower() not in {"0", "false", "no", "off"}


_OAUTH_COOKIE_NAME = "goalcal_oauth_state"


def _oauth_redirect_uri(request: Request, provider: str) -> str:
    from .config import settings
    base = str(request.base_url).rstrip("/") if settings.desktop else _public_base_url(request).rstrip("/")
    return f"{base}/_goalcal/oauth/{provider}/callback"


async def oauth_start(request: Request) -> Response:
    """Start Google / Outlook OAuth 2.0 PKCE flow for an authenticated user."""
    provider = request.path_params.get("provider", "").strip().lower()
    if provider not in {"google", "outlook"}:
        return PlainTextResponse("Not found", status_code=404)
    token = request.cookies.get(COOKIE_NAME)
    try:
        principal = await run_in_threadpool(auth.authenticate, token)
    except auth.AuthError:
        return RedirectResponse("/_goalcal/login?next=/app/settings%3Fsection%3Dsync", status_code=303)

    from .crypto import sign_oauth_state
    from .config import settings
    from .domain.sync_providers import (
        GoogleCalendarAdapter,
        OutlookCalendarAdapter,
        generate_pkce_pair,
        provider_capabilities,
    )

    caps = provider_capabilities()
    if not caps.get(provider, {}).get("configured"):
        return RedirectResponse("/app/settings?section=sync&oauth_error=not_configured", status_code=303)

    verifier, challenge = generate_pkce_pair()
    if settings.desktop and provider == "google":
        from .desktop_google import begin
        state = secrets.token_urlsafe(32)
        auth_url = GoogleCalendarAdapter.authorize_url(
            redirect_uri=_oauth_redirect_uri(request, provider), state=state, code_challenge=challenge,
        )
        begin(state, token, verifier)
        return RedirectResponse(auth_url, status_code=302, headers={"Cache-Control": "no-store"})

    nonce = secrets.token_urlsafe(16)
    state_token = sign_oauth_state({"uid": principal.user_id, "provider": provider, "nonce": nonce})
    cookie_token = sign_oauth_state({"uid": principal.user_id, "provider": provider, "nonce": nonce, "verifier": verifier})
    redirect_uri = _oauth_redirect_uri(request, provider)
    if provider == "google":
        auth_url = GoogleCalendarAdapter.authorize_url(redirect_uri=redirect_uri, state=state_token, code_challenge=challenge)
    else:
        auth_url = OutlookCalendarAdapter.authorize_url(redirect_uri=redirect_uri, state=state_token, code_challenge=challenge)

    resp = RedirectResponse(auth_url, status_code=302)
    resp.set_cookie(
        _OAUTH_COOKIE_NAME,
        cookie_token,
        max_age=600,
        path="/_goalcal/oauth/",
        secure=_secure_cookie(request),
        httponly=True,
        samesite="lax",
    )
    return resp


def _complete_oauth_sync_db(
    *,
    user_id: int,
    provider: str,
    account_label: str,
    secrets_dict: dict,
    expires_at,
    calendars: list,
) -> tuple[int, list[int]]:
    from datetime import datetime as _dt, timezone as _tz
    from sqlalchemy import select as _select
    from sqlalchemy.orm import Session as _Session
    from . import db as _db
    from .crypto import encrypt_secrets
    from .domain.bidirectional_sync import backfill_goalcal_source
    from .models import CalendarConnection
    from .web.calendar_sync import upsert_connection_sources

    now_naive = _dt.now(_tz.utc).replace(tzinfo=None)
    encrypted = encrypt_secrets(secrets_dict)
    with _db.get_engine().connect() as connection:
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        ws = _Session(bind=connection, expire_on_commit=False, join_transaction_mode="rollback_only")
        try:
            conn = ws.scalar(
                _select(CalendarConnection).where(
                    CalendarConnection.user_id == user_id,
                    CalendarConnection.provider == provider,
                    CalendarConnection.account_label == account_label,
                )
            )
            if conn is None:
                conn = CalendarConnection(
                    user_id=user_id,
                    provider=provider,
                    account_label=account_label[:200],
                    server_url="",
                    username=account_label[:200],
                    encrypted_secrets=encrypted,
                    token_expires_at=expires_at,
                    status="active",
                    last_error="",
                    created_at=now_naive,
                    updated_at=now_naive,
                )
                ws.add(conn)
                ws.flush()
            else:
                if not secrets_dict.get("refresh_token") and conn.encrypted_secrets:
                    from .crypto import decrypt_secrets
                    try:
                        prev_sec = decrypt_secrets(conn.encrypted_secrets)
                        if prev_sec.get("refresh_token"):
                            secrets_dict = {**secrets_dict, "refresh_token": prev_sec["refresh_token"]}
                            encrypted = encrypt_secrets(secrets_dict)
                    except Exception:
                        pass
                conn.encrypted_secrets = encrypted
                conn.token_expires_at = expires_at
                conn.status = "active"
                conn.last_error = ""
                conn.updated_at = now_naive

            sources, created = upsert_connection_sources(
                ws,
                user_id=user_id,
                conn=conn,
                calendars=calendars,
                now_naive=now_naive,
                enable_goalcal=True,
            )
            for src in created:
                if src.is_goalcal_calendar and src.enabled:
                    backfill_goalcal_source(ws, user_id, src, now_naive=now_naive)
            source_ids = [s.id for s in sources if s.enabled]
            ws.flush()
            connection.commit()
            return conn.id, source_ids
        except BaseException:
            connection.rollback()
            raise
        finally:
            ws.close()


def _register_webhooks_best_effort(provider: str, public_base: str, secrets_dict: dict, source_ids: list[int]) -> None:
    if not public_base.startswith("https://") or not source_ids:
        return
    from datetime import datetime as _dt, timezone as _tz
    from sqlalchemy.orm import Session as _Session
    from . import db as _db
    from .domain.sync_providers import GoogleCalendarAdapter, OutlookCalendarAdapter
    from .models import CalendarSource

    now_naive = _dt.now(_tz.utc).replace(tzinfo=None)
    callback_url = f"{public_base.rstrip('/')}/calendar/webhook/{provider}"
    session = _db.new_session()
    targets: list[tuple[int, str]] = []
    try:
        for sid in source_ids:
            src = session.get(CalendarSource, sid)
            if src is not None and src.remote_calendar_id:
                targets.append((src.id, src.remote_calendar_id))
    finally:
        session.close()

    updates: list[tuple[int, str, str, str, object]] = []
    for sid, remote_cal_id in targets:
        try:
            channel_id = f"gc-{provider}-{sid}-{secrets.token_hex(6)}"
            wh_secret = secrets.token_urlsafe(24)
            if provider == "google":
                res_id, exp = GoogleCalendarAdapter.watch(
                    remote_cal_id,
                    secrets_dict,
                    callback_url=callback_url,
                    channel_id=channel_id,
                    token=wh_secret,
                )
            else:
                res_id, exp = OutlookCalendarAdapter.watch(
                    remote_cal_id,
                    secrets_dict,
                    callback_url=callback_url,
                    client_state=wh_secret,
                    now_naive=now_naive,
                )
            updates.append((sid, channel_id, res_id, wh_secret, exp))
        except Exception:
            pass  # Webhook failure never blocks initial OAuth connection; polling still syncs.

    if updates:
        with _db.get_engine().connect() as connection:
            connection.exec_driver_sql("BEGIN IMMEDIATE")
            ws = _Session(bind=connection, expire_on_commit=False, join_transaction_mode="rollback_only")
            try:
                for sid, ch_id, res_id, wh_sec, exp in updates:
                    src = ws.get(CalendarSource, sid)
                    if src is not None:
                        src.webhook_channel_id = ch_id[:128]
                        src.webhook_resource_id = res_id[:255]
                        src.webhook_secret = wh_sec[:128]
                        src.webhook_expires_at = exp
                ws.flush()
                connection.commit()
            except BaseException:
                connection.rollback()
            finally:
                ws.close()


async def oauth_callback(request: Request) -> Response:
    """Handle Google / Outlook OAuth callback cleanly outside SQLite write locks."""
    provider = request.path_params.get("provider", "").strip().lower()
    if provider not in {"google", "outlook"}:
        return PlainTextResponse("Not found", status_code=404)
    from .config import settings
    if settings.desktop and provider == "google":
        return await _desktop_google_callback(request)

    def _clear_redirect(url: str) -> Response:
        r = RedirectResponse(url, status_code=302)
        r.delete_cookie(_OAUTH_COOKIE_NAME, path="/_goalcal/oauth/")
        return r

    if request.query_params.get("error"):
        return _clear_redirect("/app/settings?section=sync&oauth_error=denied")

    token = request.cookies.get(COOKIE_NAME)
    try:
        principal = await run_in_threadpool(auth.authenticate, token)
    except auth.AuthError:
        return _clear_redirect("/_goalcal/login?next=/app/settings%3Fsection%3Dsync")

    from .crypto import CredentialError, verify_oauth_state
    from .domain.sync_providers import GoogleCalendarAdapter, OutlookCalendarAdapter, SyncProviderError

    state_raw = request.query_params.get("state", "")
    cookie_raw = request.cookies.get(_OAUTH_COOKIE_NAME, "")
    code = request.query_params.get("code", "")
    try:
        state_data = verify_oauth_state(state_raw)
        cookie_data = verify_oauth_state(cookie_raw)
    except CredentialError:
        return _clear_redirect("/app/settings?section=sync&oauth_error=invalid_state")

    if (
        not code
        or state_data.get("uid") != principal.user_id
        or cookie_data.get("uid") != principal.user_id
        or state_data.get("provider") != provider
        or cookie_data.get("provider") != provider
        or not secrets.compare_digest(str(state_data.get("nonce", "")), str(cookie_data.get("nonce", "")))
    ):
        return _clear_redirect("/app/settings?section=sync&oauth_error=invalid_state")

    verifier = str(cookie_data.get("verifier") or "")
    redirect_uri = _oauth_redirect_uri(request, provider)
    public_base = _public_base_url(request)

    def _finish_exchange():
        if provider == "google":
            secrets_dict, expires_at = GoogleCalendarAdapter.exchange_code(
                code=code, redirect_uri=redirect_uri, code_verifier=verifier
            )
            label = GoogleCalendarAdapter.userinfo_email(secrets_dict)
            calendars = GoogleCalendarAdapter.discover(secrets_dict, tz=principal.tz, ensure_goalcal=True)
        else:
            secrets_dict, expires_at = OutlookCalendarAdapter.exchange_code(
                code=code, redirect_uri=redirect_uri, code_verifier=verifier
            )
            label = OutlookCalendarAdapter.userinfo_email(secrets_dict)
            calendars = OutlookCalendarAdapter.discover(secrets_dict, ensure_goalcal=True)
        _, source_ids = _complete_oauth_sync_db(
            user_id=principal.user_id,
            provider=provider,
            account_label=label,
            secrets_dict=secrets_dict,
            expires_at=expires_at,
            calendars=calendars,
        )
        _register_webhooks_best_effort(provider, public_base, secrets_dict, source_ids)
        return source_ids

    try:
        await run_in_threadpool(_finish_exchange)
    except SyncProviderError:
        return _clear_redirect("/app/settings?section=sync&oauth_error=exchange_failed")
    except Exception:
        logging.getLogger("goalcal.calendar_sync").warning("oauth_callback_failed provider=%s", provider, exc_info=True)
        return _clear_redirect("/app/settings?section=sync&oauth_error=exchange_failed")

    return _clear_redirect(f"/app/settings?section=sync&connected={provider}")


async def _desktop_google_callback(request: Request) -> Response:
    from .desktop_google import consume
    from .domain.sync_providers import GoogleCalendarAdapter
    from .i18n import pick

    lang = _request_lang(request)
    pending = consume(request.query_params.get("state", ""))
    code = request.query_params.get("code", "")
    headers = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}
    if not pending or not code or request.query_params.get("error"):
        return PlainTextResponse(pick(
            lang, "Google 日历授权未完成。请回到 GoalCal 重试。",
            "Google Calendar authorization was not completed. Return to GoalCal to retry.",
        ), status_code=400, headers=headers)

    def finish():
        principal = auth.authenticate(pending.token)
        credentials, expires_at = GoogleCalendarAdapter.exchange_code(
            code=code, redirect_uri=_oauth_redirect_uri(request, "google"), code_verifier=pending.verifier,
        )
        label = GoogleCalendarAdapter.userinfo_email(credentials)
        calendars = GoogleCalendarAdapter.discover(credentials, tz=principal.tz, ensure_goalcal=True)
        _complete_oauth_sync_db(
            user_id=principal.user_id, provider="google", account_label=label,
            secrets_dict=credentials, expires_at=expires_at, calendars=calendars,
        )

    try:
        await run_in_threadpool(finish)
    except Exception as exc:
        logging.getLogger("goalcal.calendar_sync").warning("desktop_google_oauth_failed error_type=%s", type(exc).__name__)
        return PlainTextResponse(pick(
            lang, "无法连接 Google 日历。请回到 GoalCal 重试。",
            "Could not connect Google Calendar. Return to GoalCal to retry.",
        ), status_code=502, headers=headers)
    return PlainTextResponse(pick(
        lang, "Google 日历已连接。可以关闭此标签页并回到 GoalCal。",
        "Google Calendar is connected. Close this tab and return to GoalCal.",
    ), headers=headers)


async def google_webhook(request: Request) -> Response:
    """Receive push notifications from Google Calendar watch channels."""
    channel_id = request.headers.get("x-goog-channel-id", "").strip()
    channel_token = request.headers.get("x-goog-channel-token", "").strip()
    state = request.headers.get("x-goog-resource-state", "").strip().lower()
    if not channel_id or not channel_token:
        return PlainTextResponse("Not found", status_code=404)

    from sqlalchemy import select as _select
    from . import db as _db
    from .models import CalendarSource

    def _lookup_source():
        s = _db.new_session()
        try:
            src = s.scalar(
                _select(CalendarSource).where(
                    CalendarSource.provider == "google",
                    CalendarSource.webhook_channel_id == channel_id,
                    CalendarSource.enabled.is_(True),
                )
            )
            if src is None or not src.webhook_secret or not secrets.compare_digest(src.webhook_secret, channel_token):
                return None
            return src.id
        finally:
            s.close()

    source_id = await run_in_threadpool(_lookup_source)
    if source_id is None:
        return PlainTextResponse("Not found", status_code=404)
    if state != "sync":
        from .domain.bidirectional_sync import sync_native_source_once
        await run_in_threadpool(sync_native_source_once, source_id)
    return Response(status_code=202)


async def outlook_webhook(request: Request) -> Response:
    """Handle Microsoft Graph subscription validation handshake and change notifications."""
    validation_token = request.query_params.get("validationToken")
    if validation_token is not None:
        return PlainTextResponse(validation_token, status_code=200)

    try:
        payload = json.loads((await request.body()).decode("utf-8") or "{}")
    except Exception:
        return PlainTextResponse("Bad request", status_code=400)
    notifications = payload.get("value") if isinstance(payload, dict) else None
    if not isinstance(notifications, list):
        return Response(status_code=202)

    from sqlalchemy import select as _select
    from . import db as _db
    from .domain.bidirectional_sync import sync_native_source_once
    from .models import CalendarSource

    def _matching_sources() -> list[int]:
        s = _db.new_session()
        ids: list[int] = []
        try:
            for item in notifications:
                if not isinstance(item, dict):
                    continue
                sub_id = str(item.get("subscriptionId") or "").strip()
                client_state = str(item.get("clientState") or "").strip()
                if not sub_id or not client_state:
                    continue
                src = s.scalar(
                    _select(CalendarSource).where(
                        CalendarSource.provider == "outlook",
                        CalendarSource.webhook_resource_id == sub_id,
                        CalendarSource.enabled.is_(True),
                    )
                )
                if src is not None and src.webhook_secret and secrets.compare_digest(src.webhook_secret, client_state):
                    if src.id not in ids:
                        ids.append(src.id)
        finally:
            s.close()
        return ids

    source_ids = await run_in_threadpool(_matching_sources)
    for sid in source_ids:
        await run_in_threadpool(sync_native_source_once, sid)
    return Response(status_code=202)


async def _calendar_sync_loop() -> None:
    from .domain.calendar_sync import sync_due_sources_once

    log = logging.getLogger("goalcal.calendar_sync")
    while True:
        try:
            await asyncio.sleep(60)
            await run_in_threadpool(sync_due_sources_once)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.warning("calendar_sync_background_tick_failed", exc_info=True)


async def _sync_outbox_loop() -> None:
    from .domain.bidirectional_sync import process_outbox_once

    log = logging.getLogger("goalcal.bidirectional_sync")
    while True:
        try:
            await asyncio.sleep(3)
            await run_in_threadpool(process_outbox_once)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.warning("sync_outbox_tick_failed", exc_info=True)


async def _reminder_loop() -> None:
    from .domain.reminder_engine import plan_due_notifications_once, process_notification_outbox_once

    log = logging.getLogger("goalcal.reminders")
    while True:
        try:
            await asyncio.sleep(60)
            await run_in_threadpool(plan_due_notifications_once)
            await run_in_threadpool(process_notification_outbox_once)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.warning("reminder_loop_tick_failed", exc_info=True)


@asynccontextmanager
async def _lifespan(_app: Starlette):
    tasks: list[asyncio.Task] = []
    if _sync_worker_enabled():
        tasks.append(asyncio.create_task(_calendar_sync_loop()))
        tasks.append(asyncio.create_task(_sync_outbox_loop()))
        tasks.append(asyncio.create_task(_reminder_loop()))
    try:
        yield
    finally:
        for task in tasks:
            task.cancel()
        for task in tasks:
            try:
                await task
            except asyncio.CancelledError:
                pass


from .web.http import api as web_api, frontend as web_frontend
from .web.hosted_ai import endpoint as hosted_ai_endpoint
from .web.admin_console import console as admin_console


app = Starlette(
    routes=[
        Route("/_goalcal/health", health, methods=["GET", "HEAD"]),
        Route("/admin", admin_console, methods=["GET", "HEAD"]),
        Route("/admin/", admin_console, methods=["GET", "HEAD", "POST"]),
        Route("/_goalcal/desktop-ai/{action:str}", hosted_ai_endpoint, methods=["GET", "POST"]),
        Route("/favicon.svg", public_brand_icon, methods=["GET", "HEAD"]),
        Route("/favicon.ico", public_brand_icon, methods=["GET", "HEAD"]),
        Route("/apple-touch-icon.png", public_brand_icon, methods=["GET", "HEAD"]),
        Route("/calendar/feed/{filename:str}", calendar_feed, methods=["GET", "HEAD"]),
        Route("/calendar/webhook/google", google_webhook, methods=["POST"]),
        Route("/calendar/webhook/outlook", outlook_webhook, methods=["GET", "POST"]),
        Mount("/api/v1", app=web_api),
        Route("/app/{path:path}", web_frontend, methods=["GET", "HEAD"]),
        Route("/app", lambda request: RedirectResponse("/app/", status_code=307)),
        Route("/_goalcal/oauth/{provider:str}/start", oauth_start, methods=["GET"]),
        Route("/_goalcal/oauth/{provider:str}/callback", oauth_callback, methods=["GET"]),
        Route("/_goalcal/login", login, methods=["GET", "POST"]),
        Route("/_goalcal/register", register, methods=["GET", "POST"]),
        Route("/_goalcal/forgot-password", forgot_password, methods=["GET", "POST"]),
        Route("/_goalcal/reset-password", reset_password, methods=["GET", "POST"]),
        Route("/_goalcal/logout", logout, methods=["POST"]),
        Route("/_goalcal/lang", set_language, methods=["GET"]),
        Route("/{path:path}", root_or_not_found, methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]),
    ],
    middleware=[Middleware(GZipMiddleware, minimum_size=500)],
    lifespan=_lifespan,
)
