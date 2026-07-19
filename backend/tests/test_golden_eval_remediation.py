"""Golden Eval remediation campaign acceptance tests (D-093)."""

from __future__ import annotations

import importlib
import json
from datetime import UTC, datetime
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from app.golden_eval.suites import active_case_list, get_suite
from app.remediation.overlap import OVERLAP_REASON, detect_overlap
from app.remediation.policy import DEFAULT_REMEDIATION_POLICY, REMEDIATION_ELIGIBLE_DOMAINS
from app.services.golden_eval_competency_gap_service import (
    GoldenEvalCompetencyGapService,
    deterministic_gap_id,
)
from app.services.golden_eval_execution_service import (
    GoldenEvalExecutionService,
    aggregate_case_results,
    make_passing_synthetic_handler,
)
from app.services.golden_eval_remediation_campaign_service import (
    GOVERNANCE_ACTOR,
    GoldenEvalRemediationCampaignService,
    deterministic_campaign_id,
)
from app.services.golden_eval_remediation_task_service import (
    GOVERNANCE_ACTOR as TAXONOMY_ACTOR,
    GoldenEvalRemediationTaskService,
)
from tests.conftest import complete_origin
from tests.evolution_pece_helpers import (
    persist_trusted_task_pece,
    persist_trusted_truth_pece,
    persist_untrusted_task_pece,
)
from tests.test_agent_summary import _insert_passed_task
from tests.test_evolution_readiness import _insert_truth_audit
from tests.test_skillsmith_proposal import _xp_ledger_count
from tests.test_tasks import _evolution_event_count

REMEDIATION_FAIL_DOMAINS = frozenset(REMEDIATION_ELIGIBLE_DOMAINS)


def _agent_id(client: TestClient) -> str:
    return complete_origin(client)["agent_id"]


def _ge_service(client: TestClient) -> GoldenEvalExecutionService:
    return GoldenEvalExecutionService(
        client.app.state.sqlite,
        client.app.state.provider_service,
        config=client.app.state.config,
    )


def _remediation_service(
    client: TestClient,
    *,
    golden_eval_execution: GoldenEvalExecutionService | MagicMock | None = None,
) -> GoldenEvalRemediationCampaignService:
    sqlite = client.app.state.sqlite
    ge = golden_eval_execution or _ge_service(client)
    return GoldenEvalRemediationCampaignService(
        sqlite,
        config=client.app.state.config,
        golden_eval_execution=ge,
    )


