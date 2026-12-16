"""Shared email OTP dispatch with local-dev fallback and Feishu outage alerting."""
from __future__ import annotations

import logging

from .. import alerts, auth, mailer
from ..config import settings
from .auth_pages import build_login_code_email

_LOG = logging.getLogger("goalcal.audit")


class OtpDeliveryError(RuntimeError):
    def __init__(self, code: str, status: int):
        super().__init__(code)
        self.code = code
        self.status = status


def client_ip_from_request(request) -> str:
    host = request.client.host if getattr(request, "client", None) else ""
    if host in {"127.0.0.1", "::1", ""}:
        fwd = (request.headers.get("x-forwarded-for") or "").split(",", 1)[0].strip()
        if fwd:
            return fwd
    return host or "unknown"


def issue_and_send_login_code(
    email: str,
    *,
    client_ip: str = "unknown",
    lang: str = "zh",
    channel: str = "web",
) -> tuple[str, int, bool]:
    """Request a 6-digit OTP and send it via SMTP; returns (norm_email, expires_in, dev_mode)."""
    try:
        norm_email, code, ttl = auth.request_login_code(email, client_ip=client_ip)
    except auth.OtpRateLimitError as exc:
        if exc.global_limit:
            alerts.notify(
                "登录验证码触发每日全局限流",
                f"渠道 `{channel}` 触发了每日验证码发送上限（`{auth.otp_daily_limit()}` 封/天），请关注是否存在异常刷码或 Resend 额度风险。",
                level="warn",
                category="auth_otp",
                dedupe_key="otp_global_daily_limit",
            )
        raise

    caps = mailer.smtp_capabilities()
    if not caps.get("configured"):
        if not settings.production:
            _LOG.warning("dev_login_code channel=%s email=%s code=%s", channel, norm_email, code)
            return norm_email, ttl, True
        auth.clear_login_code(norm_email)
        alerts.notify(
            "生产环境未配置邮件发信（SMTP）",
            f"用户通过 `{channel}` 请求登录验证码，但服务端未配置 SMTP，无法发信。",
            level="error",
            category="auth_otp",
            dedupe_key="otp_smtp_missing",
        )
        raise OtpDeliveryError("smtp_missing", 503)

    subject, text_body, html_body = build_login_code_email(code, lang=lang)
    try:
        mailer.send_email(
            to_address=norm_email,
            subject=subject,
            text_body=text_body,
            html_body=html_body,
        )
    except Exception as exc:
        auth.clear_login_code(norm_email)
        _LOG.warning("login_code_email_failed channel=%s error_type=%s", channel, type(exc).__name__)
        alerts.notify_exception(
            category="auth_otp",
            title="登录验证码邮件发送失败",
            exc=exc,
            context={"渠道": channel, "发件服务": caps.get("from_address") or "smtp"},
            level="error",
            dedupe_key=f"otp_send_failed:{type(exc).__name__}",
        )
        raise OtpDeliveryError("send_failed", 502) from None
    return norm_email, ttl, False
