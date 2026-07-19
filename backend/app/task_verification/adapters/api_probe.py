"""API probe adapter — authorized endpoints only (D-112)."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from typing import Any

from app.task_verification.adapters.base import build_evidence
from app.task_verification.models import BLOCKED, INSUFFICIENT, INVALID, SUPPORTS_FAIL, SUPPORTS_PASS, stable_digest

ADAPTER_ID = "api-probe-verifier-v1"
ADAPTER_VERSION = "1"


class ApiProbeAdapter:
    adapter_id = ADAPTER_ID
    adapter_version = ADAPTER_VERSION
    supported_modes = ("api_probe",)

    def run(self, requirement: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        endpoint_id = str(requirement.get("endpoint_id") or "")
        authorized = {
            str(a.get("endpoint_id") or a.get("api_id") or ""): a
            for a in (context.get("expected_apis") or context.get("authorized_apis") or [])
            if isinstance(a, dict)
        }
        if endpoint_id not in authorized:
            return build_evidence(
                requirement=requirement,
                adapter_id=ADAPTER_ID,
                adapter_version=ADAPTER_VERSION,
                status=INVALID,
                observations={"reason": "endpoint_not_authorized", "endpoint_id": endpoint_id},
                context=context,
            )

        spec = authorized[endpoint_id]
        url = str(spec.get("url") or "")
        method = str(spec.get("method") or "GET").upper()
        simulated = context.get("simulated_api_results") or {}
        expected_status = requirement.get("expected_status", spec.get("expected_status"))
        expected_fields = list(requirement.get("expected_fields") or spec.get("expected_fields") or [])
        max_latency = requirement.get("max_latency_ms", spec.get("max_latency_ms"))

        if endpoint_id in simulated:
            sim = simulated[endpoint_id]
            status_code = int(sim.get("status_code", 200))
            body = sim.get("body")
            latency_ms = int(sim.get("latency_ms", 0))
        elif url and not context.get("dry_run_apis"):
            start = time.monotonic()
            try:
                req = urllib.request.Request(url, method=method)
                with urllib.request.urlopen(req, timeout=30) as resp:
                    status_code = resp.status
                    body = resp.read().decode("utf-8", errors="replace")
                latency_ms = int((time.monotonic() - start) * 1000)
            except urllib.error.HTTPError as exc:
                status_code = exc.code
                body = exc.read().decode("utf-8", errors="replace")
                latency_ms = int((time.monotonic() - start) * 1000)
            except Exception as exc:
                return build_evidence(
                    requirement=requirement,
                    adapter_id=ADAPTER_ID,
                    adapter_version=ADAPTER_VERSION,
                    status=BLOCKED,
                    observations={"reason": "probe_failed", "error": str(exc)},
                    context=context,
                )
        else:
            return build_evidence(
                requirement=requirement,
                adapter_id=ADAPTER_ID,
                adapter_version=ADAPTER_VERSION,
                status=INSUFFICIENT,
                observations={"reason": "no_url_or_simulation", "endpoint_id": endpoint_id},
                context=context,
            )

        failures: list[str] = []
        if expected_status is not None and status_code != int(expected_status):
            failures.append("status_mismatch")
        parsed: dict[str, Any] | None = None
        if expected_fields:
            try:
                parsed = json.loads(body) if isinstance(body, str) else body
            except (json.JSONDecodeError, TypeError):
                failures.append("invalid_json_body")
            if isinstance(parsed, dict):
                for field in expected_fields:
                    if field not in parsed:
                        failures.append(f"missing_field:{field}")
        if max_latency is not None and latency_ms > int(max_latency):
            failures.append("latency_exceeded")

        status = SUPPORTS_FAIL if failures else SUPPORTS_PASS
        exec_ref = "api-" + stable_digest({"endpoint_id": endpoint_id, "status": status_code})[:24]

        return build_evidence(
            requirement=requirement,
            adapter_id=ADAPTER_ID,
            adapter_version=ADAPTER_VERSION,
            status=status,
            observations={
                "endpoint_id": endpoint_id,
                "status_code": status_code,
                "latency_ms": latency_ms,
                "failures": failures,
                "body_fingerprint": stable_digest(body),
            },
            context=context,
            execution_reference=exec_ref,
        )
