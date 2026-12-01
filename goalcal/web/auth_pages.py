"""Server-rendered HTML authentication, registration, and password-reset pages."""

from __future__ import annotations

import html
import re
import secrets
from urllib.parse import quote
import zoneinfo

from starlette.requests import Request
from starlette.responses import HTMLResponse

from .. import auth
from ..i18n import normalize_lang, parse_accept_language

COOKIE_NAME = "goalcal_session"
FORM_COOKIE_NAME = "goalcal_form"
LANG_COOKIE_NAME = "goalcal_lang"
THEME_COOKIE_NAME = "goalcal_theme"
SESSION_SECONDS = auth.SESSION_SECONDS
FORM_COOKIE_SECONDS = 7 * 24 * 60 * 60
_FORM_TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{32,128}")

_TIMEZONES = sorted(zoneinfo.available_timezones())
_TZ_OPTIONS_HTML = "".join(
    f'<option value="{html.escape(tz)}"'
    f'{" selected" if tz == "Asia/Shanghai" else ""}>'
    f'{html.escape(tz)}</option>'
    for tz in _TIMEZONES
)

_DETECT_TZ_SCRIPT = """<script nonce="{nonce}">
(function() {{
  try {{
    var tz = Intl.DateTimeFormat().resolvedOptions().timeZone;
    if (!tz) return;
    var sel = document.querySelector('select[name="tz"]');
    if (!sel) return;
    for (var i = 0; i < sel.options.length; i++) {{
      var opt = sel.options[i];
      if (opt.value === tz) {{
        if (i !== 0) {{
          sel.insertBefore(opt, sel.firstChild);
        }}
        sel.value = tz;
        break;
      }}
    }}
  }} catch (e) {{}}
}})();
</script>"""


def english_auth_error(message: str) -> str:
    return {
        "用户名须为 3–32 个英文字母、数字或下划线": "Username must be 3–32 letters, numbers, or underscores.",
        "密码须为 6–256 个字符": "Password must be 6–256 characters.",
        "密码须为 12–256 个字符": "Password must be 6–256 characters.",
        "邮箱格式无效": "Please enter a valid email address.",
        "请填写有效的邮箱地址": "Please enter a valid email address.",
        "无效的时区": "Invalid time zone.",
        "邀请码无效、已使用或已过期": "Invitation code is invalid, used, or expired.",
        "用户名不可用": "Username is unavailable.",
        "该邮箱已被注册": "This email is already registered.",
        "注册尝试过多，请稍后再试": "Too many registration attempts. Please try again later.",
        "登录尝试过多，请在 15 分钟后重试": "Too many login attempts. Try again in 15 minutes.",
        "用户名或密码错误": "Incorrect username or password.",
        "密码重置请求过于频繁，请 15 分钟后再试": "Too many password reset requests. Try again in 15 minutes.",
        "重置链接无效或已过期，请重新申请": "This reset link is invalid or has expired. Please request a new one.",
        "两次输入的密码不一致": "Passwords do not match.",
    }.get(message, message)


def localize_auth_error(message: str, lang: str) -> str:
    return message if lang == "zh" else english_auth_error(message)


def _request_lang(request: Request) -> str:
    cookie_lang = normalize_lang(request.cookies.get(LANG_COOKIE_NAME))
    if cookie_lang:
        return cookie_lang
    return parse_accept_language(request.headers.get("accept-language"), default="en")


def _request_theme(request: Request) -> str:
    raw = (request.cookies.get(THEME_COOKIE_NAME) or "").strip().lower()
    return raw if raw in {"light", "dark"} else ""


def _secure_cookie(request: Request) -> bool:
    host = request.headers.get("host", "").split(":", 1)[0].lower()
    return request.headers.get("x-forwarded-proto", "").lower() == "https" or host not in {"127.0.0.1", "localhost", "[::1]"}


