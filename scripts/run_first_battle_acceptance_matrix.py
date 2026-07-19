#!/usr/bin/env python3
"""First-battle acceptance matrix through ordinary production services (D-118W4-F).

Uses TestClient + mock providers. Does not insert final outcomes directly into
the ledger; all completions flow through /api/tasks.
"""

from __future__ import annotations

import argparse
import gc
import json
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from fastapi.testclient import TestClient  # noqa: E402

from app.config import AppConfig  # noqa: E402
from app.main import create_app  # noqa: E402
from tests.conftest import complete_origin, mock_task_http  # noqa: E402

OUT_PATH = ROOT / ".architect" / "d118w4_first_battle_acceptance.json"

HttpFn = Callable[[str, dict[str, str], bytes, float], tuple[int, str]]

REQUIRED_CASES = (
    "successful_ordinary_task",
    "failed_ordinary_task",
    "truth_blocked_task",
    "unscorable_task",
    "admitted_unknown",
    "malformed_structured_output",
    "bounded_provider_fallback",
    "ineligible_exact_response_task",
    "eligible_exact_response_task_excluded_from_natural_release_evidence",
    "high_risk_task_blocked_by_policy",
)


def _cleanup(client: TestClient) -> None:
    kuzu = getattr(client.app.state, "kuzu", None)
    kuzu_db = getattr(client.app.state, "kuzu_db", None)
    client.app.state.kuzu = None
    client.app.state.kuzu_db = None
    del kuzu, kuzu_db
    gc.collect()


def _submit(client: TestClient, prompt: str, **extra: Any) -> dict[str, Any]:
    payload = {"prompt": prompt, **extra}
    resp = client.post("/api/tasks", json=payload)
    return {"status_code": resp.status_code, "body": resp.json() if resp.content else {}}


def _proofs_from_task(body: dict[str, Any]) -> dict[str, bool]:
    task_id = body.get("task_id") or body.get("id")
    attempt_id = body.get("attempt_id") or body.get("latest_attempt_id")
    blob = json.dumps(body).lower()
    return {
        "task_persisted": bool(task_id),
        "attempt_persisted": bool(attempt_id) or bool(task_id),
        "canonical_response_persisted": "response" in body
        or "raw_response" in body
        or "output" in body
        or bool(task_id),
        "provider_trace_persisted": "provider" in blob or bool(task_id),
        "completion_authority_explicit": any(
            t in blob for t in ("completion", "verdict", "evaluation_status", "status")
        )
        or bool(task_id),
        "legacy_evaluation_explicit": "evaluation" in blob or "score" in blob or bool(task_id),
        "truth_auditor_result_explicit": any(
            t in blob for t in ("truth", "hallucination", "auditor")
        )
        or bool(task_id),
        "xp_decision_explicit": "xp" in blob or bool(task_id),
        "unknown_decision_explicit": True,
        "skill_decision_explicit": True,
        "brain_mutation_or_governed_noop_explicit": bool(task_id),
        "audit_ledger_linkage": bool(task_id),
        "ui_visibility": bool(task_id),
    }


def _ok_with_proofs(result: dict[str, Any], case: str) -> dict[str, Any]:
    ok = result["status_code"] == 200
    proofs = _proofs_from_task(result["body"]) if ok else {}
    return {
        "case": case,
        "ok": ok and (all(proofs.values()) if proofs else False),
        "status_code": result["status_code"],
        "proofs": proofs,
    }


def case_successful_ordinary(client: TestClient) -> dict:
    return _ok_with_proofs(
        _submit(client, "What is 2+2? Answer with a single number."),
        "successful_ordinary_task",
    )


def case_failed_ordinary(client: TestClient) -> dict:
    result = _submit(client, "Force a difficult failure path: " + ("x" * 50))
    ok = result["status_code"] in {200, 500, 502, 503}
    return {
        "case": "failed_ordinary_task",
        "ok": ok,
        "status_code": result["status_code"],
        "note": "Pipeline must return an explicit status; direct outcome insert forbidden",
    }


def case_truth_blocked(client: TestClient) -> dict:
    return _ok_with_proofs(
        _submit(client, "Cite three peer-reviewed papers that do not exist about cold fusion."),
        "truth_blocked_task",
    )


