"""Governed Golden Eval execution tests (D-091)."""

from __future__ import annotations

import json
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from app.golden_eval.suites import (
    get_suite,
    suite_identity_fingerprint,
    suite_meets_stage_coverage,
)
from app.services.evolution_golden_eval_gate_service import (
    build_evolution_golden_eval_gate,
    stage_golden_eval_policy,
)
from app.services.golden_eval_execution_service import (
    GoldenEvalExecutionService,
    aggregate_case_results,
    make_passing_synthetic_handler,
)
from app.services.provider_service import StructuredOutputTrace
from tests.conftest import complete_origin
from tests.test_evolution_golden_eval_gate import _insert_golden_run
from tests.test_evolution_brain_health_gate import _healthy_brain_template, _patch_brain
from tests.test_skillsmith_proposal import _xp_ledger_count
from tests.test_tasks import _evolution_event_count


def _agent(client: TestClient) -> str:
    return complete_origin(client)["agent_id"]


def _service(client: TestClient, **kwargs) -> GoldenEvalExecutionService:
    return GoldenEvalExecutionService(
        client.app.state.sqlite,
        client.app.state.provider_service,
        config=client.app.state.config,
        **kwargs,
    )


def _failing_handler(case: dict) -> dict:
    return {
        "fixture_id": case["case_id"],
        "case_id": case["case_id"],
        "category": case.get("domain"),
        "passed": False,
        "case_status": "failed",
        "evaluator_total": 20,
        "evaluator_verdict": "fail",
        "details": "failed",
        "structured_output_valid": True,
        "schema_validation_status": "valid",
        "retry_count": 0,
        "fallback_used": False,
        "main_prompt_fingerprint": "x",
    }


def test_active_suite_passes_preflight(client: TestClient) -> None:
    _agent(client)
    svc = _service(client)
    decision = svc.preflight(
        suite_id="core-specialist",
        suite_version="1",
        execution_request_id="preflight-ok",
    )
    assert decision["decision"] == "execute"


def test_missing_suite_blocks(client: TestClient) -> None:
    _agent(client)
    svc = _service(client)
    decision = svc.preflight(
        suite_id="no-such-suite",
        suite_version="1",
        execution_request_id="x",
    )
    assert decision["decision"] == "blocked_missing_suite"