_AUTH_COPY = {
    "zh": {
        "html_lang": "zh-CN",
        "subtitle": "让计划适应你的生活节奏",
        "nav_label": "登录与注册",
        "tab_login": "登录",
        "tab_register": "注册",
        "username": "用户名",
        "username_or_email": "用户名或邮箱",
        "email": "邮箱",
        "invitation": "邀请码",
        "password": "密码",
        "password_new": "密码（至少 6 位）",
        "timezone": "时区",
        "btn_login": "登录",
        "btn_register": "注册",
        "created": "账号已创建，请登录。",
        "form_expired": "表单会话已过期，请再试一次。",
        "switch_label": "语言",
        "forgot_link": "忘记密码？",
        "forgot_title": "找回密码",
        "forgot_desc": "输入绑定账号的邮箱地址，我们会发送一次性重置链接（30 分钟内有效）。",
        "forgot_btn": "发送重置邮件",
        "forgot_sent": "如果该邮箱已绑定 GoalCal 账号，重置密码邮件已发送（30 分钟内有效），请查收收件箱及垃圾邮件箱。",
        "forgot_smtp_missing": "当前服务端尚未配置邮件发送（SMTP），请联系管理员协助重置密码。",
        "forgot_send_failed": "邮件发送暂时失败，请稍后重试。",
        "back_to_login": "返回登录",
        "reset_title": "设置新密码",
        "reset_desc": "请为你的 GoalCal 账号设置新密码（至少 6 个字符）。重置完成后原有登录会话将自动退出。",
        "reset_new_pw": "新密码（至少 6 位）",
        "reset_confirm_pw": "确认新密码",
        "reset_btn": "确认重置密码",
        "reset_invalid": "重置链接无效或已过期，请重新申请。",
        "reset_request_again": "重新申请重置链接",
        "password_reset_done": "密码已重置，请使用新密码登录。",
    },
    "en": {
        "html_lang": "en",
        "subtitle": "Plans that adapt to the rhythm of your life",
        "nav_label": "Authentication",
        "tab_login": "Log in",
        "tab_register": "Create account",
        "username": "Username",
        "username_or_email": "Username or email",
        "email": "Email",
        "invitation": "Invitation code",
        "password": "Password",
        "password_new": "Password (at least 6 characters)",
        "timezone": "Time zone",
        "btn_login": "Log in",
        "btn_register": "Register",
        "created": "Account created. Please log in.",
        "form_expired": "Form session expired. Please try again.",
        "switch_label": "Language",
        "forgot_link": "Forgot password?",
        "forgot_title": "Reset your password",
        "forgot_desc": "Enter the email linked to your account and we will send a one-time reset link (valid for 30 minutes).",
        "forgot_btn": "Send reset email",
        "forgot_sent": "If an account is linked to that email, a password reset link has been sent (valid for 30 minutes). Please check your inbox and spam folder.",
        "forgot_smtp_missing": "Outbound email (SMTP) is not configured on this server yet. Please contact the administrator to reset your password.",
        "forgot_send_failed": "Unable to send email right now. Please try again later.",
        "back_to_login": "Back to log in",
        "reset_title": "Set a new password",
        "reset_desc": "Choose a new password for your GoalCal account (at least 6 characters). Existing sessions will be signed out.",
        "reset_new_pw": "New password (at least 6 characters)",
        "reset_confirm_pw": "Confirm new password",
        "reset_btn": "Update password",
        "reset_invalid": "This reset link is invalid or has expired. Please request a new one.",
        "reset_request_again": "Request a new link",
        "password_reset_done": "Your password has been updated. Please log in with your new password.",
    },
}

_BRAND_MARK_SVG = (
    '<svg viewBox="14 14 92 92" fill="currentColor" focusable="false">'
    '<path d="M 99.05 42 A 43 43 0 0 0 60 17 A 43 43 0 0 0 17 60 A 43 43 0 0 0 19.70 75 H 41.27 A 24 24 0 0 1 36 60 A 24 24 0 0 1 60 36 A 24 24 0 0 1 75.87 42 Z"/>'
    '<path d="M 58 55 H 102.71 A 43 43 0 0 1 100.30 75 H 78.73 A 24 24 0 0 0 82.96 67 H 58 Z"/>'
    '<path d="M 21.83 79.8 A 43 43 0 0 0 27.37 88 H 92.63 A 43 43 0 0 0 98.17 79.8 H 73.56 A 24 24 0 0 1 46.44 79.8 Z"/>'
    '<path d="M 33.17 93.6 A 43 43 0 0 0 86.83 93.6 Z"/>'
    "</svg>"
)


