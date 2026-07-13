"""Provider configuration persistence and capability probes."""

from __future__ import annotations

import base64
import hashlib
import json
import sqlite3
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable
from urllib import error as urlerror
from urllib import request as urlrequest

from pydantic import ValidationError

from app.config import AppConfig, EmbeddingProviderConfig
from app.schemas.validation_schemas import (
    ProviderCapabilityReport,
    ProviderConfigInput,
    validate_structured_output,
)
from app.services.search_service import apply_embedding_probe_result

HttpPostFn = Callable[[str, dict[str, str], bytes, float], tuple[int, str]]


# Structured-output contract (PROJECT_GOAL §9, D-027/D-028/D-029):
# - Success: request_structured_output returns a parsed, validated Pydantic model.
# - Failure: raises StructuredOutputError (or StructuredOutputParserError /
#   StructuredOutputValidationError) with provider_id, schema_name, detail,
#   optional raw_snippet, and retryable hint. Never returns None / partial dict.
# - Callers catch StructuredOutputError only for deliberate degraded outcomes
#   (e.g. task unscorable, research re-queue). Do not treat None as "no score".
# - Retries are bounded: in-conversation attempts capped, then one fallback
#   provider pass with the same caps. No unbounded re-prompt loops.
_RAW_SNIPPET_MAX = 240

# Bounded retry / budget guardrails (D-029)
STRUCTURED_OUTPUT_MAX_RETRIES = 2  # in-conversation retries after first attempt
STRUCTURED_OUTPUT_MAX_ATTEMPTS_PER_PROVIDER = STRUCTURED_OUTPUT_MAX_RETRIES + 1
STRUCTURED_OUTPUT_ATTEMPT_TIMEOUT_SECONDS = 120
STRUCTURED_OUTPUT_MAX_TOKENS = 2048


def _raw_snippet(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        text = value
    else:
        try:
            text = json.dumps(value, separators=(",", ":"), default=str)
        except TypeError:
            text = str(value)
    if len(text) <= _RAW_SNIPPET_MAX:
        return text
    return text[:_RAW_SNIPPET_MAX] + "…"


class StructuredOutputError(Exception):
    """Base error for structured LLM output parse/validation failures."""

    def __init__(
        self,
        message: str,
        *,
        provider_id: str | None = None,
        schema_name: str | None = None,
        raw_snippet: str | None = None,
        retryable: bool = False,
        detail: str | None = None,
    ) -> None:
        super().__init__(message)
        self.provider_id = provider_id
        self.schema_name = schema_name
        self.raw_snippet = raw_snippet
        self.retryable = retryable
        self.detail = message if detail is None else detail


class StructuredOutputParserError(StructuredOutputError):
    """LLM response could not be parsed as JSON."""


class StructuredOutputValidationError(StructuredOutputError):
    """Parsed JSON failed schema validation."""


@dataclass
class StructuredOutputTrace:
    structured_output_requested: bool = True
    structured_output_valid: bool = False
    schema_validation_status: str = "unknown"
    provider_id: str | None = None
    model_id: str | None = None
    model_name: str | None = None
    provider_role: str | None = None
    provider_capability_tier: str | None = None
    requested_provider_id: str | None = None
    fallback_used: bool = False
    retry_count: int = 0
    output_fingerprint: str = ""


def _output_fingerprint(value: Any) -> str:
    if hasattr(value, "model_dump_json"):
        raw = value.model_dump_json()
    elif isinstance(value, dict):
        raw = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)
    elif value is None:
        raw = ""
    else:
        raw = str(value)
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