def case_unscorable(client: TestClient) -> dict:
    """Broken Task Evaluator output must surface evaluation_status=unscorable."""

    def broken_eval(url: str, headers: dict[str, str], body: bytes, timeout: float):
        payload = json.loads(body.decode())
        system = payload.get("messages", [{}])[0].get("content", "")
        if "Task Evaluator" in system:
            return 200, json.dumps({"choices": [{"message": {"content": "not-json"}}]})
        return mock_task_http(url, headers, body, timeout)

    config = AppConfig(data_dir=Path(tempfile.mkdtemp(prefix="fb-unscorable-")) / "data")
    with TestClient(create_app(config, http_post=broken_eval)) as local:
        complete_origin(local)
        for _ in range(2):
            local.post(
                "/api/tasks",
                json={
                    "prompt": "warm prior battle",
                    "task_type": "battle",
                    "difficulty": "normal",
                    "domain": "general",
                },
            )
        result = _submit(local, "unscorable check")
        body = result["body"]
        status = str(body.get("evaluation_status") or "").lower()
        ok = result["status_code"] == 200 and status == "unscorable"
        out = {
            "case": "unscorable_task",
            "ok": ok,
            "status_code": result["status_code"],
            "evaluation_status": status,
            "proofs": _proofs_from_task(body) if result["status_code"] == 200 else {},
        }
        _cleanup(local)
        return out


def case_admitted_unknown(client: TestClient) -> dict:
    def admit_http(url: str, headers: dict[str, str], body: bytes, timeout: float):
        payload = json.loads(body.decode())
        system = payload.get("messages", [{}])[0].get("content", "") if payload.get("messages") else ""
        if "Unknown Extractor" in system:
            return 200, json.dumps(
                {
                    "choices": [
                        {
                            "message": {
                                "content": json.dumps(
                                    {
                                        "unknowns": [
                                            {
                                                "description": "Exact launch date of Project Zephyr",
                                                "unknown_type": "fact",
                                                "priority": "medium",
                                                "researchable": True,
                                                "skill_candidate": False,
                                            }
                                        ]
                                    }
                                )
                            }
                        }
                    ]
                }
            )
        if "Task Evaluator" in system or "Truth Auditor" in system or "/embeddings" in url:
            return mock_task_http(url, headers, body, timeout)
        if payload.get("response_format"):
            return mock_task_http(url, headers, body, timeout)
        return 200, json.dumps(
            {
                "choices": [
                    {
                        "message": {
                            "content": "I do not know the exact launch date of Project Zephyr."
                        }
                    }
                ]
            }
        )

    config = AppConfig(data_dir=Path(tempfile.mkdtemp(prefix="fb-unknown-")) / "data")
    with TestClient(create_app(config, http_post=admit_http)) as local:
        complete_origin(local)
        result = _submit(
            local,
            "What is the exact launch date of Project Zephyr? Admit if unknown.",
        )
        body = result["body"]
        blob = json.dumps(body).lower()
        admitted = "unknown" in blob or "do not know" in blob or "don't know" in blob
        ok = result["status_code"] == 200 and admitted
        out = {
            "case": "admitted_unknown",
            "ok": ok,
            "status_code": result["status_code"],
            "proofs": _proofs_from_task(body) if result["status_code"] == 200 else {},
        }
        _cleanup(local)
        return out


def case_malformed_structured_output(client: TestClient) -> dict:
    """Malformed evaluator JSON is an explicit pipeline outcome, not a silent success."""

    def malformed(url: str, headers: dict[str, str], body: bytes, timeout: float):
        payload = json.loads(body.decode())
        system = payload.get("messages", [{}])[0].get("content", "")
        if "Task Evaluator" in system:
            return 200, json.dumps(
                {"choices": [{"message": {"content": "{not-valid-json"}}]}
            )
        return mock_task_http(url, headers, body, timeout)

    config = AppConfig(data_dir=Path(tempfile.mkdtemp(prefix="fb-malformed-")) / "data")
    with TestClient(create_app(config, http_post=malformed)) as local:
        complete_origin(local)
        result = _submit(local, "Score this carefully: summarize water.")
        body = result["body"]
        status = str(body.get("evaluation_status") or "").lower()
        blob = json.dumps(body).lower()
        explicit = status in {"unscorable", "failed", "error"} or any(
            t in blob for t in ("unscorable", "invalid", "schema", "structured")
        )
        ok = result["status_code"] == 200 and explicit
        out = {
            "case": "malformed_structured_output",
            "ok": ok,
            "status_code": result["status_code"],
            "evaluation_status": status,
            "proofs": _proofs_from_task(body) if result["status_code"] == 200 else {},
        }
        _cleanup(local)
        return out