def _auth_shell_response(
    request: Request,
    *,
    lang: str,
    card_html: str,
    current_page: str,
    form_token: str,
    script: str = "",
    script_nonce: str = "",
    status_code: int = 200,
) -> HTMLResponse:
    theme = _request_theme(request)
    theme_attr = f' data-theme="{theme}"' if theme else ""
    copy = _AUTH_COPY[lang]
    zh_href = f"/_goalcal/lang?lang=zh&next={quote(current_page, safe='/')}"
    en_href = f"/_goalcal/lang?lang=en&next={quote(current_page, safe='/')}"
    zh_cls = ' class="active"' if lang == "zh" else ""
    en_cls = ' class="active"' if lang == "en" else ""
    brand_html = f'<span class="brand-mark" aria-hidden="true">{_BRAND_MARK_SVG}</span><span>GoalCal</span>'
    body = f"""<!doctype html><html lang="{copy["html_lang"]}"{theme_attr}><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="icon" type="image/svg+xml" href="/favicon.svg">
<link rel="icon" href="/favicon.ico" sizes="any">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
<title>GoalCal</title><style>
:root{{color-scheme:light;--bg:#fafaf8;--surface:#fffefd;--surface-soft:#f4f4f1;--ink:#1d1d1f;--muted:#6e6e73;--faint:#a1a1a6;--line:rgba(29,29,31,0.08);--line-strong:rgba(29,29,31,0.16);--accent:#303638;--accent-hover:#23282a;--accent-ink:#fff;--blue:#6b7f89;--tab-shadow:0 1px 2px rgba(20,22,24,0.06);--notice-bg:#fdf3e7;--notice-border:rgba(180,120,40,0.2);--notice-ink:#5c3d15;--info-bg:#f2f5f7;--info-border:rgba(107,127,137,0.24);--info-ink:#32444d;--radius:13px;--control:9px;--shadow:0 1px 2px rgba(20,22,24,0.02),0 8px 24px rgba(20,22,24,0.025)}}
:root[data-theme="dark"]{{color-scheme:dark;--bg:#131415;--surface:#1b1c1e;--surface-soft:#242629;--ink:#f0f0ee;--muted:#a2a3a8;--faint:#73757a;--line:rgba(255,255,255,0.09);--line-strong:rgba(255,255,255,0.18);--accent:#e5e7e6;--accent-hover:#d4d7d6;--accent-ink:#161819;--blue:#8aa2ad;--tab-shadow:0 1px 2px rgba(0,0,0,0.35);--notice-bg:rgba(218,162,86,0.12);--notice-border:rgba(218,162,86,0.28);--notice-ink:#f2cd98;--info-bg:rgba(138,162,173,0.12);--info-border:rgba(138,162,173,0.28);--info-ink:#d0dce2;--shadow:0 1px 2px rgba(0,0,0,0.28),0 8px 24px rgba(0,0,0,0.34)}}
@media (prefers-color-scheme:dark){{:root:not([data-theme="light"]){{color-scheme:dark;--bg:#131415;--surface:#1b1c1e;--surface-soft:#242629;--ink:#f0f0ee;--muted:#a2a3a8;--faint:#73757a;--line:rgba(255,255,255,0.09);--line-strong:rgba(255,255,255,0.18);--accent:#e5e7e6;--accent-hover:#d4d7d6;--accent-ink:#161819;--blue:#8aa2ad;--tab-shadow:0 1px 2px rgba(0,0,0,0.35);--notice-bg:rgba(218,162,86,0.12);--notice-border:rgba(218,162,86,0.28);--notice-ink:#f2cd98;--info-bg:rgba(138,162,173,0.12);--info-border:rgba(138,162,173,0.28);--info-ink:#d0dce2;--shadow:0 1px 2px rgba(0,0,0,0.28),0 8px 24px rgba(0,0,0,0.34)}}}}
*{{box-sizing:border-box}}
body{{font:14px/1.5 -apple-system,BlinkMacSystemFont,"SF Pro Display","PingFang SC","Helvetica Neue",Arial,sans-serif;background:var(--bg);color:var(--ink);margin:0;-webkit-font-smoothing:antialiased}}
main{{min-height:100dvh;display:flex;flex-direction:column;align-items:center;justify-content:center;padding:32px 18px}}
.shell{{width:100%;max-width:416px}}
.brand-wrap{{display:flex;flex-direction:column;align-items:center;gap:8px;margin:0 0 24px;text-align:center}}
.brand{{display:inline-flex;align-items:center;gap:10px;font-size:20px;font-weight:720;letter-spacing:-0.04em;margin:0;color:var(--ink)}}
.brand-mark{{width:26px;height:26px;display:inline-flex;align-items:center;justify-content:center;color:var(--ink);flex:0 0 auto}}
.brand-mark svg{{width:100%;height:100%;display:block}}
.subtitle{{margin:0;font-size:12.5px;color:var(--muted)}}
.card{{background:var(--surface);border:1px solid var(--line);border-radius:var(--radius);box-shadow:var(--shadow);padding:24px}}
nav{{display:grid;grid-template-columns:1fr 1fr;gap:4px;padding:4px;background:var(--surface-soft);border-radius:11px;margin-bottom:20px}}
nav a{{display:flex;align-items:center;justify-content:center;min-height:34px;padding:0 12px;border-radius:8px;color:var(--muted);text-decoration:none;font-size:13px;font-weight:500;transition:background-color .15s,color .15s}}
nav a:hover{{color:var(--ink)}}
nav a[aria-current="page"]{{background:var(--surface);color:var(--ink);font-weight:620;box-shadow:var(--tab-shadow)}}
.card-title{{margin:0 0 8px;font-size:16px;font-weight:660;color:var(--ink)}}
.card-desc{{margin:0 0 18px;font-size:12.5px;line-height:1.55;color:var(--muted)}}
label{{display:block;margin:0 0 15px;font-size:12px;font-weight:600;color:var(--ink)}}
input,select{{display:block;width:100%;min-height:40px;margin-top:6px;padding:8px 12px;border:1px solid var(--line-strong);border-radius:var(--control);background:var(--surface);font:400 14px/1.4 inherit;color:var(--ink)}}
input:focus,select:focus,button:focus-visible,nav a:focus-visible,.lang-switch a:focus-visible,.auth-link:focus-visible{{outline:2px solid var(--blue);outline-offset:2px}}
button{{display:inline-flex;align-items:center;justify-content:center;width:100%;height:40px;margin-top:6px;padding:0 16px;border:1px solid var(--accent);border-radius:var(--control);background:var(--accent);color:var(--accent-ink);font:600 13px/1 inherit;cursor:pointer;transition:background-color .15s}}
button:hover{{background:var(--accent-hover)}}
.btn-secondary{{display:inline-flex;align-items:center;justify-content:center;width:100%;height:40px;margin-top:6px;padding:0 16px;border:1px solid var(--line-strong);border-radius:var(--control);background:var(--surface-soft);color:var(--ink);font:600 13px/1 inherit;text-decoration:none;cursor:pointer}}
.btn-secondary:hover{{background:var(--line)}}
.notice{{padding:10px 12px;background:var(--notice-bg);border:1px solid var(--notice-border);border-radius:var(--control);color:var(--notice-ink);font-size:12.5px;margin:0 0 16px}}
.notice.info{{background:var(--info-bg);border-color:var(--info-border);color:var(--info-ink)}}
.auth-links{{display:flex;justify-content:center;margin-top:14px;font-size:12px}}
.auth-link{{color:var(--muted);text-decoration:none;padding:2px 6px;border-radius:6px}}
.auth-link:hover{{color:var(--ink);text-decoration:underline}}
.lang-switch{{display:flex;justify-content:center;align-items:center;gap:6px;margin-top:16px;font-size:11.5px;color:var(--faint)}}
.lang-switch a{{color:var(--muted);text-decoration:none;padding:2px 7px;border-radius:6px}}
.lang-switch a.active{{color:var(--ink);font-weight:620;background:var(--surface-soft)}}
</style></head><body><main><div class="shell">
<div class="brand-wrap"><h1 class="brand">{brand_html}</h1><p class="subtitle">{copy["subtitle"]}</p></div>
<div class="card">{card_html}</div>
<div class="lang-switch" aria-label="{copy["switch_label"]}"><a href="{zh_href}"{zh_cls}>中文</a><span>/</span><a href="{en_href}"{en_cls}>EN</a></div>
</div></main>{script}</body></html>"""
    response = HTMLResponse(body, status_code=status_code)
    response.headers["Cache-Control"] = "no-store"
    effective_nonce = script_nonce or secrets.token_urlsafe(32)
    response.headers["Content-Security-Policy"] = (
        f"default-src 'none'; script-src 'nonce-{effective_nonce}'; style-src 'unsafe-inline'; img-src 'self'; form-action 'self'; "
        "base-uri 'none'; frame-ancestors 'none'"
    )
    # Chrome sends a null Origin for same-origin form posts under no-referrer.
    # Keep same-origin form provenance without sending referrers to other sites.
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.set_cookie(
        FORM_COOKIE_NAME, form_token, max_age=FORM_COOKIE_SECONDS, path="/",
        secure=_secure_cookie(request), httponly=True, samesite="lax",
    )
    return response


