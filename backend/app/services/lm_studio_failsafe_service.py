"""LM Studio final fail-safe for RouterBot outages (D-097Q)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Callable
from urllib import error as urlerror
from urllib import request as urlrequest

from app.config import LmStudioFailsafeConfig

HttpGetFn = Callable[[str, dict[str, str], float], tuple[int, str]]
HttpPostFn = Callable[[str, dict[str, str], bytes, float], tuple[int, str]]


def _default_http_get(url: str, headers: dict[str, str], timeout: float) -> tuple[int, str]:
    req = urlrequest.Request(url, headers=headers, method="GET")
    try:
        with urlrequest.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", errors="replace")
    except urlerror.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", errors="replace")


def _default_http_post(url: str, headers: dict[str, str], body: bytes, timeout: float) -> tuple[int, str]:
    req = urlrequest.Request(url, data=body, headers=headers, method="POST")
    try:
        with urlrequest.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", errors="replace")
    except urlerror.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", errors="replace")


@dataclass(frozen=True)
class LmStudioFallbackRecord:
    fallback_reason: str
    routerbot_failure: str
    local_model: str
    context_size: int
    output_limit: int
    result_status: str


class LmStudioFailsafeService:
    def __init__(
        self,
        config: LmStudioFailsafeConfig,
        *,
        http_get: HttpGetFn | None = None,
        http_post: HttpPostFn | None = None,
    ) -> None:
        self._config = config
        self._http_get = http_get or _default_http_get
        self._http_post = http_post or _default_http_post

    def health_check(self) -> dict[str, Any]:
        base = self._config.base_url.rstrip("/")
        models_url = f"{base}/models"
        status, body = self._http_get(models_url, {}, 5.0)
        healthy = status == 200
        loaded_model = self._config.default_model
        if healthy:
            try:
                parsed = json.loads(body)
                data = parsed.get("data") or []
                if data:
                    loaded_model = str(data[0].get("id") or loaded_model)
            except json.JSONDecodeError:
                healthy = False
        return {
            "healthy": healthy,
            "endpoint": base,
            "loaded_model": loaded_model,
            "max_context_tokens": self._config.max_context_tokens,
            "max_output_tokens": self._config.max_output_tokens,
        }

    def can_support_task(self, *, context_chars: int, output_tokens: int) -> tuple[bool, str]:
        # ponytail: char→token heuristic (4 chars/token); upgrade: provider tokenizer
        est_tokens = max(1, context_chars // 4)
        if est_tokens > self._config.max_context_tokens:
            return False, "context_exceeds_local_limit"
        if output_tokens > self._config.max_output_tokens:
            return False, "output_exceeds_local_limit"
        return True, ""

    def chat_completion(
        self,
        messages: list[dict[str, str]],
        *,
        max_tokens: int,
        temperature: float = 0.0,
        top_p: float = 1.0,
        routerbot_failure: str,
        fallback_reason: str,
    ) -> tuple[str, LmStudioFallbackRecord]:
        context_chars = sum(len(m.get("content") or "") for m in messages)
        ok, reason = self.can_support_task(
            context_chars=context_chars,
            output_tokens=max_tokens,
        )
        if not ok:
            record = LmStudioFallbackRecord(
                fallback_reason=fallback_reason,
                routerbot_failure=routerbot_failure,
                local_model=self._config.default_model,
                context_size=context_chars,
                output_limit=max_tokens,
                result_status=f"fail_closed:{reason}",
            )
            raise RuntimeError(record.result_status)

        base = self._config.base_url.rstrip("/")
        payload = {
            "model": self._config.default_model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "top_p": top_p,
        }
        status, body = self._http_post(
            f"{base}/chat/completions",
            {"Content-Type": "application/json"},
            json.dumps(payload).encode(),
            120.0,
        )
        if status != 200:
            record = LmStudioFallbackRecord(
                fallback_reason=fallback_reason,
                routerbot_failure=routerbot_failure,
                local_model=self._config.default_model,
                context_size=context_chars,
                output_limit=max_tokens,
                result_status=f"lm_studio_failed:http_{status}",
            )
            raise RuntimeError(record.result_status)
        parsed = json.loads(body)
        content = parsed["choices"][0]["message"]["content"]
        record = LmStudioFallbackRecord(
            fallback_reason=fallback_reason,
            routerbot_failure=routerbot_failure,
            local_model=self._config.default_model,
            context_size=context_chars,
            output_limit=max_tokens,
            result_status="success",
        )
        return content if isinstance(content, str) else json.dumps(content), record
