from __future__ import annotations

import json
import os
import time
from urllib.parse import urlsplit
from .. import telemetry
from typing import Any

from ..config import settings


class LLMUnavailable(RuntimeError):
    pass


class LLMOutputTruncated(ValueError):
    """The provider exhausted the output budget before completing its reply."""


class LLMClient:
    """薄封装：以后换供应商只需要改 base_url/model。

    layer 用于按层（turn/plan/memory）归因遥测；timeout/max_tokens 让
    L1 轮引擎这类延迟敏感调用收紧预算，而不影响其它层的默认行为。
    """

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
        *,
        layer: str | None = None,
        timeout: float = 30,
        max_retries: int = 0,
        max_tokens: int | None = None,
        charge_usage: bool = True,
    ):
        self.managed = None
        if settings.desktop:
            if api_key is None and base_url is None and model is None:
                from ..desktop_account import active_account
                self.managed = active_account()
            if api_key is None or base_url is None or model is None:
                from ..desktop_model import read_model
                config = read_model()
                api_key = config.api_key if api_key is None else api_key
                base_url = config.base_url if base_url is None else base_url
                model = config.model if model is None else model
            self.api_key = api_key
            self.base_url = base_url
            self.model = model
        else:
            self.api_key = api_key or settings.llm_api_key
            self.base_url = base_url or settings.llm_base_url
            self.model = model or settings.llm_model
        self.layer = layer
        self.timeout = timeout
        self.max_retries = max_retries
        self.max_tokens = max_tokens
        self.charge_usage = charge_usage
        self._client = None

    @property
    def ready(self) -> bool:
        return bool(self.api_key or self.managed)

    def _get(self):
        if self._client is None:
            if not self.api_key:
                raise LLMUnavailable("LLM_API_KEY 未配置")
            from openai import DefaultHttpxClient, OpenAI

            # An explicit HTTPS proxy takes precedence over ALL_PROXY. On hosts
            # that expose both (HTTP proxy plus optional SOCKS proxy), letting
            # httpx auto-detect ALL_PROXY can fail before the request starts if
            # the optional socksio package is absent.
            proxy = os.getenv("HTTPS_PROXY") or os.getenv("https_proxy")
            host = urlsplit(self.base_url).hostname
            http_client = None
            if settings.desktop:
                http_client = DefaultHttpxClient(
                    timeout=self.timeout, trust_env=False, follow_redirects=False,
                )
            elif proxy and host not in {"localhost", "127.0.0.1", "::1"}:
                http_client = DefaultHttpxClient(proxy=proxy, timeout=self.timeout)

            self._client = OpenAI(
                api_key=self.api_key, base_url=self.base_url,
                timeout=self.timeout, max_retries=self.max_retries,
                http_client=http_client,
            )
        return self._client

    def _preflight(self):
        """认证、配额与“写事务禁外部请求”保护；返回 (client, user_id)。"""
        from ..tenancy import current_session
        from ..quota import consume
        session = current_session.get()
        if settings.production and session is None:
            raise LLMUnavailable("Authenticated user context required")
        if session is not None:
            # Never wait for an external request while holding a SQLite write
            # lock. Follow-up refinement after a write uses the existing template
            # fallback; read-only planning and parsing can use the provider.
            if session.info.get("wrote"):
                telemetry.emit('llm_skipped', user_id=session.info['principal'].user_id,
                               layer=self.layer, reason='write_transaction')
                raise LLMUnavailable("Template fallback during a write transaction")
            from ..auth import authenticate
            principal = authenticate(session.info['token'])
            if self.charge_usage and not settings.desktop:
                try:
                    consume(principal.user_id)
                except RuntimeError:
                    telemetry.emit('llm_skipped', user_id=principal.user_id, layer=self.layer,
                                   reason='daily_quota')
                    raise LLMUnavailable("Daily quota exhausted") from None
        client = None if self.managed else self._get()
        return client, session.info['principal'].user_id if session is not None else None

    def complete(self, system: str, user: str, temperature: float, as_json: bool,
                  max_tokens: int | None = None):
        if not self.ready:
            raise LLMUnavailable("LLM_API_KEY 未配置")
        client, user_id = self._preflight()
        started = time.perf_counter()
        kwargs = {"response_format": {"type": "json_object"}} if as_json else {}
        tokens = max_tokens or self.max_tokens
        if tokens is not None:
            kwargs["max_tokens"] = tokens
        try:
            content = self._request_completion(client, system, user, temperature, as_json, tokens, kwargs)
        except Exception as exc:
            telemetry.emit('llm_failed', user_id=user_id, model=self.model, layer=self.layer,
                           duration_ms=round((time.perf_counter()-started)*1000, 1),
                           error_type=type(exc).__name__)
            if not settings.desktop and not isinstance(exc, (LLMUnavailable, LLMOutputTruncated)):
                from .. import alerts
                alerts.notify_exception(
                    category="llm",
                    title="AI 模型调用失败",
                    exc=exc,
                    context={"模型": self.model, "层": self.layer or "default"},
                    level="warn",
                    dedupe_key=f"llm:{self.layer or 'default'}:{type(exc).__name__}",
                )
            raise
        telemetry.emit('llm_completed', user_id=user_id, model=self.model, layer=self.layer,
                       duration_ms=round((time.perf_counter()-started)*1000, 1))
        return content

    def _request_completion(self, client, system, user, temperature, as_json, tokens, kwargs):
        if self.managed:
            from ..desktop_account import HostedError, complete

            try:
                return complete(
                    self.managed, system=system, user=user, temperature=temperature,
                    json_mode=as_json, max_tokens=tokens, timeout=self.timeout,
                )
            except HostedError as exc:
                if exc.code == "output_truncated":
                    raise LLMOutputTruncated("Model output was truncated") from None
                if not self.api_key:
                    raise LLMUnavailable("GoalCal hosted AI unavailable") from None
                client = self._get()
        resp = client.chat.completions.create(
            model=self.model,
            temperature=temperature,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            **kwargs,
        )
        if getattr(resp.choices[0], "finish_reason", None) == "length":
            raise LLMOutputTruncated("Model output was truncated")
        return resp.choices[0].message.content or ""

    def complete_json(self, system: str, user: str, temperature: float = 0.0,
                      max_tokens: int | None = None) -> dict[str, Any]:
        content = self.complete(system, user, temperature, as_json=True, max_tokens=max_tokens)
        return json.loads(content or "{}")

    def complete_text(self, system: str, user: str, temperature: float = 0.3,
                      max_tokens: int | None = None) -> str:
        """纯文本补全（普通对话回复）；与 complete_json 走同一套保护与遥测。"""
        return self.complete(system, user, temperature, as_json=False,
                              max_tokens=max_tokens).strip()