def _form_token_for(request: Request) -> str:
    existing_form_token = request.cookies.get(FORM_COOKIE_NAME, "")
    return (
        existing_form_token
        if _FORM_TOKEN_RE.fullmatch(existing_form_token)
        else secrets.token_urlsafe(32)
    )


def _login_page(
    request: Request,
    message: str = "",
    *,
    register: bool = False,
    app_login: bool = False,
    next_target: str | None = None,
    status_code: int = 200,
    info_notice: bool = False,
) -> HTMLResponse:
    lang = _request_lang(request)
    copy = _AUTH_COPY[lang]
    form_token = _form_token_for(request)
    script_nonce = secrets.token_urlsafe(32)
    notice_cls = "notice info" if info_notice else "notice"
    notice = f'<p class="{notice_cls}" role="alert">{html.escape(message)}</p>' if message else ""
    open_reg = auth.open_registration_enabled()
    target = next_target if next_target is not None else ("/app/" if app_login else None)
    return_field = f'<input type="hidden" name="next" value="{html.escape(target, quote=True)}">' if target else ""
    encoded_target = quote(target, safe="/") if target else ""
    login_href = f"/_goalcal/login?next={encoded_target}" if target else "/"
    register_href = f"/_goalcal/register?next={encoded_target}" if target else "/_goalcal/register"
    forgot_href = f"/_goalcal/forgot-password?next={encoded_target}" if target else "/_goalcal/forgot-password"
    if register:
        extra = (
            f'<label>{copy["email"]}<input name="email" type="email" autocomplete="email" required></label>'
            if open_reg
            else f'<label>{copy["invitation"]}<input name="invitation" required></label>'
        )
        fields = f"""<label>{copy["username"]}<input name="username" autocomplete="username" required></label>
{extra}
<label>{copy["password_new"]}<input name="password" type="password" autocomplete="new-password" required></label>
<label>{copy["timezone"]}<select name="tz" required>{_TZ_OPTIONS_HTML}</select></label>"""
        action, button = "/_goalcal/register", copy["btn_register"]
        login_current, register_current = "", ' aria-current="page"'
        script = _DETECT_TZ_SCRIPT.format(nonce=script_nonce)
        footer_html = ""
    else:
        user_label = copy["username_or_email"] if open_reg else copy["username"]
        fields = f"""<label>{user_label}<input name="username" autocomplete="username" required></label>
<label>{copy["password"]}<input name="password" type="password" autocomplete="current-password" required></label>"""
        action, button = "/_goalcal/login", copy["btn_login"]
        login_current, register_current = ' aria-current="page"', ""
        script = ""
        footer_html = f'<div class="auth-links"><a class="auth-link" href="{forgot_href}">{copy["forgot_link"]}</a></div>'
    current_page = register_href if register else login_href
    card_html = (
        f'<nav aria-label="{copy["nav_label"]}"><a href="{login_href}"{login_current}>{copy["tab_login"]}</a>'
        f'<a href="{register_href}"{register_current}>{copy["tab_register"]}</a></nav>'
        f'{notice}<form method="post" action="{action}"><input type="hidden" name="csrf" value="{form_token}">'
        f'{return_field}{fields}<button type="submit">{button}</button></form>{footer_html}'
    )
    return _auth_shell_response(
        request,
        lang=lang,
        card_html=card_html,
        current_page=current_page,
        form_token=form_token,
        script=script,
        script_nonce=script_nonce if script else "",
        status_code=status_code,
    )