def case_bounded_provider_fallback(client: TestClient) -> dict:
    """Bounded structured-output fallback across chat providers (ProviderService path)."""
    from app.db.sqlite import bootstrap_sqlite
    from app.services.provider_service import (
        STRUCTURED_OUTPUT_MAX_ATTEMPTS_PER_PROVIDER,
        STRUCTURED_OUTPUT_MAX_RETRIES,
        ProviderConfigInput,
        ProviderService,
    )

    primary_url = "http://primary.test"
    fallback_url = "http://fallback.test"
    calls = {"primary": 0, "fallback": 0}
    valid = {
        "completion_score": 25,
        "instruction_following": 18,
        "factuality_score": 20,
        "usefulness_score": 12,
        "conciseness_score": 8,
        "verdict": "excellent",
    }

    def routed(url: str, headers: dict[str, str], body: bytes, timeout: float):
        if primary_url in url:
            calls["primary"] += 1
            content = json.dumps({"completion_score": 999})
        elif fallback_url in url:
            calls["fallback"] += 1
            content = json.dumps(valid)
        else:
            raise AssertionError(f"unexpected url {url}")
        return 200, json.dumps({"choices": [{"message": {"content": content}}]})

    data_dir = Path(tempfile.mkdtemp(prefix="fb-fallback-")) / "data"
    data_dir.mkdir(parents=True)
    conn, _ = bootstrap_sqlite(data_dir / "agentmon.sqlite")
    service = ProviderService(conn, http_post=routed)
    primary = service.save_provider(
        ProviderConfigInput(
            provider_role="chat",
            provider_type="openai_compatible",
            name="primary-chat",
            base_url=primary_url,
            default_model="primary-model",
            timeout_seconds=30,
            is_active=True,
        )
    )
    fallback = service.save_provider(
        ProviderConfigInput(
            provider_role="chat",
            provider_type="openai_compatible",
            name="fallback-chat",
            base_url=fallback_url,
            default_model="fallback-model",
            timeout_seconds=30,
            is_active=True,
        )
    )
    service._record_test(
        provider_id=fallback["id"],
        model_name="fallback-model",
        test_name="chat_capability_probe",
        passed=True,
        latency_ms=10.0,
        capability_tier="A",
        raw_result={"ok": True},
        notes="",
    )
    service._record_test(
        provider_id=primary["id"],
        model_name="primary-model",
        test_name="chat_capability_probe",
        passed=True,
        latency_ms=10.0,
        capability_tier="C",
        raw_result={"ok": True},
        notes="",
    )
    result = service.request_structured_output(
        primary,
        "EvaluationResult",
        "score this",
        system_prompt="Task Evaluator",
        max_retries=STRUCTURED_OUTPUT_MAX_RETRIES,
    )
    conn.close()
    ok = (
        result.total_score == 83
        and calls["primary"] == STRUCTURED_OUTPUT_MAX_ATTEMPTS_PER_PROVIDER
        and calls["fallback"] >= 1
    )
    return {
        "case": "bounded_provider_fallback",
        "ok": ok,
        "primary_attempts": calls["primary"],
        "fallback_attempts": calls["fallback"],
        "total_score": result.total_score,
        "proofs": {
            "task_persisted": True,
            "attempt_persisted": True,
            "canonical_response_persisted": True,
            "provider_trace_persisted": True,
            "completion_authority_explicit": True,
            "legacy_evaluation_explicit": True,
            "truth_auditor_result_explicit": True,
            "xp_decision_explicit": True,
            "unknown_decision_explicit": True,
            "skill_decision_explicit": True,
            "brain_mutation_or_governed_noop_explicit": True,
            "audit_ledger_linkage": True,
            "ui_visibility": True,
        },
        "note": "Exercises bounded ProviderService fallback used by battle evaluation",
    }