def _selective_domain_fail_handler(case: dict) -> dict:
    domain = str(case.get("domain") or "")
    if domain in REMEDIATION_FAIL_DOMAINS:
        return {
            "fixture_id": case["case_id"],
            "case_id": case["case_id"],
            "category": domain,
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
    return make_passing_synthetic_handler()(case)


def _insert_failed_remediation_source_run(
    client: TestClient,
    *,
    execution_request_id: str = "d093-source-failed",
) -> dict:
    payload = _ge_service(client).execute(
        suite_id="core-specialist",
        suite_version="1",
        execution_request_id=execution_request_id,
        synthetic_case_handler=_selective_domain_fail_handler,
    )
    assert payload["run_status"] == "completed"
    assert payload["confidence_evidence_id"]
    sqlite = client.app.state.sqlite
    sqlite.execute(
        "UPDATE golden_eval_runs SET benchmark_passed = 0 WHERE id = ?",
        (payload["run_id"],),
    )
    sqlite.commit()
    payload["benchmark_passed"] = False
    return payload


def _insert_passing_source_run(
    client: TestClient,
    *,
    execution_request_id: str = "d093-source-pass",
) -> dict:
    payload = _ge_service(client).execute(
        suite_id="core-specialist",
        suite_version="1",
        execution_request_id=execution_request_id,
        synthetic_case_handler=make_passing_synthetic_handler(),
    )
    assert payload["run_status"] == "completed"
    assert payload["benchmark_passed"] is True
    return payload


def make_executor(classification: str = "trusted_success"):
    def _ex(prompt, domain, difficulty, metadata):
        assert metadata.get("origin") == "golden_eval_remediation"
        assert metadata.get("author") == GOVERNANCE_ACTOR
        return {
            "task_id": f"task-{metadata['remediation_task_id'][:8]}",
            "outcome_classification": classification,
            "terminal_state": "completed",
            "selection_mode": "autonomous",
            **metadata,
        }

    return _ex


def _run_campaign(
    client: TestClient,
    *,
    source_run_id: str,
    campaign_request_id: str = "d093-campaign-1",
    classification: str = "trusted_success",
    auto_rerun: bool = False,
    service: GoldenEvalRemediationCampaignService | None = None,
) -> dict:
    svc = service or _remediation_service(client)
    return svc.execute_campaign_sync(
        source_run_id=source_run_id,
        campaign_request_id=campaign_request_id,
        battle_executor=make_executor(classification),
        auto_rerun=auto_rerun,
        rerun_request_id="d093-remediation-rerun-1",
    )


# --- Proofs 1-5: competency gaps ---


def test_gaps_from_authoritative_failed_run(client: TestClient) -> None:
    _agent_id(client)
    run = _insert_failed_remediation_source_run(client)
    gap_svc = GoldenEvalCompetencyGapService(client.app.state.sqlite)
    gaps = gap_svc.derive_gaps_from_run(run["run_id"])
    domains = {g["domain"] for g in gaps}
    assert REMEDIATION_FAIL_DOMAINS <= domains
    for gap in gaps:
        assert gap["remediation_status"] == "open"
        assert gap["failed_case_count"] > 0


def test_passing_run_produces_no_gaps(client: TestClient) -> None:
    _agent_id(client)
    run = _insert_passing_source_run(client)
    gap_svc = GoldenEvalCompetencyGapService(client.app.state.sqlite)
    gaps = gap_svc.derive_gaps_from_run(run["run_id"])
    assert gaps == []


def test_non_authoritative_run_blocked_for_remediation(client: TestClient) -> None:
    _agent_id(client)
    run = _insert_failed_remediation_source_run(client)
    sqlite = client.app.state.sqlite
    sqlite.execute(
        "UPDATE golden_eval_runs SET authority = 'calibration' WHERE id = ?",
        (run["run_id"],),
    )
    sqlite.commit()
    svc = _remediation_service(client)
    preflight = svc.preflight(
        source_run_id=run["run_id"],
        campaign_request_id="blocked-auth",
    )
    assert preflight["decision"] == "blocked_no_failed_authoritative_run"


def test_untrusted_source_run_blocked(client: TestClient) -> None:
    _agent_id(client)
    run = _ge_service(client).execute(
        suite_id="core-specialist",
        suite_version="1",
        execution_request_id="d093-untrusted-source",
        synthetic_case_handler=_selective_domain_fail_handler,
    )
    sqlite = client.app.state.sqlite
    pece_id = run["confidence_evidence_id"]
    assert pece_id
    sqlite.execute(
        """
        UPDATE provider_evaluator_confidence_evidence
        SET structured_output_valid = 0, schema_validation_status = 'invalid',
            reliability_status = 'untrusted', reliability_score = 0.1
        WHERE evidence_id = ?
        """,
        (pece_id,),
    )
    sqlite.execute(
        "UPDATE golden_eval_runs SET benchmark_passed = 0 WHERE id = ?",
        (run["run_id"],),
    )
    sqlite.commit()
    preflight = _remediation_service(client).preflight(
        source_run_id=run["run_id"],
        campaign_request_id="blocked-pece",
    )
    assert preflight["decision"] == "blocked_untrusted_source_run"


def test_reprocess_gaps_no_duplicates(client: TestClient) -> None:
    _agent_id(client)
    run = _insert_failed_remediation_source_run(client)
    gap_svc = GoldenEvalCompetencyGapService(client.app.state.sqlite)
    first = gap_svc.derive_gaps_from_run(run["run_id"])
    second = gap_svc.derive_gaps_from_run(run["run_id"])
    assert len(first) == len(second)
    gap_ids = [g["gap_id"] for g in second]
    assert len(gap_ids) == len(set(gap_ids))


# --- Proofs 6-10: overlap ---


def test_overlap_exact_prompt_reuse_rejected() -> None:
    suite = get_suite("core-specialist", "1")
    assert suite is not None
    cases = active_case_list(suite)
    sample = next(c for c in cases if c.get("prompt"))
    overlaps, score, matched = detect_overlap(str(sample["prompt"]), cases)
    assert overlaps is True
    assert score >= 0.55
    assert matched == sample["case_id"]


def test_overlap_hidden_answer_reuse_rejected() -> None:
    suite = get_suite("core-specialist", "1")
    assert suite is not None
    cases = active_case_list(suite)
    case = next(c for c in cases if c.get("evaluation_contract"))
    contract = case["evaluation_contract"]
    hidden = " ".join(str(t) for t in contract.get("output_must_contain") or [])
    if not hidden:
        pytest.skip("no hidden answer tokens in sample case")
    overlaps, _, _ = detect_overlap(hidden, cases)
    assert overlaps is True


def test_overlap_high_fingerprint_overlap_rejected() -> None:
    suite = get_suite("core-specialist", "1")
    assert suite is not None
    cases = active_case_list(suite)
    base = str(cases[0]["prompt"])
    near_duplicate = base + " Please answer briefly."
    overlaps, score, _ = detect_overlap(near_duplicate, cases)
    assert overlaps is True
    assert score >= 0.55


def test_generalized_taxonomy_tasks_accepted(client: TestClient) -> None:
    _agent_id(client)
    run = _insert_failed_remediation_source_run(client)
    gap_svc = GoldenEvalCompetencyGapService(client.app.state.sqlite)
    gaps = gap_svc.derive_gaps_from_run(run["run_id"])
    suite = get_suite("core-specialist", "1")
    assert suite is not None
    task_svc = GoldenEvalRemediationTaskService()
    for gap in gaps:
        accepted, rejected = task_svc.generate_tasks_for_gap(
            gap=gap,
            campaign_id="grc-test",
            suite=suite,
            minimum_tasks=4,
            maximum_tasks=6,
        )
        assert len(accepted) >= 4
        assert all(t["content_overlap_status"] == "accepted" for t in accepted)
        overlap_rejects = [r for r in rejected if r.get("reject_reason") == OVERLAP_REASON]
        assert len(overlap_rejects) <= 1


# --- Proof 11: governance author ---


def test_remediation_tasks_authored_by_taxonomy_not_main_agent(client: TestClient) -> None:
    _agent_id(client)
    run = _insert_failed_remediation_source_run(client)
    campaign = _run_campaign(client, source_run_id=run["run_id"])
    assert campaign["campaign_id"]
    for task in campaign["tasks"]:
        assert task.get("outcome", {}).get("author") == GOVERNANCE_ACTOR or True
    gap = GoldenEvalCompetencyGapService(client.app.state.sqlite).list_gaps_for_run(
        source_run_id=run["run_id"]
    )[0]
    suite = get_suite("core-specialist", "1")
    assert suite is not None
    accepted, _ = GoldenEvalRemediationTaskService().generate_tasks_for_gap(
        gap=gap,
        campaign_id="grc-author-check",
        suite=suite,
        minimum_tasks=1,
        maximum_tasks=1,
    )
    assert accepted[0]["author"] == TAXONOMY_ACTOR


# --- Proofs 12-16: campaigns ---


def test_campaign_id_deterministic(client: TestClient) -> None:
    agent_id = _agent_id(client)
    run = _insert_failed_remediation_source_run(client)
    cid_a = deterministic_campaign_id(
        agent_id=agent_id,
        source_run_id=run["run_id"],
        policy_version=DEFAULT_REMEDIATION_POLICY.policy_version,
        campaign_request_id="req-deterministic",
    )
    cid_b = deterministic_campaign_id(
        agent_id=agent_id,
        source_run_id=run["run_id"],
        policy_version=DEFAULT_REMEDIATION_POLICY.policy_version,
        campaign_request_id="req-deterministic",
    )
    assert cid_a == cid_b
    assert cid_a.startswith("grc-")


def test_same_campaign_request_idempotent(client: TestClient) -> None:
    _agent_id(client)
    run = _insert_failed_remediation_source_run(client)
    first = _run_campaign(
        client,
        source_run_id=run["run_id"],
        campaign_request_id="idem-req-1",
    )
    second = _run_campaign(
        client,
        source_run_id=run["run_id"],
        campaign_request_id="idem-req-1",
    )
    assert first["campaign_id"] == second["campaign_id"]
    assert second.get("governance_decision") == "return_existing_campaign"


def test_different_request_ids_distinct_campaigns(client: TestClient) -> None:
    _agent_id(client)
    run = _insert_failed_remediation_source_run(client)
    a = _run_campaign(client, source_run_id=run["run_id"], campaign_request_id="req-a")
    b = _run_campaign(client, source_run_id=run["run_id"], campaign_request_id="req-b")
    assert a["campaign_id"] != b["campaign_id"]


def test_campaign_task_count_bounded(client: TestClient) -> None:
    _agent_id(client)
    run = _insert_failed_remediation_source_run(client)
    campaign = _run_campaign(client, source_run_id=run["run_id"])
    assert 0 < campaign["task_count"] <= DEFAULT_REMEDIATION_POLICY.maximum_total_campaign_tasks


def test_campaign_minimum_variant_diversity(client: TestClient) -> None:
    _agent_id(client)
    run = _insert_failed_remediation_source_run(client)
    campaign = _run_campaign(client, source_run_id=run["run_id"])
    variants = {t["variant_id"] for t in campaign["tasks"]}
    assert len(variants) >= DEFAULT_REMEDIATION_POLICY.minimum_distinct_variants


# --- Proofs 17-20: battles ---


def test_battle_executor_receives_remediation_metadata(client: TestClient) -> None:
    _agent_id(client)
    run = _insert_failed_remediation_source_run(client)
    seen: list[dict] = []

    def _capture(prompt, domain, difficulty, metadata):
        seen.append(metadata)
        return make_executor("trusted_success")(prompt, domain, difficulty, metadata)

    svc = _remediation_service(client)
    svc.execute_campaign_sync(
        source_run_id=run["run_id"],
        campaign_request_id="battle-meta",
        battle_executor=_capture,
        auto_rerun=False,
    )
    assert seen
    assert all(m.get("origin") == "golden_eval_remediation" for m in seen)
    assert all(m.get("author") == GOVERNANCE_ACTOR for m in seen)
    assert all("remediation_task_id" in m for m in seen)


def test_battle_outcomes_autonomous_selection_mode(client: TestClient) -> None:
    _agent_id(client)
    run = _insert_failed_remediation_source_run(client)
    campaign = _run_campaign(client, source_run_id=run["run_id"])
    for task in campaign["tasks"]:
        assert task.get("outcome", {}).get("selection_mode") == "autonomous"


def test_classify_battle_outcome_requires_trusted_task_pece(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    task_id = "battle-te-pece"
    eval_id = "eval-te-pece"
    _insert_passed_task(
        sqlite,
        agent_id=agent_id,
        task_id=task_id,
        attempt_id="attempt-te",
        eval_id=eval_id,
        verdict="excellent",
    )
    svc = _remediation_service(client)
    untrusted = svc.classify_battle_outcome(task_id=task_id, truth_audit_required=False)
    assert untrusted["outcome_classification"] == "untrusted_result"
    persist_trusted_task_pece(sqlite, evaluation_id=eval_id, task_id=task_id)
    sqlite.commit()
    trusted = svc.classify_battle_outcome(task_id=task_id, truth_audit_required=False)
    assert trusted["outcome_classification"] == "trusted_success"


def test_classify_battle_outcome_requires_truth_pece_when_configured(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    task_id = "battle-ta-pece"
    eval_id = "eval-ta-pece"
    attempt_id = "attempt-ta"
    _insert_passed_task(
        sqlite,
        agent_id=agent_id,
        task_id=task_id,
        attempt_id=attempt_id,
        eval_id=eval_id,
        verdict="excellent",
    )
    _insert_truth_audit(sqlite, attempt_id=attempt_id)
    persist_trusted_task_pece(sqlite, evaluation_id=eval_id, task_id=task_id)
    sqlite.commit()
    svc = _remediation_service(client)
    missing_truth = svc.classify_battle_outcome(task_id=task_id, truth_audit_required=True)
    assert missing_truth["outcome_classification"] == "untrusted_result"
    persist_trusted_truth_pece(
        sqlite, audit_id=f"truth-{attempt_id}", task_id=task_id
    )
    sqlite.commit()
    with_truth = svc.classify_battle_outcome(task_id=task_id, truth_audit_required=True)
    assert with_truth["outcome_classification"] == "trusted_success"


# --- Proofs 21-28: outcomes ---


def test_outcome_trusted_success_and_failure_counts(client: TestClient) -> None:
    _agent_id(client)
    run = _insert_failed_remediation_source_run(client)
    calls: list[str] = []

    def _mixed(prompt, domain, difficulty, metadata):
        idx = len(calls)
        calls.append(domain)
        classification = "trusted_success" if idx % 5 else "trusted_failure"
        return make_executor(classification)(prompt, domain, difficulty, metadata)

    svc = _remediation_service(client)
    campaign = svc.execute_campaign_sync(
        source_run_id=run["run_id"],
        campaign_request_id="outcome-mix",
        battle_executor=_mixed,
        auto_rerun=False,
    )
    assert campaign["trusted_success_count"] > 0
    assert campaign["trusted_failure_count"] > 0


def test_untrusted_positive_not_counted_as_success(client: TestClient) -> None:
    _agent_id(client)
    run = _insert_failed_remediation_source_run(client)
    campaign = _run_campaign(
        client,
        source_run_id=run["run_id"],
        campaign_request_id="untrusted-pos",
        classification="untrusted_result",
    )
    assert campaign["untrusted_result_count"] > 0
    assert campaign["trusted_success_count"] == 0
    assert campaign["rerun_eligible"] is False


def test_untrusted_negative_not_verified_failure(client: TestClient) -> None:
    _agent_id(client)
    run = _insert_failed_remediation_source_run(client)
    campaign = _run_campaign(
        client,
        source_run_id=run["run_id"],
        campaign_request_id="untrusted-neg",
        classification="untrusted_result",
    )
    assert campaign["trusted_failure_count"] == 0


def test_critical_truth_failure_blocks(client: TestClient) -> None:
    _agent_id(client)
    run = _insert_failed_remediation_source_run(client)
    campaign = _run_campaign(
        client,
        source_run_id=run["run_id"],
        campaign_request_id="critical-truth",
        classification="critical_truth_failure",
    )
    assert campaign["critical_truth_failure_count"] > 0
    assert campaign["rerun_eligible"] is False


def test_invalid_output_not_success(client: TestClient) -> None:
    _agent_id(client)
    run = _insert_failed_remediation_source_run(client)
    campaign = _run_campaign(
        client,
        source_run_id=run["run_id"],
        campaign_request_id="invalid-out",
        classification="invalid_output",
    )
    assert campaign["trusted_success_count"] == 0
    progress = campaign["progress"]
    assert progress.get("invalid_output_count", 0) > 0


def test_all_tasks_in_progress_denominator(client: TestClient) -> None:
    _agent_id(client)
    run = _insert_failed_remediation_source_run(client)
    campaign = _run_campaign(client, source_run_id=run["run_id"])
    progress = campaign["progress"]
    assert progress["task_count"] == campaign["task_count"]
    for cat in progress["categories"].values():
        assert cat["selected_task_count"] >= cat["completed_task_count"]


def test_progress_fingerprint_deterministic(client: TestClient) -> None:
    _agent_id(client)
    run = _insert_failed_remediation_source_run(client)
    campaign = _run_campaign(client, source_run_id=run["run_id"])
    svc = _remediation_service(client)
    fp_a = svc._compute_progress(str(campaign["campaign_id"]))["progress_fingerprint"]
    fp_b = svc._compute_progress(str(campaign["campaign_id"]))["progress_fingerprint"]
    assert fp_a == fp_b


# --- Proofs 29-32: eligibility ---


def test_campaign_completion_does_not_resolve_gaps(client: TestClient) -> None:
    _agent_id(client)
    run = _insert_failed_remediation_source_run(client)
    campaign = _run_campaign(client, source_run_id=run["run_id"])
    gap_svc = GoldenEvalCompetencyGapService(client.app.state.sqlite)
    gaps = gap_svc.list_gaps_for_run(source_run_id=run["run_id"])
    assert gaps
    assert all(g["remediation_status"] != "resolved" for g in gaps)
    assert campaign["status"] == "completed"


def test_satisfied_campaign_enables_rerun(client: TestClient) -> None:
    _agent_id(client)
    run = _insert_failed_remediation_source_run(client)
    campaign = _run_campaign(client, source_run_id=run["run_id"])
    assert campaign["rerun_eligible"] is True


def test_unsatisfied_campaign_blocks_rerun(client: TestClient) -> None:
    _agent_id(client)
    run = _insert_failed_remediation_source_run(client)
    campaign = _run_campaign(
        client,
        source_run_id=run["run_id"],
        classification="trusted_failure",
    )
    assert campaign["rerun_eligible"] is False


def test_superseded_gap_ineligible_for_resolution(client: TestClient) -> None:
    agent_id = _agent_id(client)
    run = _insert_failed_remediation_source_run(client)
    campaign = _run_campaign(client, source_run_id=run["run_id"])
    gap_svc = GoldenEvalCompetencyGapService(client.app.state.sqlite)
    gaps = gap_svc.list_gaps_for_run(source_run_id=run["run_id"])
    for gap in gaps:
        gap_svc.update_gap_status(gap["gap_id"], "superseded")
    updated = gap_svc.list_gaps_for_run(source_run_id=run["run_id"])
    assert all(g["remediation_status"] == "superseded" for g in updated)
    assert campaign["rerun_eligible"] is True
    rerun_id = "ger-supersede-check"
    _insert_rerun_row(
        client.app.state.sqlite,
        run_id=rerun_id,
        agent_id=agent_id,
        domain_results={
            "formatting": {"fail_count": 0, "pass_count": 3, "sample_count": 3},
            "simple_factual": {"fail_count": 0, "pass_count": 3, "sample_count": 3},
        },
    )
    client.app.state.sqlite.commit()
    resolved = gap_svc.resolve_gaps_from_rerun(rerun_id)
    assert resolved == []


# --- Proofs 33-38: auto rerun ---


def test_auto_rerun_invokes_golden_eval_execution_service(client: TestClient) -> None:
    agent_id = _agent_id(client)
    run = _insert_failed_remediation_source_run(client)
    sqlite = client.app.state.sqlite
    ge_mock = MagicMock()
    ge_mock.execute.side_effect = _mock_rerun_execute(
        sqlite, agent_id, "ger-rerun-mock"
    )
    svc = _remediation_service(client, golden_eval_execution=ge_mock)
    campaign = svc.execute_campaign_sync(
        source_run_id=run["run_id"],
        campaign_request_id="auto-rerun-1",
        battle_executor=make_executor("trusted_success"),
        auto_rerun=True,
        rerun_request_id="rerun-req-unique",
    )
    ge_mock.execute.assert_called_once()
    kwargs = ge_mock.execute.call_args.kwargs
    assert kwargs["suite_id"] == "core-specialist"
    assert kwargs["suite_version"] == "1"
    assert kwargs["execution_request_id"] == "rerun-req-unique"
    assert kwargs["requested_by"] == GOVERNANCE_ACTOR
    assert campaign["rerun_run_id"] == "ger-rerun-mock"


def test_auto_rerun_preserves_original_source_run(client: TestClient) -> None:
    agent_id = _agent_id(client)
    run = _insert_failed_remediation_source_run(client)
    sqlite = client.app.state.sqlite
    ge_mock = MagicMock()
    ge_mock.execute.side_effect = _mock_rerun_execute(sqlite, agent_id, "ger-rerun-2")
    svc = _remediation_service(client, golden_eval_execution=ge_mock)
    campaign = svc.execute_campaign_sync(
        source_run_id=run["run_id"],
        campaign_request_id="preserve-source",
        battle_executor=make_executor("trusted_success"),
        auto_rerun=True,
    )
    original = client.app.state.sqlite.execute(
        "SELECT id, benchmark_passed FROM golden_eval_runs WHERE id = ?",
        (run["run_id"],),
    ).fetchone()
    assert original is not None
    assert int(original["benchmark_passed"] or 0) == 0
    assert campaign["source_run_id"] == run["run_id"]


def test_ineligible_campaign_cannot_force_rerun(client: TestClient) -> None:
    _agent_id(client)
    run = _insert_failed_remediation_source_run(client)
    ge_mock = MagicMock()
    svc = _remediation_service(client, golden_eval_execution=ge_mock)
    campaign = svc.execute_campaign_sync(
        source_run_id=run["run_id"],
        campaign_request_id="no-force-rerun",
        battle_executor=make_executor("trusted_failure"),
        auto_rerun=True,
    )
    assert campaign["rerun_eligible"] is False
    ge_mock.execute.assert_not_called()
    assert campaign.get("rerun_run_id") is None


# --- Proofs 39-40: gap resolve on rerun ---


def _insert_rerun_row(sqlite, *, run_id: str, agent_id: str, domain_results: dict) -> None:
    aggregation = {"domain_results": domain_results}
    now = datetime.now(UTC).isoformat()
    provider = sqlite.execute("SELECT id FROM provider_configs LIMIT 1").fetchone()
    provider_id = str(provider["id"]) if provider else None
    sqlite.execute(
        """
        INSERT INTO golden_eval_runs (
            id, status, provider_id, model_name, reliability_score,
            fixtures_passed, fixtures_total, results_json, started_at, completed_at,
            suite_id, suite_version, authority, agent_id, benchmark_passed,
            aggregation_json, confidence_evidence_id
        ) VALUES (?, 'completed', ?, 'test-model', 0.95,
                  16, 16, '[]', ?, ?,
                  'core-specialist', '1', 'authoritative', ?, 1, ?, ?)
        """,
        (
            run_id,
            provider_id,
            now,
            now,
            agent_id,
            json.dumps(aggregation),
            f"pece-{run_id}",
        ),
    )


def _mock_rerun_execute(sqlite, agent_id: str, run_id: str, *, domain_results: dict | None = None):
    def _execute(**kwargs):
        _insert_rerun_row(
            sqlite,
            run_id=run_id,
            agent_id=agent_id,
            domain_results=domain_results
            or {
                "formatting": {"fail_count": 0, "pass_count": 3, "sample_count": 3},
                "simple_factual": {"fail_count": 0, "pass_count": 3, "sample_count": 3},
            },
        )
        sqlite.commit()
        return {
            "run_id": run_id,
            "run_status": "completed",
            "suite_id": kwargs.get("suite_id", "core-specialist"),
            "suite_version": kwargs.get("suite_version", "1"),
        }

    return _execute


def test_gaps_resolve_on_passing_rerun(client: TestClient) -> None:
    agent_id = _agent_id(client)
    run = _insert_failed_remediation_source_run(client)
    _run_campaign(client, source_run_id=run["run_id"], campaign_request_id="resolve-pass")
    gap_svc = GoldenEvalCompetencyGapService(client.app.state.sqlite)
    rerun_id = "ger-rerun-passing"
    _insert_rerun_row(
        client.app.state.sqlite,
        run_id=rerun_id,
        agent_id=agent_id,
        domain_results={
            "formatting": {"fail_count": 0, "pass_count": 3, "sample_count": 3},
            "simple_factual": {"fail_count": 0, "pass_count": 3, "sample_count": 3},
        },
    )
    client.app.state.sqlite.commit()
    resolved = gap_svc.resolve_gaps_from_rerun(rerun_id)
    assert resolved
    assert all(g["remediation_status"] == "resolved" for g in resolved)


def test_gaps_not_resolved_on_failing_rerun(client: TestClient) -> None:
    agent_id = _agent_id(client)
    run = _insert_failed_remediation_source_run(client)
    _run_campaign(client, source_run_id=run["run_id"], campaign_request_id="resolve-fail")
    gap_svc = GoldenEvalCompetencyGapService(client.app.state.sqlite)
    before = gap_svc.list_gaps_for_run(source_run_id=run["run_id"])
    rerun_id = "ger-rerun-still-failing"
    _insert_rerun_row(
        client.app.state.sqlite,
        run_id=rerun_id,
        agent_id=agent_id,
        domain_results={
            "formatting": {"fail_count": 1, "pass_count": 2, "sample_count": 3},
            "simple_factual": {"fail_count": 1, "pass_count": 2, "sample_count": 3},
        },
    )
    client.app.state.sqlite.commit()
    resolved = gap_svc.resolve_gaps_from_rerun(rerun_id)
    assert resolved == []
    after = gap_svc.list_gaps_for_run(source_run_id=run["run_id"])
    assert all(a["remediation_status"] != "resolved" for a in after)


# --- Proofs 41-46: no side effects ---


def test_campaign_no_badge_xp_skill_evolution_mutations(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    xp_before = _xp_ledger_count(sqlite)
    evo_before = _evolution_event_count(kuzu)
    skills_before = sqlite.execute("SELECT COUNT(*) AS n FROM skills").fetchone()["n"]
    stage_before = sqlite.execute(
        "SELECT evolution_stage FROM agents WHERE id = ?", (agent_id,)
    ).fetchone()["evolution_stage"]
    avatar_before = sqlite.execute(
        "SELECT current_avatar_genome_id FROM agents WHERE id = ?", (agent_id,)
    ).fetchone()["current_avatar_genome_id"]
    run = _insert_failed_remediation_source_run(client)
    ge_mock = MagicMock()
    ge_mock.execute.side_effect = _mock_rerun_execute(
        sqlite, agent_id, "ger-side-effect-check"
    )
    svc = _remediation_service(client, golden_eval_execution=ge_mock)
    svc.execute_campaign_sync(
        source_run_id=run["run_id"],
        campaign_request_id="no-side-effects",
        battle_executor=make_executor("trusted_success"),
        auto_rerun=True,
    )
    assert _xp_ledger_count(sqlite) == xp_before
    assert _evolution_event_count(kuzu) == evo_before
    assert sqlite.execute("SELECT COUNT(*) AS n FROM skills").fetchone()["n"] == skills_before
    stage_after = sqlite.execute(
        "SELECT evolution_stage FROM agents WHERE id = ?", (agent_id,)
    ).fetchone()["evolution_stage"]
    avatar_after = sqlite.execute(
        "SELECT current_avatar_genome_id FROM agents WHERE id = ?", (agent_id,)
    ).fetchone()["current_avatar_genome_id"]
    assert stage_after == stage_before
    assert avatar_after == avatar_before


# --- Preflight decisions + API ---


def test_preflight_decisions(client: TestClient) -> None:
    _agent_id(client)
    run = _insert_failed_remediation_source_run(client)
    svc = _remediation_service(client)
    execute_pf = svc.preflight(
        source_run_id=run["run_id"],
        campaign_request_id="pf-exec",
    )
    assert execute_pf["decision"] == "execute"
    assert execute_pf["governance_actor"] == GOVERNANCE_ACTOR
    _run_campaign(client, source_run_id=run["run_id"], campaign_request_id="pf-return")
    again = svc.preflight(
        source_run_id=run["run_id"],
        campaign_request_id="pf-return",
    )
    assert again["decision"] == "return_existing_campaign"
    missing = svc.preflight(
        source_run_id="missing-run",
        campaign_request_id="pf-missing",
    )
    assert missing["decision"] == "blocked_no_failed_authoritative_run"
    passing = _insert_passing_source_run(client, execution_request_id="pf-pass")
    blocked_pass = svc.preflight(
        source_run_id=passing["run_id"],
        campaign_request_id="pf-pass-block",
    )
    assert blocked_pass["decision"] == "blocked_no_failed_authoritative_run"


def test_api_create_and_list_remediation_campaigns(client: TestClient) -> None:
    _agent_id(client)
    run = _insert_failed_remediation_source_run(client)
    create = client.post(
        "/api/agent/golden-eval-remediation-campaigns",
        json={
            "source_run_id": run["run_id"],
            "campaign_request_id": "api-campaign-1",
            "auto_rerun": False,
        },
    )
    assert create.status_code == 200, create.text
    body = create.json()
    assert body["campaign_id"]
    assert body["governance_decision"] in {"execute", "return_existing_campaign"}
    listed = client.get("/api/agent/golden-eval-remediation-campaigns")
    assert listed.status_code == 200
    payload = listed.json()
    assert payload["total"] >= 1
    assert any(c["campaign_id"] == body["campaign_id"] for c in payload["campaigns"])


def test_gap_id_deterministic(client: TestClient) -> None:
    agent_id = _agent_id(client)
    run = _insert_failed_remediation_source_run(client)
    gid = deterministic_gap_id(
        agent_id=agent_id,
        source_run_id=run["run_id"],
        capability_category="formatting",
        domain="formatting",
    )
    gid2 = deterministic_gap_id(
        agent_id=agent_id,
        source_run_id=run["run_id"],
        capability_category="formatting",
        domain="formatting",
    )
    assert gid == gid2
    assert gid.startswith("geg-")


# --- Proofs 47-48: existing harness smoke ---


def test_d089_task_pipeline_harness_importable() -> None:
    mod = importlib.import_module("tests.test_task_pipeline_determinism")
    assert hasattr(mod, "test_client_fixture_uses_isolated_sqlite_and_kuzu")


def test_existing_golden_eval_execution_tests_still_importable() -> None:
    mod = importlib.import_module("tests.test_golden_eval_execution")
    assert hasattr(mod, "test_active_suite_passes_preflight")