def _forgot_password_page(
    request: Request,
    message: str = "",
    *,
    info_notice: bool = False,
    smtp_configured: bool = True,
    email_value: str = "",
    next_target: str | None = None,
    status_code: int = 200,
) -> HTMLResponse:
    lang = _request_lang(request)
    copy = _AUTH_COPY[lang]
    form_token = _form_token_for(request)
    encoded_target = quote(next_target, safe="/") if next_target else ""
    current_page = f"/_goalcal/forgot-password?next={encoded_target}" if next_target else "/_goalcal/forgot-password"
    login_href = f"/_goalcal/login?next={encoded_target}" if next_target else "/_goalcal/login"
    return_field = f'<input type="hidden" name="next" value="{html.escape(next_target, quote=True)}">' if next_target else ""
    notice_html = ""
    if message:
        cls = "notice info" if info_notice else "notice"
        notice_html = f'<p class="{cls}" role="alert">{html.escape(message)}</p>'
    elif not smtp_configured:
        notice_html = f'<p class="notice" role="alert">{html.escape(copy["forgot_smtp_missing"])}</p>'
    form_html = (
        f'<form method="post" action="/_goalcal/forgot-password">'
        f'<input type="hidden" name="csrf" value="{form_token}">{return_field}'
        f'<label>{copy["email"]}<input name="email" type="email" autocomplete="email" '
        f'value="{html.escape(email_value, quote=True)}" required></label>'
        f'<button type="submit">{copy["forgot_btn"]}</button></form>'
        if smtp_configured
        else ""
    )
    card_html = (
        f'<h2 class="card-title">{copy["forgot_title"]}</h2>'
        f'<p class="card-desc">{copy["forgot_desc"]}</p>'
        f'{notice_html}{form_html}'
        f'<div class="auth-links"><a class="auth-link" href="{login_href}">{copy["back_to_login"]}</a></div>'
    )
    return _auth_shell_response(
        request,
        lang=lang,
        card_html=card_html,
        current_page=current_page,
        form_token=form_token,
        status_code=status_code,
    )


