"""Desktop-only AI settings actions. Never persist the request or return API keys."""
from ..crypto import CredentialError
from .. import desktop_account
from ..desktop_model import (
    DesktopModel, complete_model_setup, normalize_base_url, read_model, remove_model, save_model,
    validated_api_key,
)
from ..i18n import pick
from ..llm.client import LLMClient
from ..telemetry import operation
from .core import ApiError


def model_action(action, body, lang):
    try:
        if action in {"desktop_model_save", "desktop_model_setup"}:
            try:
                base_url = normalize_base_url(body["base_url"].strip())
            except ValueError:
                raise ApiError("invalid_api_url", pick(
                    lang, "请输入有效的 HTTPS API 地址。本机模型可以使用 HTTP。",
                    "Enter a valid HTTPS API URL. Local models can use HTTP.",
                ), 422) from None
            model = body["model"].strip()
            if not model or any(char.isspace() or ord(char) < 32 for char in model):
                raise ApiError("invalid_model", pick(lang, "请输入有效的模型名称。", "Enter a valid model name."), 422)
            try:
                api_key = body.get("api_key")
                if action == "desktop_model_setup":
                    _test_connection(lang, DesktopModel(base_url, model, validated_api_key(api_key)))
                return save_model(base_url, model, api_key).public()
            except ApiError:
                raise
            except CredentialError:
                raise
            except ValueError:
                raise ApiError("invalid_key", pick(
                    lang, "请填写有效的 API Key。首次配置或更换 API 地址时需要输入。",
                    "Enter a valid API key when setting up or changing the API URL.",
                ), 422) from None
        if action == "desktop_model_remove":
            return remove_model().public()
        if action == "desktop_model_test":
            return _test_connection(lang)
        if action == "desktop_model_skip_setup":
            complete_model_setup()
            return {"ok": True}
        return read_model().public()
    except (OSError, CredentialError):
        raise ApiError("model_storage_error", pick(
            lang, "无法访问本机 AI 配置。", "Unable to access the AI settings on this Mac.",
        ), 500) from None


def _test_connection(lang, config=None):
    config = config or read_model()
    client = LLMClient(api_key=config.api_key, base_url=config.base_url, model=config.model, timeout=12)
    if not client.ready:
        raise ApiError("model_unconfigured", pick(lang, "请先保存 AI 配置。", "Save the AI settings first."), 422)
    try:
        with operation("desktop_model_test", None):
            result = client.complete_json(
                'Return a JSON object with the field "ok" set to true.',
                'Return {"ok":true}.',
            )
            if not isinstance(result, dict) or result.get("ok") is not True:
                raise ValueError("Unexpected test response")
    except Exception:
        # Provider exceptions may contain headers, credentials, or an arbitrary response body.
        raise ApiError("model_connection_failed", pick(
            lang, "连接失败。请检查 API 地址、Key、模型名称和服务商的 JSON 模式支持。",
            "Connection failed. Check the API URL, key, model name, and provider support for JSON mode.",
        ), 422) from None
    return {"ok": True}


def account_action(action, body, lang):
    from .auth_pages import localize_auth_error

    try:
        if action == "desktop_account_send_code":
            return desktop_account.send_code(body["email"].strip())
        if action == "desktop_account_login":
            return desktop_account.verify_code(
                body["email"].strip(),
                body["code"].strip(),
                tz=(body.get("tz") or "Asia/Shanghai").strip(),
            )
        if action == "desktop_account_logout":
            return desktop_account.sign_out()
        if action == "desktop_account_mode":
            return desktop_account.set_mode(body["mode"])
        return desktop_account.status()
    except desktop_account.HostedError as exc:
        if exc.detail and exc.code in {"invalid_email", "rate_limited", "code_rejected"}:
            raise ApiError(exc.code, localize_auth_error(exc.detail, lang), 422) from None
        messages = {
            "code_rejected": ("验证码错误或已过期，请重新获取。", "Verification code is invalid or expired. Please request a new one."),
            "invalid_email": ("请输入有效的邮箱地址。", "Please enter a valid email address."),
            "rate_limited": ("请求过于频繁，请稍后再试。", "Too many requests. Please try again later."),
            "send_failed": ("验证码邮件发送失败，请稍后重试。", "Unable to send verification email right now. Please try again later."),
            "smtp_missing": ("服务端尚未配置邮件发送，请联系管理员。", "Outbound email is not configured on the server."),
            "session_expired": ("请重新登录 GoalCal。", "Sign in to GoalCal again."),
            "personal_key_required": ("请先保存自己的 API Key。", "Save your own API key first."),
        }
        zh, en = messages.get(exc.code, (
            "暂时无法连接 GoalCal 服务器。你仍可以配置自己的 API Key。",
            "GoalCal’s server is unavailable. You can still set up your own API key.",
        ))
        raise ApiError(exc.code, pick(lang, zh, en), 422) from None
    except (OSError, CredentialError):
        raise ApiError("account_storage_error", pick(
            lang, "无法访问本机账户配置。", "Unable to access the account settings on this Mac.",
        ), 500) from None