def _default_http_post(
    url: str, headers: dict[str, str], body: bytes, timeout: float
) -> tuple[int, str]:
    req = urlrequest.Request(url, data=body, headers=headers, method="POST")
    try:
        with urlrequest.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", errors="replace")
    except urlerror.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", errors="replace")


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _row_to_provider(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "provider_role": row["provider_role"],
        "provider_type": row["provider_type"],
        "name": row["name"],
        "base_url": row["base_url"],
        "api_key_secret_ref": row["api_key_secret_ref"],
        "default_model": row["default_model"],
        "structured_output_mode": row["structured_output_mode"],
        "timeout_seconds": row["timeout_seconds"],
        "max_retries": row["max_retries"],
        "is_active": bool(row["is_active"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


class ProviderService:
    def __init__(
        self,
        connection: sqlite3.Connection,
        *,
        http_post: HttpPostFn | None = None,
    ) -> None:
        self._connection = connection
        self._http_post = http_post or _default_http_post

    def list_providers(self) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            "SELECT * FROM provider_configs ORDER BY provider_role, name"
        ).fetchall()
        return [_row_to_provider(row) for row in rows]

    def get_provider(self, provider_id: str) -> dict[str, Any] | None:
        row = self._connection.execute(
            "SELECT * FROM provider_configs WHERE id = ?", (provider_id,)
        ).fetchone()
        return _row_to_provider(row) if row else None

    def save_provider(self, payload: ProviderConfigInput, provider_id: str | None = None) -> dict[str, Any]:
        now = _utc_now()
        pid = provider_id or str(uuid.uuid4())
        existing = self.get_provider(pid)
        created_at = existing["created_at"] if existing else now
        self._connection.execute(
            """
            INSERT INTO provider_configs (
                id, provider_role, provider_type, name, base_url,
                api_key_secret_ref, default_model, structured_output_mode,
                timeout_seconds, max_retries, is_active, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                provider_role = excluded.provider_role,
                provider_type = excluded.provider_type,
                name = excluded.name,
                base_url = excluded.base_url,
                api_key_secret_ref = excluded.api_key_secret_ref,
                default_model = excluded.default_model,
                structured_output_mode = excluded.structured_output_mode,
                timeout_seconds = excluded.timeout_seconds,
                max_retries = excluded.max_retries,
                is_active = excluded.is_active,
                updated_at = excluded.updated_at
            """,
            (
                pid,
                payload.provider_role,
                payload.provider_type,
                payload.name,
                payload.base_url,
                payload.api_key_secret_ref,
                payload.default_model,
                payload.structured_output_mode,
                payload.timeout_seconds,
                payload.max_retries,
                int(payload.is_active),
                created_at,
                now,
            ),
        )
        self._connection.commit()
        result = self.get_provider(pid)
        assert result is not None
        return result

    def seed_defaults(self, config: AppConfig) -> list[dict[str, Any]]:
        """Ensure baseline chat, embedding, and image provider rows exist."""
        seeds: list[ProviderConfigInput] = [
            ProviderConfigInput(
                provider_role="chat",
                provider_type="openai_compatible",
                name="local_lmstudio_chat",
                base_url=config.embedding_provider.base_url.rstrip("/"),
                default_model="local-model",
                is_active=True,
            ),
            ProviderConfigInput(
                provider_role="embedding",
                provider_type=config.embedding_provider.type,
                name=config.embedding_provider.name,
                base_url=config.embedding_provider.base_url.rstrip("/"),
                api_key_secret_ref=config.embedding_provider.api_key_literal,
                default_model=config.embedding_provider.model,
                is_active=True,
            ),
            ProviderConfigInput(
                provider_role="image",
                provider_type="prompt_only",
                name="manual_image_prompt",
                base_url="",
                default_model="",
                structured_output_mode="manual_upload",
                is_active=True,
            ),
        ]
        stable_ids = {
            "chat": "default_chat",
            "embedding": "default_embedding",
            "image": "default_image",
        }
        saved: list[dict[str, Any]] = []
        for seed in seeds:
            pid = stable_ids[seed.provider_role]
            if self.get_provider(pid) is None:
                saved.append(self.save_provider(seed, provider_id=pid))
            else:
                existing = self.get_provider(pid)
                if existing is not None:
                    saved.append(existing)
        return saved

    def list_capability_tests(self, limit: int = 50) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            """
            SELECT * FROM provider_capability_tests
            ORDER BY tested_at DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [
            {
                "id": row["id"],
                "provider_id": row["provider_id"],
                "model_name": row["model_name"],
                "test_name": row["test_name"],
                "passed": bool(row["passed"]),
                "latency_ms": row["latency_ms"],
                "capability_tier": row["capability_tier"],
                "raw_result": json.loads(row["raw_result_json"]),
                "notes": row["notes"],
                "tested_at": row["tested_at"],
            }
            for row in rows
        ]

    def _record_test(
        self,
        *,
        provider_id: str,
        model_name: str,
        test_name: str,
        passed: bool,
        latency_ms: float | None,
        capability_tier: str | None,
        raw_result: dict[str, Any],
        notes: str = "",
    ) -> None:
        self._connection.execute(
            """
            INSERT INTO provider_capability_tests (
                id, provider_id, model_name, test_name, passed,
                latency_ms, capability_tier, raw_result_json, notes, tested_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(uuid.uuid4()),
                provider_id,
                model_name,
                test_name,
                int(passed),
                latency_ms,
                capability_tier,
                json.dumps(raw_result, separators=(",", ":")),
                notes,
                _utc_now(),
            ),
        )
        self._connection.commit()

    def _headers(self, provider: dict[str, Any]) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        key = provider.get("api_key_secret_ref") or ""
        if key and key != "not-needed":
            headers["Authorization"] = f"Bearer {key}"
        return headers

    def _infer_capability_tier(self, report: ProviderCapabilityReport) -> str:
        if report.supports_strict_json_schema and report.latency_ms is not None and report.latency_ms < 5000:
            return "A"
        if report.supports_json_object and report.supports_basic_completion:
            return "B"
        if report.supports_basic_completion:
            return "C"
        return "D"

    def probe_chat(self, provider: dict[str, Any]) -> ProviderCapabilityReport:
        base = provider["base_url"].rstrip("/")
        model = provider["default_model"] or "local-model"
        timeout = float(provider["timeout_seconds"])
        report = ProviderCapabilityReport(
            provider_id=provider["id"],
            model=model,
            structured_output_mode=provider["structured_output_mode"],
        )

        # Basic completion
        t0 = time.perf_counter()
        status, body = self._http_post(
            f"{base}/chat/completions",
            self._headers(provider),
            json.dumps(
                {
                    "model": model,
                    "messages": [{"role": "user", "content": "Reply with exactly: OK"}],
                    "max_tokens": 16,
                }
            ).encode(),
            timeout,
        )
        latency = (time.perf_counter() - t0) * 1000
        report.latency_ms = round(latency, 2)
        report.supports_basic_completion = status == 200 and "choices" in body

        # JSON object mode probe
        status_json, body_json = self._http_post(
            f"{base}/chat/completions",
            self._headers(provider),
            json.dumps(
                {
                    "model": model,
                    "messages": [
                        {
                            "role": "user",
                            "content": 'Return JSON: {"status":"ok"}',
                        }
                    ],
                    "response_format": {"type": "json_object"},
                    "max_tokens": 64,
                }
            ).encode(),
            timeout,
        )
        report.supports_json_object = status_json == 200
        if report.supports_json_object:
            try:
                parsed = json.loads(body_json)
                content = parsed["choices"][0]["message"]["content"]
                obj = json.loads(content) if isinstance(content, str) else content
                report.supports_strict_json_schema = isinstance(obj, dict) and obj.get("status") == "ok"
            except (json.JSONDecodeError, KeyError, TypeError):
                report.supports_strict_json_schema = False

        report.capability_tier = self._infer_capability_tier(report)
        if report.supports_json_object:
            report.recommended_for.append("main_agent")
        if report.capability_tier in {"A", "B"}:
            report.recommended_for.append("task_evaluator")
        else:
            report.not_recommended_for.append("final_truth_auditor")

        self._record_test(
            provider_id=provider["id"],
            model_name=model,
            test_name="chat_capability_probe",
            passed=report.supports_basic_completion,
            latency_ms=report.latency_ms,
            capability_tier=report.capability_tier,
            raw_result=report.model_dump(),
        )
        return report

    def probe_embedding(self, provider: dict[str, Any]) -> ProviderCapabilityReport:
        base = provider["base_url"].rstrip("/")
        model = provider["default_model"]
        timeout = float(provider["timeout_seconds"])
        report = ProviderCapabilityReport(
            provider_id=provider["id"],
            model=model,
            structured_output_mode=provider["structured_output_mode"],
        )

        t0 = time.perf_counter()
        try:
            status, body = self._http_post(
                f"{base}/embeddings",
                self._headers(provider),
                json.dumps({"model": model, "input": "capability probe"}).encode(),
                timeout,
            )
            latency = (time.perf_counter() - t0) * 1000
            report.latency_ms = round(latency, 2)
            if status != 200:
                report.error = f"HTTP {status}"
                report.supports_embeddings = False
            else:
                parsed = json.loads(body)
                vector = parsed["data"][0]["embedding"]
                report.supports_embeddings = isinstance(vector, list) and len(vector) > 0
                report.embedding_dimension = len(vector) if report.supports_embeddings else None
                report.batch_supported = "data" in parsed and len(parsed["data"]) >= 1
        except (urlerror.URLError, TimeoutError, json.JSONDecodeError, KeyError) as exc:
            report.error = str(exc)
            report.supports_embeddings = False

        report.capability_tier = "B" if report.supports_embeddings else "D"
        self._record_test(
            provider_id=provider["id"],
            model_name=model,
            test_name="embedding_capability_probe",
            passed=report.supports_embeddings,
            latency_ms=report.latency_ms,
            capability_tier=report.capability_tier,
            raw_result=report.model_dump(),
            notes=report.error or "",
        )
        apply_embedding_probe_result(
            self._connection,
            provider_id=provider["id"],
            embeddings_ok=report.supports_embeddings,
            error=report.error,
        )
        return report

    def probe_image(self, provider: dict[str, Any]) -> ProviderCapabilityReport:
        model = provider["default_model"] or "prompt-only"
        if provider["provider_type"] == "prompt_only":
            report = ProviderCapabilityReport(
                provider_id=provider["id"],
                model=model,
                supports_basic_completion=True,
                capability_tier="B",
                structured_output_mode="manual_upload",
            )
            self._record_test(
                provider_id=provider["id"],
                model_name=model,
                test_name="image_capability_probe",
                passed=True,
                latency_ms=0.0,
                capability_tier="B",
                raw_result=report.model_dump(),
                notes="prompt-only mode",
            )
            return report

        base = provider["base_url"].rstrip("/")
        timeout = float(provider["timeout_seconds"])
        t0 = time.perf_counter()
        status, body = self._http_post(
            f"{base}/images/generations",
            self._headers(provider),
            json.dumps({"model": model, "prompt": "test", "n": 1, "size": "256x256"}).encode(),
            timeout,
        )
        latency = (time.perf_counter() - t0) * 1000
        passed = status == 200
        report = ProviderCapabilityReport(
            provider_id=provider["id"],
            model=model,
            supports_basic_completion=passed,
            latency_ms=round(latency, 2),
            capability_tier="B" if passed else "D",
            error=None if passed else f"HTTP {status}: {body[:200]}",
        )
        self._record_test(
            provider_id=provider["id"],
            model_name=model,
            test_name="image_capability_probe",
            passed=passed,
            latency_ms=report.latency_ms,
            capability_tier=report.capability_tier,
            raw_result=report.model_dump(),
            notes=report.error or "",
        )
        return report

    def generate_image(self, provider: dict[str, Any], prompt: str) -> bytes:
        """Generate image bytes via configured image provider only (never chat/completion)."""
        if provider.get("provider_role") != "image":
            raise ValueError("provider must have role image")
        if provider["provider_type"] == "prompt_only":
            raise ValueError("prompt_only image provider cannot generate images")

        base = provider["base_url"].rstrip("/")
        model = provider["default_model"] or "dall-e-2"
        timeout = float(provider["timeout_seconds"])
        status, body = self._http_post(
            f"{base}/images/generations",
            self._headers(provider),
            json.dumps(
                {
                    "model": model,
                    "prompt": prompt,
                    "n": 1,
                    "size": "256x256",
                    "response_format": "b64_json",
                }
            ).encode(),
            timeout,
        )
        if status != 200:
            raise RuntimeError(f"image generation failed: HTTP {status}")
        parsed = json.loads(body)
        data = parsed.get("data") or []
        if not data:
            raise RuntimeError("image generation response missing data")
        b64_payload = data[0].get("b64_json")
        if not isinstance(b64_payload, str) or not b64_payload:
            raise RuntimeError("image generation response missing b64_json")
        return base64.b64decode(b64_payload)

    def run_startup_probes(self, config: AppConfig) -> list[ProviderCapabilityReport]:
        self.seed_defaults(config)
        reports: list[ProviderCapabilityReport] = []
        for provider in self.list_providers():
            if not provider["is_active"]:
                continue
            role = provider["provider_role"]
            if role == "chat":
                reports.append(self.probe_chat(provider))
            elif role == "embedding":
                reports.append(self.probe_embedding(provider))
            elif role == "image":
                reports.append(self.probe_image(provider))
        return reports

    def get_active_provider(self, role: str = "chat") -> dict[str, Any] | None:
        row = self._connection.execute(
            """
            SELECT * FROM provider_configs
            WHERE provider_role = ? AND is_active = 1
            ORDER BY updated_at DESC
            LIMIT 1
            """,
            (role,),
        ).fetchone()
        return _row_to_provider(row) if row else None

    def get_strongest_chat_provider(self, *, exclude_id: str | None = None) -> dict[str, Any] | None:
        """Return active chat provider with best recent capability tier (A strongest)."""
        tier_rank = {"A": 0, "B": 1, "C": 2, "D": 3}
        tests = self.list_capability_tests(limit=100)
        best: tuple[int, dict[str, Any]] | None = None
        for provider in self.list_providers():
            if provider["provider_role"] != "chat" or not provider["is_active"]:
                continue
            if exclude_id and provider["id"] == exclude_id:
                continue
            probe = next(
                (
                    t
                    for t in tests
                    if t["provider_id"] == provider["id"]
                    and t["test_name"] == "chat_capability_probe"
                    and t["passed"]
                ),
                None,
            )
            tier = tier_rank.get((probe or {}).get("capability_tier", "D"), 4)
            if best is None or tier < best[0]:
                best = (tier, provider)
        return best[1] if best else None

    def chat_completion(
        self,
        provider: dict[str, Any],
        messages: list[dict[str, str]],
        *,
        json_object: bool = False,
        max_tokens: int = STRUCTURED_OUTPUT_MAX_TOKENS,
        timeout_seconds: float | None = None,
    ) -> str:
        base = provider["base_url"].rstrip("/")
        model = provider["default_model"] or "local-model"
        timeout = float(
            provider["timeout_seconds"] if timeout_seconds is None else timeout_seconds
        )
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "max_tokens": max_tokens,
        }
        if json_object:
            payload["response_format"] = {"type": "json_object"}
        status, body = self._http_post(
            f"{base}/chat/completions",
            self._headers(provider),
            json.dumps(payload).encode(),
            timeout,
        )
        if status != 200:
            raise RuntimeError(f"chat completion failed: HTTP {status}")
        parsed = json.loads(body)
        content = parsed["choices"][0]["message"]["content"]
        return content if isinstance(content, str) else json.dumps(content)

    def chat_completion_json(
        self,
        provider: dict[str, Any],
        messages: list[dict[str, str]],
        *,
        max_tokens: int = STRUCTURED_OUTPUT_MAX_TOKENS,
        timeout_seconds: float | None = None,
    ) -> dict[str, Any]:
        raw = self.chat_completion(
            provider,
            messages,
            json_object=True,
            max_tokens=max_tokens,
            timeout_seconds=timeout_seconds,
        )
        data = json.loads(raw) if isinstance(raw, str) else raw
        if not isinstance(data, dict):
            raise ValueError("structured chat response must be a JSON object")
        return data

    def _fill_trace_provider(
        self,
        trace: StructuredOutputTrace,
        provider: dict[str, Any],
    ) -> None:
        trace.provider_id = provider.get("id")
        trace.model_name = provider.get("default_model") or "local-model"
        trace.model_id = trace.model_name
        trace.provider_role = provider.get("provider_role")
        tests = self.list_capability_tests(limit=20)
        probe = next(
            (
                t
                for t in tests
                if t["provider_id"] == provider.get("id")
                and t["test_name"] == "chat_capability_probe"
                and t["passed"]
            ),
            None,
        )
        trace.provider_capability_tier = (probe or {}).get("capability_tier")

    def _structured_output_attempt(
        self,
        provider: dict[str, Any],
        schema_name: str,
        messages: list[dict[str, str]],
        *,
        max_retries: int = STRUCTURED_OUTPUT_MAX_RETRIES,
        trace: StructuredOutputTrace | None = None,
    ) -> Any:
        provider_id = provider.get("id")
        attempt_timeout = min(
            float(provider["timeout_seconds"]),
            float(STRUCTURED_OUTPUT_ATTEMPT_TIMEOUT_SECONDS),
        )
        last_error: StructuredOutputError = StructuredOutputValidationError(
            "structured output validation failed",
            provider_id=provider_id,
            schema_name=schema_name,
            retryable=False,
        )
        conv = list(messages)
        # hard cap: never exceed STRUCTURED_OUTPUT_MAX_ATTEMPTS_PER_PROVIDER
        capped_retries = max(0, min(int(max_retries), STRUCTURED_OUTPUT_MAX_RETRIES))
        for attempt in range(capped_retries + 1):
            can_retry = attempt < capped_retries
            try:
                payload = self.chat_completion_json(
                    provider,
                    conv,
                    max_tokens=STRUCTURED_OUTPUT_MAX_TOKENS,
                    timeout_seconds=attempt_timeout,
                )
            except json.JSONDecodeError as exc:
                last_error = StructuredOutputParserError(
                    str(exc),
                    provider_id=provider_id,
                    schema_name=schema_name,
                    raw_snippet=_raw_snippet(getattr(exc, "doc", None)),
                    retryable=can_retry,
                    detail=str(exc),
                )
                if not can_retry:
                    raise last_error from exc
                continue
            except (ValueError, KeyError, RuntimeError) as exc:
                last_error = StructuredOutputParserError(
                    str(exc),
                    provider_id=provider_id,
                    schema_name=schema_name,
                    retryable=can_retry,
                    detail=str(exc),
                )
                if not can_retry:
                    raise last_error from exc
                continue
            try:
                validated = validate_structured_output(schema_name, payload)
                if trace is not None:
                    self._fill_trace_provider(trace, provider)
                    trace.structured_output_valid = True
                    trace.schema_validation_status = "valid"
                    trace.retry_count = attempt
                    trace.output_fingerprint = _output_fingerprint(validated)
                return validated
            except ValidationError as exc:
                last_error = StructuredOutputValidationError(
                    str(exc),
                    provider_id=provider_id,
                    schema_name=schema_name,
                    raw_snippet=_raw_snippet(payload),
                    retryable=can_retry,
                    detail=str(exc),
                )
                if not can_retry:
                    raise last_error from exc
                conv.append(
                    {"role": "assistant", "content": json.dumps(payload, separators=(",", ":"))}
                )
                conv.append(
                    {
                        "role": "user",
                        "content": f"Fix JSON. Validation error: {last_error}",
                    }
                )
            except (ValueError, KeyError) as exc:
                last_error = StructuredOutputValidationError(
                    str(exc),
                    provider_id=provider_id,
                    schema_name=schema_name,
                    raw_snippet=_raw_snippet(payload),
                    retryable=can_retry,
                    detail=str(exc),
                )
                if not can_retry:
                    raise last_error from exc
                conv.append(
                    {"role": "assistant", "content": json.dumps(payload, separators=(",", ":"))}
                )
                conv.append(
                    {
                        "role": "user",
                        "content": f"Fix JSON. Validation error: {last_error}",
                    }
                )
        last_error.retryable = False
        raise last_error

    def request_structured_output(
        self,
        provider: dict[str, Any],
        schema_name: str,
        user_prompt: str,
        *,
        system_prompt: str = "",
        max_retries: int | None = None,
        trace: StructuredOutputTrace | None = None,
    ) -> Any:
        if trace is not None:
            trace.structured_output_requested = True
            trace.requested_provider_id = provider.get("id")
        if max_retries is None:
            retries = STRUCTURED_OUTPUT_MAX_RETRIES
        else:
            retries = max(0, min(int(max_retries), STRUCTURED_OUTPUT_MAX_RETRIES))
        messages: list[dict[str, str]] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": user_prompt})

        last_error: StructuredOutputError | None = None
        try:
            return self._structured_output_attempt(
                provider, schema_name, messages, max_retries=retries, trace=trace
            )
        except StructuredOutputError as exc:
            last_error = exc
            last_error.retryable = False
            if trace is not None:
                self._fill_trace_provider(trace, provider)
                trace.structured_output_valid = False
                trace.schema_validation_status = "invalid"

        fallback = self.get_strongest_chat_provider(exclude_id=provider["id"])
        if fallback is None:
            if last_error is not None:
                raise last_error
            raise StructuredOutputParserError(
                "no fallback chat provider available",
                provider_id=provider.get("id"),
                schema_name=schema_name,
                retryable=False,
            )

        fallback_messages: list[dict[str, str]] = []
        if system_prompt:
            fallback_messages.append({"role": "system", "content": system_prompt})
        fallback_messages.append({"role": "user", "content": user_prompt})
        if trace is not None:
            trace.fallback_used = True
        try:
            return self._structured_output_attempt(
                fallback,
                schema_name,
                fallback_messages,
                max_retries=retries,
                trace=trace,
            )
        except StructuredOutputError as exc:
            exc.retryable = False
            if trace is not None:
                self._fill_trace_provider(trace, fallback)
                trace.structured_output_valid = False
                trace.schema_validation_status = "invalid"
            raise exc from last_error

    def provider_status_summary(self) -> dict[str, Any]:
        providers = self.list_providers()
        tests = self.list_capability_tests(limit=20)
        by_role: dict[str, dict[str, Any]] = {}
        for provider in providers:
            role = provider["provider_role"]
            role_tests = [t for t in tests if t["provider_id"] == provider["id"]]
            latest = role_tests[0] if role_tests else None
            passed_tests = [t for t in role_tests if t["passed"]]
            failed_tests = [t for t in role_tests if not t["passed"]]
            by_role[role] = {
                "provider": provider,
                "status": "connected" if latest and latest["passed"] else "offline",
                "last_success": passed_tests[0]["tested_at"] if passed_tests else None,
                "last_failure": failed_tests[0]["tested_at"] if failed_tests else None,
                "average_latency_ms": (
                    round(
                        sum(t["latency_ms"] or 0 for t in passed_tests) / len(passed_tests),
                        2,
                    )
                    if passed_tests
                    else None
                ),
                "failure_rate": (
                    round(len(failed_tests) / len(role_tests), 3) if role_tests else 0.0
                ),
                "latest_report": latest["raw_result"] if latest else None,
            }
        from app.services.search_service import get_search_mode

        return {
            "providers_by_role": by_role,
            "capability_test_history": tests,
            "search_mode": get_search_mode(self._connection),
        }