def _reset_password_page(
    request: Request,
    message: str = "",
    *,
    token: str = "",
    token_valid: bool = True,
    next_target: str | None = None,
    status_code: int = 200,
) -> HTMLResponse:
    lang = _request_lang(request)
    copy = _AUTH_COPY[lang]
    form_token = _form_token_for(request)
    encoded_target = quote(next_target, safe="/") if next_target else ""
    encoded_token = quote(token, safe="") if token else ""
    current_page = "/_goalcal/reset-password"
    if encoded_token:
        current_page += f"?token={encoded_token}" + (f"&next={encoded_target}" if encoded_target else "")
    elif encoded_target:
        current_page += f"?next={encoded_target}"
    login_href = f"/_goalcal/login?next={encoded_target}" if next_target else "/_goalcal/login"
    forgot_href = f"/_goalcal/forgot-password?next={encoded_target}" if next_target else "/_goalcal/forgot-password"
    return_field = f'<input type="hidden" name="next" value="{html.escape(next_target, quote=True)}">' if next_target else ""

    if token_valid:
        notice_html = f'<p class="notice" role="alert">{html.escape(message)}</p>' if message else ""
        body_html = (
            f'<p class="card-desc">{copy["reset_desc"]}</p>{notice_html}'
            f'<form method="post" action="/_goalcal/reset-password">'
            f'<input type="hidden" name="csrf" value="{form_token}">{return_field}'
            f'<input type="hidden" name="token" value="{html.escape(token, quote=True)}">'
            f'<label>{copy["reset_new_pw"]}<input name="password" type="password" autocomplete="new-password" minlength="{auth.MIN_PASSWORD_LEN}" required></label>'
            f'<label>{copy["reset_confirm_pw"]}<input name="confirm_password" type="password" autocomplete="new-password" minlength="{auth.MIN_PASSWORD_LEN}" required></label>'
            f'<button type="submit">{copy["reset_btn"]}</button></form>'
        )
    else:
        err = message or copy["reset_invalid"]
        body_html = (
            f'<p class="notice" role="alert">{html.escape(err)}</p>'
            f'<a class="btn-secondary" href="{forgot_href}">{copy["reset_request_again"]}</a>'
        )
    card_html = (
        f'<h2 class="card-title">{copy["reset_title"]}</h2>'
        f'{body_html}'
        f'<div class="auth-links"><a class="auth-link" href="{login_href}">{copy["back_to_login"]}</a></div>'
    )
    return _auth_shell_response(
        request,
        lang=lang,
        card_html=card_html,
        current_page=current_page,
        form_token=form_token,
        status_code=status_code,
    )
