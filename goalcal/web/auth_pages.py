"""Server-rendered HTML email OTP authentication page and email template."""

from __future__ import annotations

import html
import json
import re
import secrets
from urllib.parse import quote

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
_COOLDOWN_RE = re.compile(r"^发送太频繁，请 (\d+) 秒后重试$")


def english_auth_error(message: str) -> str:
    m = _COOLDOWN_RE.match(message)
    if m:
        return f"Too many requests. Please try again in {m.group(1)} seconds."
    return {
        "邮箱格式无效": "Please enter a valid email address.",
        "请填写有效的邮箱地址": "Please enter a valid email address.",
        "邮箱或 6 位验证码格式不正确": "Please enter a valid email and 6-digit verification code.",
        "请先获取验证码": "Please request a verification code first.",
        "验证码已过期，请重新获取": "Verification code expired. Please request a new one.",
        "错误次数过多，请重新获取验证码": "Too many incorrect attempts. Please request a new code.",
        "验证码不正确": "Incorrect verification code.",
        "该账号已被停用，请联系管理员": "This account has been disabled. Please contact the administrator.",
        "该邮箱获取验证码过于频繁，请稍后再试": "Too many codes requested for this email. Please try again later.",
        "请求过于频繁，请稍后再试": "Too many requests. Please try again later.",
        "今日验证码发送额度已达上限，请稍后再试": "Daily verification email limit reached. Please try again later.",
        "无效的时区": "Invalid time zone.",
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
        "card_title": "邮箱验证码登录",
        "card_desc": "输入邮箱获取 6 位验证码，新邮箱将自动创建账号，无需密码。",
        "email": "邮箱",
        "email_placeholder": "you@example.com",
        "code": "6 位验证码",
        "code_placeholder": "输入 6 位数字验证码",
        "btn_send": "发送验证码",
        "btn_sending": "发送中…",
        "btn_resend_tpl": "{s}s 后重发",
        "btn_continue": "继续",
        "code_sent": "验证码已发送，请查收邮箱（10 分钟内有效，如未收到请检查垃圾邮件箱）。",
        "code_sent_dev": "本地开发模式未配置 SMTP，验证码已打印到服务端终端日志。",
        "enter_email_first": "请先输入有效的邮箱地址。",
        "send_failed": "验证码发送暂时失败，请稍后重试。",
        "smtp_missing": "服务端尚未配置邮件发送，请联系管理员。",
        "form_expired": "表单会话已过期，请再试一次。",
        "switch_label": "语言",
    },
    "en": {
        "html_lang": "en",
        "subtitle": "Plans that adapt to the rhythm of your life",
        "card_title": "Sign in with email",
        "card_desc": "Enter your email for a 6-digit verification code. New emails create an account automatically — no password needed.",
        "email": "Email",
        "email_placeholder": "you@example.com",
        "code": "6-digit code",
        "code_placeholder": "Enter 6-digit code",
        "btn_send": "Send code",
        "btn_sending": "Sending…",
        "btn_resend_tpl": "Resend ({s}s)",
        "btn_continue": "Continue",
        "code_sent": "Verification code sent. Check your inbox and spam folder (valid for 10 minutes).",
        "code_sent_dev": "Local dev mode without SMTP: the verification code was printed to the server console.",
        "enter_email_first": "Please enter a valid email address first.",
        "send_failed": "Unable to send verification email right now. Please try again later.",
        "smtp_missing": "Outbound email is not configured on this server yet. Please contact the administrator.",
        "form_expired": "Form session expired. Please try again.",
        "switch_label": "Language",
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

_OTP_SCRIPT_TEMPLATE = """<script nonce="{nonce}">
(function() {{
  var cfg = {cfg_json};
  var tzInput = document.querySelector('input[name="tz"]');
  try {{
    var detected = Intl.DateTimeFormat().resolvedOptions().timeZone;
    if (detected && tzInput) tzInput.value = detected;
  }} catch (e) {{}}

  var emailInput = document.getElementById('otp-email');
  var codeInput = document.getElementById('otp-code');
  var sendBtn = document.getElementById('otp-send-btn');
  var statusBox = document.getElementById('otp-status');
  var csrfInput = document.querySelector('input[name="csrf"]');
  var timer = null;

  function showStatus(msg, isInfo) {{
    if (!statusBox) return;
    statusBox.textContent = msg;
    statusBox.className = isInfo ? 'notice info' : 'notice';
    statusBox.hidden = !msg;
  }}

  function startCooldown(seconds) {{
    if (!sendBtn) return;
    var left = seconds;
    sendBtn.disabled = true;
    sendBtn.textContent = cfg.resendTpl.replace('{{s}}', String(left));
    if (timer) clearInterval(timer);
    timer = setInterval(function() {{
      left -= 1;
      if (left <= 0) {{
        clearInterval(timer);
        timer = null;
        sendBtn.disabled = false;
        sendBtn.textContent = cfg.btnSend;
      }} else {{
        sendBtn.textContent = cfg.resendTpl.replace('{{s}}', String(left));
      }}
    }}, 1000);
  }}

  if (sendBtn && emailInput) {{
    sendBtn.addEventListener('click', function() {{
      var email = (emailInput.value || '').trim();
      if (!email || !emailInput.checkValidity()) {{
        showStatus(cfg.enterEmailFirst, false);
        emailInput.focus();
        return;
      }}
      sendBtn.disabled = true;
      sendBtn.textContent = cfg.btnSending;
      showStatus('', true);
      fetch('/_goalcal/login-code/send', {{
        method: 'POST',
        credentials: 'same-origin',
        headers: {{ 'Content-Type': 'application/json', 'Accept': 'application/json' }},
        body: JSON.stringify({{ email: email, csrf: csrfInput ? csrfInput.value : '' }})
      }})
        .then(function(res) {{
          return res.json().catch(function() {{ return {{}}; }}).then(function(data) {{
            return {{ ok: res.ok, data: data }};
          }});
        }})
        .then(function(result) {{
          if (!result.ok) {{
            showStatus((result.data && result.data.error) || cfg.sendFailed, false);
            sendBtn.disabled = false;
            sendBtn.textContent = cfg.btnSend;
            return;
          }}
          var msg = (result.data && result.data.dev_mode) ? cfg.codeSentDev : cfg.codeSent;
          showStatus(msg, true);
          startCooldown((result.data && result.data.cooldown) || 60);
          if (codeInput) codeInput.focus();
        }})
        .catch(function() {{
          showStatus(cfg.sendFailed, false);
          sendBtn.disabled = false;
          sendBtn.textContent = cfg.btnSend;
        }});
    }});
  }}
}})();
</script>"""


def build_login_code_email(code: str, *, lang: str = "zh") -> tuple[str, str, str]:
    """Build bilingual 6-digit login OTP email subject, text, and HTML."""
    safe_code = html.escape(code)
    subject = f"GoalCal 登录验证码：{code}" if lang == "zh" else f"GoalCal verification code: {code}"
    text_body = (
        f"你的 GoalCal 6 位登录验证码为：{code}（10 分钟内有效）。\n"
        "如非本人操作，请忽略此邮件。\n\n"
        "—\n"
        f"Your 6-digit GoalCal verification code is: {code} (valid for 10 minutes).\n"
        "If you did not request this, you can safely ignore this email."
    )
    html_body = (
        '<!doctype html><html><body style="margin:0;padding:24px;background:#fafaf8;color:#1d1d1f;'
        'font-family:-apple-system,BlinkMacSystemFont,\'SF Pro Display\',\'PingFang SC\',Arial,sans-serif;">'
        '<div style="max-width:480px;margin:0 auto;background:#fffefd;border:1px solid rgba(29,29,31,0.1);'
        'border-radius:13px;padding:24px;">'
        '<div style="font-size:16px;font-weight:700;margin-bottom:12px;">GoalCal</div>'
        '<p style="font-size:14px;line-height:1.6;margin:0 0 12px;color:#4a4a4f;">'
        '你的 6 位登录验证码如下（<strong>10 分钟</strong>内有效）：</p>'
        f'<div style="font-size:30px;font-weight:700;letter-spacing:8px;padding:14px 18px;'
        f'background:#f4f4f1;border-radius:10px;text-align:center;margin:16px 0;color:#1d1d1f;'
        f'font-family:ui-monospace,SFMono-Regular,Menlo,monospace;">{safe_code}</div>'
        '<p style="font-size:12px;line-height:1.5;color:#6e6e73;margin:0;">'
        '如非本人操作，请直接忽略此邮件。<br>'
        'Your 6-digit GoalCal verification code is valid for 10 minutes. Ignore this email if you did not request it.</p>'
        '</div></body></html>'
    )
    return subject, text_body, html_body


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
:root{{color-scheme:light;--bg:#fafaf8;--surface:#fffefd;--surface-soft:#f4f4f1;--ink:#1d1d1f;--muted:#6e6e73;--faint:#a1a1a6;--line:rgba(29,29,31,0.08);--line-strong:rgba(29,29,31,0.16);--accent:#303638;--accent-hover:#23282a;--accent-ink:#fff;--blue:#6b7f89;--notice-bg:#fdf3e7;--notice-border:rgba(180,120,40,0.2);--notice-ink:#5c3d15;--info-bg:#f2f5f7;--info-border:rgba(107,127,137,0.24);--info-ink:#32444d;--radius:13px;--control:9px;--shadow:0 1px 2px rgba(20,22,24,0.02),0 8px 24px rgba(20,22,24,0.025)}}
:root[data-theme="dark"]{{color-scheme:dark;--bg:#131415;--surface:#1b1c1e;--surface-soft:#242629;--ink:#f0f0ee;--muted:#a2a3a8;--faint:#73757a;--line:rgba(255,255,255,0.09);--line-strong:rgba(255,255,255,0.18);--accent:#e5e7e6;--accent-hover:#d4d7d6;--accent-ink:#161819;--blue:#8aa2ad;--notice-bg:rgba(218,162,86,0.12);--notice-border:rgba(218,162,86,0.28);--notice-ink:#f2cd98;--info-bg:rgba(138,162,173,0.12);--info-border:rgba(138,162,173,0.28);--info-ink:#d0dce2;--shadow:0 1px 2px rgba(0,0,0,0.28),0 8px 24px rgba(0,0,0,0.34)}}
@media (prefers-color-scheme:dark){{:root:not([data-theme="light"]){{color-scheme:dark;--bg:#131415;--surface:#1b1c1e;--surface-soft:#242629;--ink:#f0f0ee;--muted:#a2a3a8;--faint:#73757a;--line:rgba(255,255,255,0.09);--line-strong:rgba(255,255,255,0.18);--accent:#e5e7e6;--accent-hover:#d4d7d6;--accent-ink:#161819;--blue:#8aa2ad;--notice-bg:rgba(218,162,86,0.12);--notice-border:rgba(218,162,86,0.28);--notice-ink:#f2cd98;--info-bg:rgba(138,162,173,0.12);--info-border:rgba(138,162,173,0.28);--info-ink:#d0dce2;--shadow:0 1px 2px rgba(0,0,0,0.28),0 8px 24px rgba(0,0,0,0.34)}}}}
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
.card-title{{margin:0 0 6px;font-size:16px;font-weight:660;color:var(--ink)}}
.card-desc{{margin:0 0 18px;font-size:12.5px;line-height:1.55;color:var(--muted)}}
label{{display:block;margin:0 0 15px;font-size:12px;font-weight:600;color:var(--ink)}}
input{{display:block;width:100%;min-height:40px;margin-top:6px;padding:8px 12px;border:1px solid var(--line-strong);border-radius:var(--control);background:var(--surface);font:400 14px/1.4 inherit;color:var(--ink)}}
input:focus,button:focus-visible,.lang-switch a:focus-visible{{outline:2px solid var(--blue);outline-offset:2px}}
.email-row{{display:flex;gap:8px;align-items:stretch;margin-top:6px}}
.email-row input{{margin-top:0;flex:1 1 auto;min-width:0}}
.btn-code{{flex:0 0 auto;width:auto;min-width:102px;height:40px;margin-top:0;padding:0 12px;border:1px solid var(--line-strong);border-radius:var(--control);background:var(--surface-soft);color:var(--ink);font:600 12.5px/1 inherit;cursor:pointer;white-space:nowrap;transition:background-color .15s,opacity .15s}}
.btn-code:hover:not(:disabled){{background:var(--line)}}
.btn-code:disabled{{opacity:.55;cursor:not-allowed}}
button[type="submit"]{{display:inline-flex;align-items:center;justify-content:center;width:100%;height:40px;margin-top:6px;padding:0 16px;border:1px solid var(--accent);border-radius:var(--control);background:var(--accent);color:var(--accent-ink);font:600 13px/1 inherit;cursor:pointer;transition:background-color .15s}}
button[type="submit"]:hover{{background:var(--accent-hover)}}
.notice{{padding:10px 12px;background:var(--notice-bg);border:1px solid var(--notice-border);border-radius:var(--control);color:var(--notice-ink);font-size:12.5px;margin:0 0 16px}}
.notice.info{{background:var(--info-bg);border-color:var(--info-border);color:var(--info-ink)}}
.notice[hidden]{{display:none}}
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
        f"default-src 'none'; script-src 'nonce-{effective_nonce}'; connect-src 'self'; "
        "style-src 'unsafe-inline'; img-src 'self'; form-action 'self'; "
        "base-uri 'none'; frame-ancestors 'none'"
    )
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
    email_value: str = "",
    app_login: bool = False,
    next_target: str | None = None,
    status_code: int = 200,
    info_notice: bool = False,
) -> HTMLResponse:
    lang = _request_lang(request)
    copy = _AUTH_COPY[lang]
    form_token = _form_token_for(request)
    script_nonce = secrets.token_urlsafe(32)
    target = next_target if next_target is not None else ("/app/" if app_login else None)
    return_field = f'<input type="hidden" name="next" value="{html.escape(target, quote=True)}">' if target else ""
    encoded_target = quote(target, safe="/") if target else ""
    current_page = f"/_goalcal/login?next={encoded_target}" if target else "/_goalcal/login"

    notice_cls = "notice info" if info_notice else "notice"
    hidden_attr = "" if message else " hidden"
    notice_html = f'<p id="otp-status" class="{notice_cls}" role="alert"{hidden_attr}>{html.escape(message)}</p>'

    cfg_json = json.dumps(
        {
            "btnSend": copy["btn_send"],
            "btnSending": copy["btn_sending"],
            "resendTpl": copy["btn_resend_tpl"],
            "codeSent": copy["code_sent"],
            "codeSentDev": copy["code_sent_dev"],
            "enterEmailFirst": copy["enter_email_first"],
            "sendFailed": copy["send_failed"],
        },
        ensure_ascii=False,
    ).replace("</", "<\\/")
    script = _OTP_SCRIPT_TEMPLATE.format(nonce=script_nonce, cfg_json=cfg_json)

    escaped_email = html.escape(email_value, quote=True)
    card_html = (
        f'<h2 class="card-title">{copy["card_title"]}</h2>'
        f'<p class="card-desc">{copy["card_desc"]}</p>'
        f'{notice_html}'
        f'<form method="post" action="/_goalcal/login">'
        f'<input type="hidden" name="csrf" value="{form_token}">'
        f'<input type="hidden" name="tz" value="Asia/Shanghai">'
        f'{return_field}'
        f'<label for="otp-email">{copy["email"]}'
        f'<div class="email-row">'
        f'<input id="otp-email" name="email" type="email" autocomplete="email" '
        f'placeholder="{copy["email_placeholder"]}" value="{escaped_email}" required>'
        f'<button id="otp-send-btn" type="button" class="btn-code">{copy["btn_send"]}</button>'
        f'</div></label>'
        f'<label for="otp-code">{copy["code"]}'
        f'<input id="otp-code" name="code" type="text" inputmode="numeric" '
        f'autocomplete="one-time-code" maxlength="6" pattern="[0-9]{{6}}" '
        f'placeholder="{copy["code_placeholder"]}" required></label>'
        f'<button type="submit">{copy["btn_continue"]}</button>'
        f'</form>'
    )
    return _auth_shell_response(
        request,
        lang=lang,
        card_html=card_html,
        current_page=current_page,
        form_token=form_token,
        script=script,
        script_nonce=script_nonce,
        status_code=status_code,
    )