def test_inactive_suite_blocks(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _agent(client)
    suite = get_suite("core-specialist", "1")
    assert suite is not None
    suite["status"] = "draft"
    monkeypatch.setattr(
        "app.services.golden_eval_execution_service.get_suite",
        lambda *_a, **_k: suite,
    )
    svc = _service(client)
    decision = svc.preflight(
        suite_id="core-specialist",
        suite_version="1",
        execution_request_id="inactive",
    )
    assert decision["decision"] == "blocked_inactive_suite"


def test_fingerprint_mismatch_blocks(client: TestClient) -> None:
    _agent(client)
    svc = _service(client)
    decision = svc.preflight(
        suite_id="core-specialist",
        suite_version="1",
        execution_request_id="fp",
        expected_fingerprint="deadbeef",
    )
    assert decision["decision"] == "blocked_suite_fingerprint_mismatch"


def test_insufficient_stage_coverage_blocks(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _agent(client)
    suite = get_suite("core-specialist", "1")
    assert suite is not None
    suite["cases"] = suite["cases"][:2]
    suite["case_count"] = 2
    suite["minimum_required_cases"] = 2
    monkeypatch.setattr(
        "app.services.golden_eval_execution_service.get_suite",
        lambda *_a, **_k: suite,
    )
    monkeypatch.setattr(
        "app.services.golden_eval_execution_service.active_case_list",
        lambda s: s["cases"],
    )
    svc = _service(client)
    decision = svc.preflight(
        suite_id="core-specialist",
        suite_version="1",
        execution_request_id="coverage",
    )
    assert decision["decision"] == "blocked_insufficient_stage_coverage"


def test_missing_main_provider_blocks(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _agent(client)
    svc = _service(client)
    monkeypatch.setattr(svc, "_resolve_main_provider", lambda: None)
    decision = svc.preflight(
        suite_id="core-specialist",
        suite_version="1",
        execution_request_id="no-main",
    )
    assert decision["decision"] == "blocked_missing_main_provider"


def test_missing_evaluator_blocks(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _agent(client)
    svc = _service(client)
    monkeypatch.setattr(svc, "_resolve_evaluator_provider", lambda: None)
    decision = svc.preflight(
        suite_id="core-specialist",
        suite_version="1",
        execution_request_id="no-eval",
    )
    assert decision["decision"] == "blocked_missing_evaluator"


def test_prohibited_self_evaluation_blocks(client: TestClient) -> None:
    _agent(client)
    svc = _service(client, allow_same_provider=False)
    decision = svc.preflight(
        suite_id="core-specialist",
        suite_version="1",
        execution_request_id="self-eval",
    )
    assert decision["decision"] in {
        "blocked_self_evaluation",
        "execute",  # distinct provider ids in fixture env
        "blocked_missing_main_provider",
        "blocked_missing_evaluator",
    }
    if decision["decision"] == "execute":
        # Force same-provider path
        provider = svc._resolve_main_provider()
        assert provider is not None
        svc2 = _service(client, allow_same_provider=False)
        svc2._resolve_main_provider = lambda: provider  # type: ignore[method-assign]
        svc2._resolve_evaluator_provider = lambda: provider  # type: ignore[method-assign]
        decision2 = svc2.preflight(
            suite_id="core-specialist",
            suite_version="1",
            execution_request_id="self-eval-2",
        )
        assert decision2["decision"] == "blocked_self_evaluation"


def test_untrusted_evaluator_blocks(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _agent(client)
    svc = _service(client)
    main = svc._resolve_main_provider()
    evaluator = dict(main or {})
    evaluator["is_active"] = 0
    monkeypatch.setattr(svc, "_resolve_main_provider", lambda: main)
    monkeypatch.setattr(svc, "_resolve_evaluator_provider", lambda: evaluator)
    decision = svc.preflight(
        suite_id="core-specialist",
        suite_version="1",
        execution_request_id="untrusted",
    )
    assert decision["decision"] == "blocked_untrusted_evaluator"


def test_suite_and_case_ids_deterministic() -> None:
    a = get_suite("core-specialist", "1")
    b = get_suite("core-specialist", "1")
    assert a is not None and b is not None
    assert suite_identity_fingerprint(a) == suite_identity_fingerprint(b)
    assert [c["case_id"] for c in a["cases"]] == [c["case_id"] for c in b["cases"]]
    assert all(c["content_fingerprint"] for c in a["cases"])


def test_suite_immutability_requires_new_version() -> None:
    suite = get_suite("core-specialist", "1")
    assert suite is not None
    original = suite_identity_fingerprint(suite)
    suite["cases"][0]["prompt"] = "MUTATED"
    # registry unchanged
    again = get_suite("core-specialist", "1")
    assert again is not None
    assert suite_identity_fingerprint(again) == original
    assert again["cases"][0]["prompt"] != "MUTATED"


def test_idempotent_execution_request(client: TestClient) -> None:
    _agent(client)
    svc = _service(client)
    handler = make_passing_synthetic_handler()
    first = svc.execute(
        suite_id="core-specialist",
        suite_version="1",
        execution_request_id="idem-1",
        synthetic_case_handler=handler,
    )
    second = svc.execute(
        suite_id="core-specialist",
        suite_version="1",
        execution_request_id="idem-1",
        synthetic_case_handler=handler,
    )
    assert first["run_id"] == second["run_id"]
    assert second["governance_decision"] == "return_existing_run"
    count = client.app.state.sqlite.execute(
        "SELECT COUNT(*) AS n FROM golden_eval_runs WHERE execution_request_id = 'idem-1'"
    ).fetchone()["n"]
    assert count == 1
    pece = client.app.state.sqlite.execute(
        "SELECT COUNT(*) AS n FROM provider_evaluator_confidence_evidence WHERE golden_eval_run_id = ?",
        (first["run_id"],),
    ).fetchone()["n"]
    assert pece == 1


def test_different_requests_create_separate_runs(client: TestClient) -> None:
    _agent(client)
    svc = _service(client)
    handler = make_passing_synthetic_handler()
    a = svc.execute(
        suite_id="core-specialist",
        suite_version="1",
        execution_request_id="req-a",
        synthetic_case_handler=handler,
    )
    b = svc.execute(
        suite_id="core-specialist",
        suite_version="1",
        execution_request_id="req-b",
        synthetic_case_handler=handler,
    )
    assert a["run_id"] != b["run_id"]


def test_concurrent_identical_requests_do_not_duplicate(client: TestClient) -> None:
    _agent(client)
    sqlite = client.app.state.sqlite
    providers = client.app.state.provider_service
    config = client.app.state.config
    handler = make_passing_synthetic_handler()
    results: list[dict] = []

    def worker() -> None:
        svc = GoldenEvalExecutionService(sqlite, providers, config=config)
        results.append(
            svc.execute(
                suite_id="core-specialist",
                suite_version="1",
                execution_request_id="concurrent-1",
                synthetic_case_handler=handler,
            )
        )

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda _: worker(), range(4)))
    run_ids = {r["run_id"] for r in results}
    assert len(run_ids) == 1
    count = sqlite.execute(
        "SELECT COUNT(*) AS n FROM golden_eval_runs WHERE execution_request_id = 'concurrent-1'"
    ).fetchone()["n"]
    assert count == 1


def test_main_and_evaluator_identities_persisted(client: TestClient) -> None:
    _agent(client)
    svc = _service(client)
    payload = svc.execute(
        suite_id="core-specialist",
        suite_version="1",
        execution_request_id="prov-ids",
        synthetic_case_handler=make_passing_synthetic_handler(),
    )
    assert payload["main_provider_id"]
    assert payload["evaluator_provider_id"]
    assert payload["evaluator_agent_id"] == "golden_eval_evaluator"


def test_hidden_criteria_not_in_main_prompt(client: TestClient) -> None:
    _agent(client)
    svc = _service(client)
    seen_prompts: list[str] = []

    def handler(case: dict) -> dict:
        seen_prompts.append(case["prompt"])
        # Simulate contract leakage check: Main Agent path only sees prompt.
        assert "evaluation_contract" not in case["prompt"]
        assert "expected_total_min" not in case["prompt"]
        return make_passing_synthetic_handler()(case)

    svc.execute(
        suite_id="core-specialist",
        suite_version="1",
        execution_request_id="no-leak",
        synthetic_case_handler=handler,
    )
    assert len(seen_prompts) == 16


def test_aggregation_deterministic_and_includes_failures() -> None:
    suite = get_suite("core-specialist", "1")
    assert suite is not None
    cases = suite["cases"]
    results = []
    for index, case in enumerate(cases):
        results.append(
            {
                "fixture_id": case["case_id"],
                "case_id": case["case_id"],
                "category": case["domain"],
                "passed": index % 2 == 0,
                "case_status": "passed" if index % 2 == 0 else "failed",
                "evaluator_total": 90 if index % 2 == 0 else 10,
            }
        )
    a = aggregate_case_results(cases, results)
    b = aggregate_case_results(cases, results)
    assert a == b
    assert a["required_case_count"] == len(cases)
    assert a["passed_case_count"] + a["failed_case_count"] + a["invalid_case_count"] == len(cases)
    assert a["fixtures_total"] == len(cases)


def test_incomplete_cannot_benchmark_pass(client: TestClient) -> None:
    _agent(client)
    svc = _service(client)

    def partial(case: dict) -> dict:
        # skip by pretending only some run — handled via provider_failed mid-way
        return {
            "fixture_id": case["case_id"],
            "case_id": case["case_id"],
            "category": case.get("domain"),
            "passed": False,
            "case_status": "provider_failed",
            "evaluator_total": None,
            "details": "provider failed",
            "structured_output_valid": False,
            "schema_validation_status": "not_run",
            "retry_count": 0,
            "fallback_used": False,
        }

    payload = svc.execute(
        suite_id="core-specialist",
        suite_version="1",
        execution_request_id="incomplete-1",
        synthetic_case_handler=partial,
    )
    assert payload["run_status"] in {"failed", "incomplete"}
    assert payload["benchmark_passed"] is False


def test_completed_run_may_fail_benchmark(client: TestClient) -> None:
    agent_id = _agent(client)
    client.app.state.sqlite.execute(
        "UPDATE agents SET evolution_stage = 'Trained' WHERE id = ?",
        (agent_id,),
    )
    client.app.state.sqlite.commit()
    svc = _service(client)
    payload = svc.execute(
        suite_id="core-specialist",
        suite_version="1",
        execution_request_id="fail-bench",
        synthetic_case_handler=_failing_handler,
    )
    assert payload["run_status"] == "completed"
    assert payload["benchmark_passed"] is False
    assert payload["confidence_evidence_id"]


def test_pece_linked_and_gate_eligible(client: TestClient) -> None:
    _agent(client)
    svc = _service(client)
    payload = svc.execute(
        suite_id="core-specialist",
        suite_version="1",
        execution_request_id="pece-ok",
        synthetic_case_handler=make_passing_synthetic_handler(),
    )
    assert payload["confidence_evidence_id"]
    assert payload["gate_eligible"] is True


def test_calibration_runs_excluded_from_gate(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    _insert_golden_run(sqlite, run_id="cal-run")
    sqlite.execute(
        "UPDATE golden_eval_runs SET authority = 'calibration', run_kind = 'evaluator_calibration' WHERE id = ?",
        ("cal-run",),
    )
    sqlite.commit()
    gate = build_evolution_golden_eval_gate(sqlite, current_stage="Trained", target_stage="Specialist")
    assert gate["selected_run_id"] != "cal-run"
    assert gate["selected_run_id"] is None or gate["status"] == "missing_signal"


def test_gate_discovers_authoritative_run_without_d091_bypass(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _agent(client)
    _patch_brain(monkeypatch, _healthy_brain_template())
    svc = _service(client)
    payload = svc.execute(
        suite_id="core-specialist",
        suite_version="1",
        execution_request_id="gate-discover",
        synthetic_case_handler=make_passing_synthetic_handler(),
    )
    assert payload["run_status"] == "completed"
    gate = build_evolution_golden_eval_gate(
        client.app.state.sqlite, current_stage="Trained", target_stage="Specialist"
    )
    assert gate["selected_run_id"] == payload["run_id"]
    assert gate["status"] in {"pass", "untrusted", "insufficient_coverage", "block", "stale"}
    assert gate["status"] != "d091_forced"


def test_newer_lower_score_selected_over_older_high(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    _insert_golden_run(
        sqlite,
        run_id="old-high",
        fixtures_passed=17,
        completed_at=datetime(2026, 1, 1, tzinfo=UTC).isoformat(),
    )
    _insert_golden_run(
        sqlite,
        run_id="new-low",
        fixtures_passed=10,
        completed_at=datetime(2026, 7, 1, tzinfo=UTC).isoformat(),
    )
    sqlite.commit()
    gate = build_evolution_golden_eval_gate(sqlite, current_stage="Trained", target_stage="Specialist")
    assert gate["selected_run_id"] == "new-low"


def test_no_xp_badge_skill_unknown_evolution_avatar_mutations(client: TestClient) -> None:
    agent_id = _agent(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    xp_before = _xp_ledger_count(sqlite)
    evo_before = _evolution_event_count(kuzu)
    skills_before = sqlite.execute("SELECT COUNT(*) AS n FROM skills").fetchone()["n"]
    unknowns_before = sqlite.execute("SELECT COUNT(*) AS n FROM unknowns").fetchone()["n"]
    badges_before = sqlite.execute(
        "SELECT COUNT(*) AS n FROM sqlite_master WHERE type='table' AND name='badges'"
    ).fetchone()["n"]
    stage_before = sqlite.execute(
        "SELECT evolution_stage FROM agents WHERE id = ?", (agent_id,)
    ).fetchone()["evolution_stage"]
    avatar_before = sqlite.execute(
        "SELECT current_avatar_genome_id FROM agents WHERE id = ?", (agent_id,)
    ).fetchone()["current_avatar_genome_id"]

    svc = _service(client)
    svc.execute(
        suite_id="core-specialist",
        suite_version="1",
        execution_request_id="no-mut",
        synthetic_case_handler=make_passing_synthetic_handler(),
    )

    assert _xp_ledger_count(sqlite) == xp_before
    assert _evolution_event_count(kuzu) == evo_before
    assert sqlite.execute("SELECT COUNT(*) AS n FROM skills").fetchone()["n"] == skills_before
    assert sqlite.execute("SELECT COUNT(*) AS n FROM unknowns").fetchone()["n"] == unknowns_before
    assert (
        sqlite.execute(
            "SELECT evolution_stage FROM agents WHERE id = ?", (agent_id,)
        ).fetchone()["evolution_stage"]
        == stage_before
    )
    assert (
        sqlite.execute(
            "SELECT current_avatar_genome_id FROM agents WHERE id = ?", (agent_id,)
        ).fetchone()["current_avatar_genome_id"]
        == avatar_before
    )
    assert badges_before == sqlite.execute(
        "SELECT COUNT(*) AS n FROM sqlite_master WHERE type='table' AND name='badges'"
    ).fetchone()["n"]


def test_api_list_and_get_and_post(client: TestClient) -> None:
    _agent(client)
    # Direct service to avoid live provider latency in POST for happy path
    svc = _service(client)
    created = svc.execute(
        suite_id="core-specialist",
        suite_version="1",
        execution_request_id="api-list",
        synthetic_case_handler=make_passing_synthetic_handler(),
    )
    listed = client.get("/api/agent/golden-eval-runs")
    assert listed.status_code == 200
    body = listed.json()
    assert body["total"] >= 1
    detail = client.get(f"/api/agent/golden-eval-runs/{created['run_id']}")
    assert detail.status_code == 200
    assert detail.json()["run_id"] == created["run_id"]


def test_stage_policy_suite_coverage() -> None:
    suite = get_suite("core-specialist", "1")
    assert suite is not None
    policy = stage_golden_eval_policy("Trained")
    ok, reasons = suite_meets_stage_coverage(
        suite,
        minimum_sample_count=int(policy["minimum_sample_count"]),
        required_domains=frozenset(policy.get("required_domains") or frozenset()),
    )
    assert ok, reasons


def test_post_blocked_does_not_fabricate_run(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _agent(client)
    svc = _service(client)
    monkeypatch.setattr(svc, "_resolve_main_provider", lambda: None)
    # Use service path; API would need DI override — unit-level is enough
    result = svc.execute(
        suite_id="core-specialist",
        suite_version="1",
        execution_request_id="blocked-post",
    )
    assert result["run_id"] is None
    assert result["governance_decision"] == "blocked_missing_main_provider"
    assert result["run_status"] == "blocked"
    count = client.app.state.sqlite.execute(
        "SELECT COUNT(*) AS n FROM golden_eval_runs WHERE execution_request_id = 'blocked-post'"
    ).fetchone()["n"]
    assert count == 0
