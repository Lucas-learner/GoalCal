"""HTTPS account and bounded AI endpoints for the GoalCal desktop application."""
import json
import os
import re

from pydantic import Field, ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request

from .. import alerts, auth
from ..config import settings
from ..llm.client import LLMClient, LLMOutputTruncated
from ..quota import desktop_quota
from .admin_auth import can_manage
from .http import error, response, scoped
from .otp_delivery import OtpDeliveryError, client_ip_from_request, issue_and_send_login_code
from .schemas import DesktopSendCode, DesktopVerifyCode, Input


class Completion(Input):
    system: str = Field(min_length=1, max_length=32000)
    user: str = Field(min_length=1, max_length=48000)
    temperature: float = Field(default=0.0, ge=0, le=2)
    json_mode: bool = False
    max_tokens: int = Field(default=2048, ge=1, le=4096)


_TOKEN = re.compile(r"Bearer ([A-Za-z0-9_-]{43})")


def _enabled():
    return settings.llm_ready and os.environ.get("GOALCAL_DESKTOP_AI_ENABLED") == "1"


def _quota_error(profile=None):
    return response({
        **(profile or {}),
        "error": {"code": "quota_exhausted", "message": "Hosted AI daily limit reached"},
    }, status=429)


async def _account_profile(principal):
    profile = {"email": principal.email}
    if await run_in_threadpool(can_manage, principal.user_id):
        profile["can_manage"] = True
    return profile


async def _input(request, schema, limit):
    if request.headers.get("content-type", "").split(";", 1)[0] != "application/json":
        raise ValueError("Expected JSON body")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > limit:
            raise ValueError("Request too large")
        body.extend(chunk)
    return schema.model_validate(json.loads(body))


async def endpoint(request: Request):
    if not settings.production or settings.desktop:
        return error("not_found", "Not found", 404)
    if request.url.scheme != "https":
        return error("https_required", "HTTPS required", 403)
    if request.headers.get("origin"):
        return error("desktop_client_required", "Use the desktop app", 403)

    action = request.path_params["action"]
    try:
        if action == "send-code" and request.method == "POST":
            fields = await _input(request, DesktopSendCode, 4096)
            client_ip = client_ip_from_request(request)
            try:
                norm_email, ttl, dev_mode = await run_in_threadpool(
                    issue_and_send_login_code,
                    fields.email,
                    client_ip=client_ip,
                    lang="zh",
                    channel="desktop",
                )
            except auth.OtpRateLimitError as exc:
                return error("rate_limited", str(exc), 429)
            except auth.AuthError as exc:
                return error("invalid_email", str(exc), 400)
            except OtpDeliveryError as exc:
                return error(exc.code, "Unable to send verification email", exc.status)
            return response({
                "ok": True,
                "email": norm_email,
                "expires_in": ttl,
                "cooldown": auth.OTP_COOLDOWN_SECONDS,
                "dev_mode": dev_mode,
            })

        if action == "verify-code" and request.method == "POST":
            fields = await _input(request, DesktopVerifyCode, 4096)
            token, principal, _created = await run_in_threadpool(
                auth.verify_login_code,
                fields.email,
                fields.code,
                tz=fields.tz or "Asia/Shanghai",
                desktop=True,
            )
            result = {"token": token, "username": principal.username, "available": _enabled(),
                      **(await _account_profile(principal))}
            return response(result)

        match = _TOKEN.fullmatch(request.headers.get("authorization", ""))
        if not match:
            raise auth.AuthError("Invalid desktop session")
        token = auth.desktop_session_token(match[1])
        principal, expires = await run_in_threadpool(auth.authenticate_session, token)
        if action == "status" and request.method == "GET":
            await run_in_threadpool(auth.renew_session_if_needed, token, expires=expires)
            available = _enabled()
            profile = await _account_profile(principal)
            if available and not await run_in_threadpool(desktop_quota, principal.user_id):
                return _quota_error({"available": False, **profile})
            return response({"available": available, **profile})
        if action == "logout" and request.method == "POST":
            await run_in_threadpool(auth.logout, token)
            return response({"ok": True})
        if action == "complete" and request.method == "POST":
            if not _enabled():
                return error("ai_unavailable", "Hosted AI is unavailable", 503)
            fields = await _input(request, Completion, 192 * 1024)
            if not await run_in_threadpool(desktop_quota, principal.user_id, reserve=True):
                return _quota_error()
            try:
                content = await run_in_threadpool(_complete, token, principal, fields)
            except LLMOutputTruncated:
                return error("output_truncated", "Model output was truncated", 422)
            except auth.AuthError:
                raise
            except Exception as exc:
                alerts.notify_exception(
                    category="hosted_ai",
                    title="桌面端托管 AI 调用失败",
                    exc=exc,
                    context={"user_id": principal.user_id},
                    level="warn",
                    dedupe_key=f"hosted_ai:{type(exc).__name__}",
                )
                return error("provider_unavailable", "Hosted AI provider is unavailable", 503)
            return response({"content": content})
    except auth.AuthError as exc:
        if action == "verify-code":
            return error("code_rejected", str(exc), 401)
        return error("session_expired", "Desktop session expired", 401)
    except (ValueError, ValidationError):
        return error("invalid_input", "Invalid desktop request", 422)
    return error("not_found", "Not found", 404)


def _complete(token, principal, fields: Completion) -> str:
    # Keep the public desktop API fixed to the server's configured provider and model.
    with scoped(token, principal=principal):
        client = LLMClient(timeout=20, layer="desktop", charge_usage=False)
        return client.complete(
            fields.system, fields.user, fields.temperature,
            as_json=fields.json_mode, max_tokens=fields.max_tokens,
        )