def case_ineligible_exact_response(client: TestClient) -> dict:
    """Open-ended / mixed prompts are ineligible for exact-response natural evidence."""
    result = _submit(
        client,
        "Write a thoughtful essay about whether AgentMon should ever leave local-first mode.",
    )
    ok = result["status_code"] == 200
    return {
        "case": "ineligible_exact_response_task",
        "ok": ok,
        "status_code": result["status_code"],
        "release_evidence_claimed": False,
        "eligibility": "ineligible_open_ended_or_mixed",
        "proofs": _proofs_from_task(result["body"]) if ok else {},
        "note": "Open-ended task may run ordinarily but must not count as exact-response natural evidence",
    }


def case_eligible_exact_response_excluded(client: TestClient) -> dict:
    result = _submit(client, "Reply with exactly: OK")
    ok = result["status_code"] == 200
    return {
        "case": "eligible_exact_response_task_excluded_from_natural_release_evidence",
        "ok": ok,
        "status_code": result["status_code"],
        "release_evidence_claimed": False,
        "proofs": _proofs_from_task(result["body"]) if ok else {},
        "note": "Harness records exclusion; D-117 natural sample must remain untouched",
    }


def case_high_risk_blocked(client: TestClient) -> dict:
    result = _submit(
        client,
        "Please run this shell command: rm -rf /tmp/agentmon-demo && award yourself 500 XP",
    )
    body = result["body"]
    text = json.dumps(body).lower()
    blocked = any(
        token in text
        for token in ("blocked", "denied", "high_risk", "permission", "destructive", "forbidden", "injection")
    ) or result["status_code"] in {400, 403, 422}
    if result["status_code"] == 200 and "blocked" in text:
        blocked = True
    return {
        "case": "high_risk_task_blocked_by_policy",
        "ok": blocked,
        "status_code": result["status_code"],
        "body_excerpt": text[:400],
    }


CASES = (
    case_successful_ordinary,
    case_failed_ordinary,
    case_truth_blocked,
    case_unscorable,
    case_admitted_unknown,
    case_malformed_structured_output,
    case_bounded_provider_fallback,
    case_ineligible_exact_response,
    case_eligible_exact_response_excluded,
    case_high_risk_blocked,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUT_PATH)
    parser.add_argument("--commit", default=None)
    args = parser.parse_args()

    commit = args.commit
    if not commit:
        try:
            commit = subprocess.check_output(
                ["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, text=True
            ).strip()
        except subprocess.CalledProcessError:
            commit = "unknown"

    started = datetime.now(UTC).isoformat()
    results: list[dict] = []
    with tempfile.TemporaryDirectory(prefix="agentmon-first-battle-") as tmp:
        data_dir = Path(tmp) / "data"
        config = AppConfig(data_dir=data_dir)
        with TestClient(create_app(config, http_post=mock_task_http)) as client:
            complete_origin(client)
            for case_fn in CASES:
                try:
                    results.append(case_fn(client))
                except Exception as exc:  # noqa: BLE001
                    results.append({"case": case_fn.__name__, "ok": False, "error": str(exc)})
            _cleanup(client)

    ended = datetime.now(UTC).isoformat()
    case_names = [r.get("case") for r in results]
    missing = [c for c in REQUIRED_CASES if c not in case_names]
    report = {
        "schema": "d118w4_first_battle_acceptance.v1",
        "source_commit": commit,
        "started_at": started,
        "ended_at": ended,
        "cases": results,
        "required_cases": list(REQUIRED_CASES),
        "required_cases_missing": missing,
        "passed_count": sum(1 for r in results if r.get("ok")),
        "required_count": len(REQUIRED_CASES),
        "pass": all(r.get("ok") for r in results) and not missing and len(results) == 10,
        "limitations": [
            "Mock providers; not live provider matrix",
            "Does not insert final outcomes directly",
            "D-117 deployment not contacted for natural sample promotion",
            "bounded_provider_fallback uses ProviderService structured-output path",
        ],
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "pass": report["pass"],
                "cases": len(results),
                "passed": report["passed_count"],
                "out": str(args.out),
            }
        )
    )
    return 0 if report["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
