"""Provider contract capability probing for RouterBot and LM Studio (D-098)."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from datetime import UTC, datetime
from typing import Any, Callable

from app.services.provider_contract_capability_fixtures import ALL_FIXTURES
from app.services.routerbot_runtime_service import RouterBotRuntimeService

CAPABILITY_STATUSES = frozenset(
    {
        "supported",
        "unsupported",
        "partially_supported",
        "accepted_but_not_enforced",
        "identity_unverifiable",
        "transport_failed",
        "incompatible",
    }
)

PROBE_DEFINITIONS: tuple[dict[str, Any], ...] = (
    {"probe_name": "json_schema", "fixture_id": "strict-json-schema"},
    {"probe_name": "json_schema_strict", "fixture_id": "strict-json-schema", "strict": True},
    {"probe_name": "json_object", "response_format": {"type": "json_object"}},
    {"probe_name": "tool_calling", "fixture_id": "forced-submit-final-answer", "require_tool": False},
    {"probe_name": "forced_tool_choice", "fixture_id": "forced-submit-final-answer", "require_tool": True},
    {"probe_name": "enum_schema", "fixture_id": "enum-decision"},
    {"probe_name": "required_fields", "fixture_id": "required-two-fields"},
    {"probe_name": "plain_text_envelope", "fixture_id": "plain-text-envelope"},
    {"probe_name": "streaming_structured", "streaming": True, "fixture_id": "strict-json-schema"},
    {"probe_name": "schema_size_rejection", "oversized_schema": True},
    {"probe_name": "resolved_model_identity", "identity_probe": True},
)


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _stable_digest(payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def _parse_json_content(content: str) -> dict[str, Any] | None:
    try:
        parsed = json.loads(content.strip())
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def _validate_fixture_response(
    *,
    probe_name: str,
    content: str,
    tool_calls: list[dict[str, Any]] | None,
    fixture: dict[str, Any] | None,
    require_tool: bool,
) -> tuple[str, dict[str, Any]]:
    evidence: dict[str, Any] = {"probe_name": probe_name}
    if require_tool or fixture and fixture.get("tool_choice"):
        if not tool_calls:
            return "unsupported", {**evidence, "reason": "tool_call_missing"}
        if len(tool_calls) > 1:
            return "partially_supported", {**evidence, "reason": "multiple_tool_calls"}
        fn = tool_calls[0].get("function") or {}
        if fn.get("name") != (fixture or {}).get("expected_tool_name"):
            return "unsupported", {**evidence, "reason": "unexpected_tool_name"}
        args_raw = fn.get("arguments") or "{}"
        try:
            args = json.loads(args_raw) if isinstance(args_raw, str) else args_raw
        except json.JSONDecodeError:
            return "unsupported", {**evidence, "reason": "invalid_tool_arguments"}
        expected = (fixture or {}).get("expected_valid") or {}
        if isinstance(args, dict) and all(args.get(k) == v for k, v in expected.items()):
            return "supported", {**evidence, "validated": True}
        return "partially_supported", {**evidence, "reason": "tool_arguments_mismatch", "args": args}

    parsed = _parse_json_content(content)
    if parsed is None:
        return "unsupported", {**evidence, "reason": "invalid_json"}
    expected = (fixture or {}).get("expected_valid") or {}
    required_keys = set(expected)
    adversarial = set((fixture or {}).get("adversarial_extra_fields") or [])
    extra = set(parsed) - required_keys
    missing = required_keys - set(parsed)

    if missing:
        return "unsupported", {
            **evidence,
            "reason": "required_fields_missing",
            "missing": sorted(missing),
            "parsed_keys": sorted(parsed),
        }

    if extra & adversarial:
        return "accepted_but_not_enforced", {
            **evidence,
            "extra_fields": sorted(extra & adversarial),
            "parsed_keys": sorted(parsed),
        }

    if extra:
        # Schema accepted response but allowed unexpected keys → not strict.
        return "partially_supported", {
            **evidence,
            "extra_fields": sorted(extra),
            "parsed_keys": sorted(parsed),
        }

    # Structural enforcement proven when required keys present without extras.
    # Exact semantic values are not required for capability proof (D-098C).
    if expected and all(k in parsed for k in expected):
        return "supported", {
            **evidence,
            "validated": True,
            "value_match": all(parsed.get(k) == v for k, v in expected.items()),
        }

    if probe_name == "json_object" and parsed:
        return "partially_supported", {**evidence, "reason": "json_object_without_schema_validation"}
    return "unsupported", {**evidence, "reason": "payload_mismatch", "parsed_keys": sorted(parsed)}


class ProviderContractCapabilityService:
    def __init__(
        self,
        sqlite: sqlite3.Connection,
        routerbot: RouterBotRuntimeService,
        *,
        chat_executor: Callable[..., Any] | None = None,
    ) -> None:
        self._sqlite = sqlite
        self._routerbot = routerbot
        self._chat_executor = chat_executor

    def probe_route(
        self,
        *,
        route: str,
        provider: str = "routerbot",
        requested_model: str | None = None,
    ) -> list[dict[str, Any]]:
        """Probe all capability dimensions for a route; persist evidence."""
        results: list[dict[str, Any]] = []
        fixtures_by_id = {f["fixture_id"]: f for f in ALL_FIXTURES}

        for probe in PROBE_DEFINITIONS:
            probe_name = str(probe["probe_name"])
            if probe.get("identity_probe"):
                status, evidence = self._probe_identity(route)
            elif probe.get("oversized_schema"):
                status, evidence = self._probe_oversized_schema(route)
            elif probe.get("streaming"):
                status, evidence = "partially_supported", {"note": "streaming not validated in unit path"}
            else:
                fixture = fixtures_by_id.get(str(probe.get("fixture_id") or ""))
                status, evidence = self._run_probe(
                    route=route,
                    probe_name=probe_name,
                    fixture=fixture,
                    response_format=probe.get("response_format") or (fixture or {}).get("response_format"),
                    tools=(fixture or {}).get("tools"),
                    tool_choice=(fixture or {}).get("tool_choice"),
                    require_tool=bool(probe.get("require_tool")),
                )

            capability_id = f"pccap-{_stable_digest({'route': route, 'probe': probe_name})[:24]}"
            row = {
                "capability_id": capability_id,
                "route": route,
                "provider": provider,
                "requested_model": requested_model or route,
                "probe_name": probe_name,
                "status": status,
                "evidence_json": json.dumps(evidence),
                "created_at": _utc_now(),
            }
            self._persist_capability(row)
            results.append(row)
        return results

    def _run_probe(
        self,
        *,
        route: str,
        probe_name: str,
        fixture: dict[str, Any] | None,
        response_format: dict[str, Any] | None,
        tools: list[dict[str, Any]] | None,
        tool_choice: dict[str, Any] | str | None,
        require_tool: bool,
    ) -> tuple[str, dict[str, Any]]:
        prompt = (fixture or {}).get("prompt") or "Return valid JSON."
        messages = [{"role": "user", "content": prompt}]
        try:
            if self._chat_executor:
                content = self._chat_executor(
                    model=route,
                    messages=messages,
                    response_format=response_format,
                    tools=tools,
                    tool_choice=tool_choice,
                )
                tool_calls = None
            else:
                chat = self._routerbot.chat_completion(
                    model=route,
                    messages=messages,
                    max_tokens=256,
                    temperature=0.0,
                    response_format=response_format,
                    tools=tools,
                    tool_choice=tool_choice,
                    allow_fallback=False,
                )
                content = chat.content
                tool_calls = chat.tool_calls
        except RuntimeError as exc:
            msg = str(exc)
            if "HTTP 400" in msg or "413" in msg or "rejected" in msg.lower():
                return "unsupported", {"error": msg, "schema_rejected": True}
            return "transport_failed", {"error": msg}

        status, evidence = _validate_fixture_response(
            probe_name=probe_name,
            content=content,
            tool_calls=tool_calls,
            fixture=fixture,
            require_tool=require_tool,
        )
        if status == "provider_rejected_schema":
            return "unsupported", evidence
        return status if status in CAPABILITY_STATUSES else "unsupported", evidence

    def _probe_identity(self, route: str) -> tuple[str, dict[str, Any]]:
        try:
            if self._chat_executor:
                return "identity_unverifiable", {"reason": "chat_executor_override"}
            chat = self._routerbot.chat_completion(
                model=route,
                messages=[{"role": "user", "content": "ping"}],
                max_tokens=8,
                allow_fallback=False,
            )
            if chat.resolved_model != route:
                return "identity_unverifiable", {
                    "requested": route,
                    "resolved": chat.resolved_model,
                }
            return "supported", {
                "requested": route,
                "resolved": chat.resolved_model,
                "provider": chat.resolved_provider,
            }
        except RuntimeError as exc:
            return "transport_failed", {"error": str(exc)}

    def _probe_oversized_schema(self, route: str) -> tuple[str, dict[str, Any]]:
        huge_props = {f"field_{i}": {"type": "string"} for i in range(200)}
        oversized = {
            "type": "json_schema",
            "json_schema": {
                "name": "oversized",
                "strict": True,
                "schema": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": huge_props,
                },
            },
        }
        try:
            if self._chat_executor:
                self._chat_executor(
                    model=route,
                    messages=[{"role": "user", "content": "x"}],
                    response_format=oversized,
                )
                return "accepted_but_not_enforced", {"note": "executor accepted oversized schema"}
            self._routerbot.chat_completion(
                model=route,
                messages=[{"role": "user", "content": "x"}],
                max_tokens=16,
                response_format=oversized,
                allow_fallback=False,
            )
            return "accepted_but_not_enforced", {"note": "provider accepted oversized schema"}
        except RuntimeError as exc:
            if "400" in str(exc) or "413" in str(exc):
                return "supported", {"rejected_oversized_schema": True}
            return "transport_failed", {"error": str(exc)}

    def _persist_capability(self, row: dict[str, Any]) -> None:
        self._sqlite.execute(
            """
            INSERT OR REPLACE INTO provider_contract_capabilities (
                capability_id, route, provider, requested_model, probe_name,
                status, evidence_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                row["capability_id"],
                row["route"],
                row["provider"],
                row["requested_model"],
                row["probe_name"],
                row["status"],
                row["evidence_json"],
                row["created_at"],
            ),
        )
        self._sqlite.commit()

    def list_capabilities(
        self,
        *,
        route: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        if route:
            rows = self._sqlite.execute(
                """
                SELECT * FROM provider_contract_capabilities
                WHERE route = ?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (route, limit),
            ).fetchall()
        else:
            rows = self._sqlite.execute(
                """
                SELECT * FROM provider_contract_capabilities
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def latest_capabilities_for_route(self, route: str) -> list[dict[str, Any]]:
        rows = self._sqlite.execute(
            """
            SELECT * FROM provider_contract_capabilities
            WHERE route = ?
            ORDER BY created_at DESC
            """,
            (route,),
        ).fetchall()
        seen: set[str] = set()
        latest: list[dict[str, Any]] = []
        for row in rows:
            probe = str(row["probe_name"])
            if probe in seen:
                continue
            seen.add(probe)
            latest.append(dict(row))
        return latest
