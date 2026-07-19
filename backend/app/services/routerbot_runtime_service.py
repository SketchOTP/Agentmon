"""RouterBot external service runtime discovery (D-097B)."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Any, Callable
from urllib import error as urlerror
from urllib import request as urlrequest

from app.config import RouterBotConfig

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
    except (TimeoutError, urlerror.URLError) as exc:
        raise RuntimeError(f"RouterBot HTTP request failed: {exc}") from exc


def _redact_api_key(value: str) -> str:
    if not value:
        return ""
    if len(value) <= 4:
        return "***"
    return f"{value[:2]}***{value[-2:]}"


@dataclass(frozen=True)
class RouterBotChatResult:
    content: str
    request_id: str
    requested_model: str
    resolved_model: str
    resolved_provider: str
    route: str
    fallback_used: bool
    latency_ms: float
    usage: dict[str, Any]
    raw_fingerprint: str
    routerbot_meta: dict[str, Any]
    raw_message: dict[str, Any] | None = None
    tool_calls: list[dict[str, Any]] | None = None


class RouterBotRuntimeService:
    """OpenAI-compatible RouterBot client — external service only."""

    def __init__(
        self,
        config: RouterBotConfig,
        *,
        http_get: HttpGetFn | None = None,
        http_post: HttpPostFn | None = None,
    ) -> None:
        self._config = config
        self._http_get = http_get or _default_http_get
        self._http_post = http_post or _default_http_post

    def resolve_api_key(self) -> str:
        env_val = os.environ.get(self._config.api_key_env, "")
        return env_val or self._config.api_key_literal

    def _auth_headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.resolve_api_key()}",
            "Content-Type": "application/json",
        }

    @property
    def base_url(self) -> str:
        return self._config.base_url.rstrip("/")

    def health_endpoint(self) -> str:
        root = self.base_url.removesuffix("/v1")
        return f"{root}{self._config.health_path}"

    def models_endpoint(self) -> str:
        return f"{self.base_url}{self._config.models_path.removeprefix('/v1')}"

    def discover_runtime(self) -> dict[str, Any]:
        """Return redacted runtime evidence for .architect persistence."""
        health_status, _ = self._http_get(self.health_endpoint(), {}, 5.0)
        models_status, models_body = self._http_get(
            self.models_endpoint(),
            self._auth_headers(),
            float(self._config.timeout_seconds),
        )
        models: list[dict[str, str]] = []
        if models_status == 200:
            try:
                parsed = json.loads(models_body)
                for entry in parsed.get("data") or []:
                    models.append(
                        {
                            "id": str(entry.get("id") or ""),
                            "owned_by": str(entry.get("owned_by") or ""),
                        }
                    )
            except json.JSONDecodeError:
                pass
        return {
            "schema_version": "d097.routerbot_runtime.v1",
            "base_url": self.base_url,
            "health_endpoint": self.health_endpoint(),
            "models_endpoint": self.models_endpoint(),
            "authentication_mode": "bearer_or_x_api_key",
            "api_key_configured": bool(self.resolve_api_key()),
            "api_key_fingerprint": _redact_api_key(self.resolve_api_key()),
            "configured_route_names": list(self._config.named_routes),
            "exposed_model": "routerbot-local",
            "fallback_route": self._config.fallback_route,
            "request_timeout_seconds": self._config.timeout_seconds,
            "retry_behavior": "no_retry_during_comparison",
            "provider_identity_exposure": "routerbot.provider",
            "resolved_model_identity_exposure": "response.model",
            "fallback_used_exposure": "routerbot.fallback",
            "available_models": models,
            "health_status": "healthy" if health_status == 200 else "unavailable",
        }

    def list_models(self) -> list[dict[str, str]]:
        status, body = self._http_get(
            self.models_endpoint(),
            self._auth_headers(),
            float(self._config.timeout_seconds),
        )
        if status != 200:
            raise RuntimeError(f"RouterBot models failed: HTTP {status}")
        parsed = json.loads(body)
        return [
            {"id": str(m.get("id") or ""), "owned_by": str(m.get("owned_by") or "")}
            for m in parsed.get("data") or []
        ]

    def enumerate_candidates(self) -> list[dict[str, Any]]:
        """Baseline review route + up to max_additional_candidates."""
        models = self.list_models()
        model_ids = [m["id"] for m in models if m["id"]]
        baseline_route = self._config.baseline_route
        candidates: list[dict[str, Any]] = []
        seen: set[str] = set()

        def add(route: str, *, is_baseline: bool = False) -> None:
            if route in seen or route not in model_ids:
                return
            seen.add(route)
            candidates.append(
                {
                    "candidate_id": f"rb-{route}",
                    "route": route,
                    "requested_model_id": route,
                    "resolved_model_id": route,
                    "provider": "routerbot",
                    "is_baseline": is_baseline,
                }
            )

        add(baseline_route, is_baseline=True)
        for route in self._config.named_routes:
            if len(candidates) >= 1 + self._config.max_additional_candidates:
                break
            if route != baseline_route:
                add(route)
        if "routerbot-local" in model_ids and len(candidates) < 1 + self._config.max_additional_candidates:
            add("routerbot-local")
        return candidates[: 1 + self._config.max_additional_candidates]

    def chat_completion(
        self,
        *,
        model: str,
        messages: list[dict[str, str]],
        max_tokens: int,
        temperature: float = 0.0,
        top_p: float = 1.0,
        json_object: bool = False,
        response_format: dict[str, Any] | None = None,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: dict[str, Any] | str | None = None,
        allow_fallback: bool = False,
    ) -> RouterBotChatResult:
        import hashlib
        import time

        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "top_p": top_p,
        }
        if response_format is not None:
            payload["response_format"] = response_format
        elif json_object:
            payload["response_format"] = {"type": "json_object"}
        if tools is not None:
            payload["tools"] = tools
        if tool_choice is not None:
            payload["tool_choice"] = tool_choice

        t0 = time.perf_counter()
        status, body = self._http_post(
            f"{self.base_url}/chat/completions",
            self._auth_headers(),
            json.dumps(payload).encode(),
            float(self._config.timeout_seconds),
        )
        latency_ms = round((time.perf_counter() - t0) * 1000, 2)
        if status != 200:
            raise RuntimeError(f"RouterBot chat failed: HTTP {status}")
        parsed = json.loads(body)
        meta = parsed.get("routerbot") or {}
        fallback_used = bool(meta.get("fallback"))
        if fallback_used and not allow_fallback:
            raise RuntimeError("routerbot_fallback_invalid_during_comparison")
        resolved_model = str(parsed.get("model") or model)
        if resolved_model != model and not allow_fallback:
            raise RuntimeError("resolved_model_mismatch")
        message = parsed["choices"][0]["message"]
        tool_calls = message.get("tool_calls")
        content = message.get("content")
        raw = content if isinstance(content, str) else json.dumps(content or "")
        if tool_calls and not raw:
            raw = json.dumps({"tool_calls": tool_calls})
        return RouterBotChatResult(
            content=raw,
            request_id=str(parsed.get("id") or ""),
            requested_model=model,
            resolved_model=resolved_model,
            resolved_provider=str(meta.get("provider") or "unknown"),
            route=model,
            fallback_used=fallback_used,
            latency_ms=latency_ms,
            usage=dict(parsed.get("usage") or {}),
            raw_fingerprint=hashlib.sha256(raw.encode()).hexdigest()[:32],
            routerbot_meta=meta,
            raw_message=dict(message) if isinstance(message, dict) else None,
            tool_calls=list(tool_calls) if tool_calls else None,
        )

    def is_lm_studio_endpoint(self, base_url: str) -> bool:
        normalized = base_url.lower()
        return "localhost:1234" in normalized or "127.0.0.1:1234" in normalized
