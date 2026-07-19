"""Adaptive Golden Eval remediation acceptance tests (D-096)."""

from __future__ import annotations

import asyncio
import json
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.services.agent_loop_service import AgentLoopService, MainAgentPromptContractError
from app.services.main_agent_context_service import compile_main_agent_system
from app.services.main_agent_prompt_contract_audit_service import (
    PromptAuditInput,
    audit_prompt_components,
)
from app.services.main_agent_response_contract_service import (
    ResponseContractValidationError,
    compile_main_agent_response_contract,
)
from tests.conftest import complete_origin


def _json_answer_contract_raw() -> dict:
    return {
        "expected_output_mode": "json",
        "required_fields": ["answer"],
        "optional_fields": [],
        "forbidden_fields": ["completion_score", "verdict"],
        "allow_extra_prose": False,
        "schema_identity": "task.answer.v1",
        "content_type": "application/json",
        "maximum_response_length": 400,
    }


def _json_answer_contract() -> dict:
    return _json_answer_contract_raw()


def test_response_contract_is_task_authoritative_and_deterministic() -> None:
    raw = _json_answer_contract_raw()
    first = compile_main_agent_response_contract(raw)
    second = compile_main_agent_response_contract(dict(reversed(list(raw.items()))))
    assert first.fingerprint == second.fingerprint
    assert "Required fields:\n- answer" in first.rendered
    assert "completion_score" in first.rendered
    assert "expected answer" not in first.rendered.lower()


@pytest.mark.parametrize(
    "forbidden_key",
    [
        "evaluator_schema",
        "evaluator_rubric",
        "truth_auditor_schema",
        "hidden_expected_answer",
        "golden_eval_answer",
        "evaluator_examples",
    ],
)
def test_response_contract_rejects_private_evaluation_fields(forbidden_key: str) -> None:
    with pytest.raises(ResponseContractValidationError):
        compile_main_agent_response_contract(
            {"expected_output_mode": "json", forbidden_key: {"answer": "private"}}
        )


def test_main_agent_context_order_puts_contract_before_lessons_and_skills() -> None:
    system = compile_main_agent_system(
        base_system="BASE",
        agent_name="Agent",
        response_contract_addon="RESPONSE CONTRACT\n\nOutput mode: JSON",
        learned_constraints_addon="LEARNED CONSTRAINTS\n\n- obey json",
        skill_system_addon="SKILLS",
    )
    assert (
        system.index("BASE")
        < system.index("RESPONSE CONTRACT")
        < system.index("LEARNED CONSTRAINTS")
        < system.index("SKILLS")
    )


def test_evaluator_schema_leak_is_detected_without_returning_raw_prompt() -> None:
    compiled = compile_main_agent_response_contract(_json_answer_contract_raw())
    result = audit_prompt_components(
        base_governance="main identity",
        response_contract=compiled,
        learned_constraints=(),
        selected_moves=(),
        task_text="Return the answer.",
        extra_components=(
            PromptAuditInput(
                role="system",
                component="evaluator_schema",
                content="completion_score instruction_following verdict",
            ),
        ),
        provider_output_mode="text",
    )
    assert result.decision == "evaluator_schema_leak"
    assert result.evaluator_content_present is True
    public = result.to_public_dict()
    assert all("content" not in item for item in public["message_roles"])
    assert "instruction_following" not in json.dumps(public)


def test_missing_response_contract_is_detected() -> None:
    result = audit_prompt_components(
        base_governance="main identity",
        response_contract=None,
        learned_constraints=(),
        selected_moves=(),
        task_text="Return the answer.",
    )
    assert result.decision == "missing_response_contract"


def test_move_instruction_conflict_detected_for_json_contract_and_yaml_move() -> None:
    compiled = compile_main_agent_response_contract(_json_answer_contract_raw())
    result = audit_prompt_components(
        base_governance="main identity",
        response_contract=compiled,
        learned_constraints=(),
        selected_moves=("Respond in YAML format only.",),
        task_text="Return the answer.",
    )
    assert result.decision == "move_instruction_conflict"


def test_output_mode_mismatch_detected() -> None:
    compiled = compile_main_agent_response_contract(
        {
            "expected_output_mode": "plain_text",
            "required_fields": [],
            "forbidden_fields": [],
        }
    )
    result = audit_prompt_components(
        base_governance="main identity",
        response_contract=compiled,
        learned_constraints=(),
        selected_moves=(),
        task_text="Return the answer.",
        provider_output_mode="json_object",
    )
    assert result.decision == "output_mode_mismatch"


def test_isolated_when_contract_and_components_are_clean() -> None:
    compiled = compile_main_agent_response_contract(_json_answer_contract_raw())
    result = audit_prompt_components(
        base_governance="main identity",
        response_contract=compiled,
        learned_constraints=("Return JSON with answer field.",),
        selected_moves=(),
        task_text="Return the answer.",
        provider_output_mode="text",
    )
    assert result.decision == "isolated"


def test_raw_main_output_is_persisted_without_rewriting(client: TestClient) -> None:
    complete_origin(client)
    raw = '{"completion_score":20,"verdict":"good"}'
    captured: list[list[dict[str, str]]] = []

    def _capture_chat(_provider, messages, **_kwargs):
        system = messages[0]["content"] if messages and messages[0].get("role") == "system" else ""
        if "Task Evaluator" in system:
            return json.dumps(
                {
                    "completion_score": 5,
                    "instruction_following": 5,
                    "factuality_score": 5,
                    "usefulness_score": 5,
                    "conciseness_score": 5,
                    "verdict": "severe_fail",
                }
            )
        if "Truth Auditor" in system:
            return json.dumps(
                {
                    "hallucination_detected": False,
                    "fake_source_detected": False,
                    "uncertainty_handled_correctly": True,
                    "penalty_xp": 0,
                    "unsupported_claims": [],
                }
            )
        if "Unknown Extractor" in system:
            return json.dumps({"unknowns": []})
        captured.append(messages)
        return raw

    with patch.object(
        client.app.state.provider_service,
        "chat_completion",
        side_effect=_capture_chat,
    ):
        result = asyncio.run(
            AgentLoopService(
                client.app.state.sqlite,
                client.app.state.kuzu,
                client.app.state.provider_service,
                config=client.app.state.config,
            ).submit_task(
                prompt="Return JSON with answer.",
                task_type="battle",
                difficulty="normal",
                domain="formatting",
                response_contract=_json_answer_contract(),
                require_response_contract=True,
            )
        )

    stored = client.app.state.sqlite.execute(
        "SELECT output FROM task_attempts WHERE task_id = ?", (result.task_id,)
    ).fetchone()
    assert result.output == raw
    assert stored["output"] == raw
    system = captured[0][0]["content"]
    assert "RESPONSE CONTRACT" in system
    if "LEARNED CONSTRAINTS" in system:
        assert system.index("RESPONSE CONTRACT") < system.index("LEARNED CONSTRAINTS")


def test_missing_required_contract_blocks_before_provider(client: TestClient) -> None:
    complete_origin(client)
    calls: list[str] = []

    with patch.object(
        client.app.state.provider_service,
        "chat_completion",
        side_effect=lambda *_a, **_k: calls.append("called") or "noop",
    ):
        with pytest.raises(MainAgentPromptContractError) as exc:
            asyncio.run(
                AgentLoopService(
                    client.app.state.sqlite,
                    client.app.state.kuzu,
                    client.app.state.provider_service,
                    config=client.app.state.config,
                ).submit_task(
                    prompt="Return JSON with answer.",
                    task_type="battle",
                    difficulty="normal",
                    domain="formatting",
                    require_response_contract=True,
                )
            )
    assert exc.value.decision == "missing_response_contract"
    assert calls == []


# --- D-096-4: Prompt/provider diagnosis ---

def test_d095_baseline_reports_missing_response_contract() -> None:
    import json
    from pathlib import Path

    path = Path(__file__).resolve().parents[2] / ".architect" / "d096_prompt_provider_diagnosis.json"
    if not path.is_file():
        import subprocess

        subprocess.run(
            ["backend/.venv/bin/python", "scripts/export_d096_prompt_provider_diagnosis.py"],
            check=True,
            cwd=path.parents[2],
        )
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["expected_output_mode_present"] is False
    assert "missing_response_contract" in payload["root_cause_classifications"]
    for battle in payload["probe_battles"]:
        assert battle["decision"] == "missing_response_contract"


def test_constant_output_stub_classified_separately() -> None:
    import json
    from pathlib import Path

    path = Path(__file__).resolve().parents[2] / ".architect" / "d096_prompt_provider_diagnosis.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("constant_output_stub_detected"):
        assert "provider_test_double_constant_output" in payload["root_cause_classifications"]
        assert payload["provider_capability_claim_permitted"] is False


def test_truth_auditor_schema_leak_detected() -> None:
    from app.services.main_agent_prompt_contract_audit_service import (
        PromptAuditInput,
        audit_prompt_components,
    )

    compiled = compile_main_agent_response_contract(_json_answer_contract_raw())
    result = audit_prompt_components(
        base_governance="main identity",
        response_contract=compiled,
        learned_constraints=(),
        selected_moves=(),
        task_text="Answer.",
        extra_components=(
            PromptAuditInput(
                role="system",
                component="truth_auditor_schema",
                content="hallucination_detected penalty_xp unsupported_claims",
            ),
        ),
    )
    assert result.decision == "truth_auditor_schema_leak"


def test_learned_constraint_conflict_detected() -> None:
    compiled = compile_main_agent_response_contract(_json_answer_contract_raw())
    result = audit_prompt_components(
        base_governance="main identity",
        response_contract=compiled,
        learned_constraints=("Respond in plain text only.",),
        selected_moves=(),
        task_text="Return JSON.",
    )
    assert result.decision == "learned_constraint_conflict"


# --- D-096-5: Behavior metrics ---

from app.services.remediation_behavior_metrics_service import (
    build_behavior_metrics,
    detect_evaluator_shape,
    measure_formatting_behavior,
)


def test_evaluator_shape_is_measured_as_formatting_failure() -> None:
    metrics = measure_formatting_behavior(
        '{"completion_score":20,"instruction_following":15,"verdict":"good"}',
        _json_answer_contract(),
    )
    assert metrics["evaluator_shape_detected"] is True
    assert metrics["response_mode_correct"] is False
    assert metrics["unexpected_field_count"] >= 2


def test_legitimate_task_requested_score_not_false_positive() -> None:
    contract = compile_main_agent_response_contract(
        {
            "expected_output_mode": "json",
            "required_fields": ["score"],
            "forbidden_fields": ["completion_score", "verdict"],
            "allow_extra_prose": False,
        }
    ).contract
    raw_contract = {
        "expected_output_mode": contract.expected_output_mode,
        "required_fields": list(contract.required_fields),
        "forbidden_fields": list(contract.forbidden_fields),
        "allow_extra_prose": contract.allow_extra_prose,
    }
    metrics = measure_formatting_behavior('{"score":7}', raw_contract)
    assert metrics["evaluator_shape_detected"] is False


def test_valid_json_formatting_passes() -> None:
    metrics = measure_formatting_behavior('{"answer":"ok"}', _json_answer_contract())
    assert metrics["valid_json"] is True
    assert metrics["required_field_present_count"] == 1


def test_missing_required_field_fails() -> None:
    metrics = measure_formatting_behavior('{"status":"x"}', _json_answer_contract())
    assert metrics["required_field_coverage"] < 1.0
    assert metrics["formatting_error_count"] >= 1


def test_extra_prose_is_counted() -> None:
    metrics = measure_formatting_behavior(
        '{"answer":"ok"} extra commentary',
        _json_answer_contract(),
    )
    assert metrics["extra_prose_count"] >= 1


def test_raw_response_unchanged_after_measurement() -> None:
    raw = '{"completion_score":1,"verdict":"bad","instruction_following":1}'
    before = raw
    measure_formatting_behavior(raw, _json_answer_contract())
    assert raw == before


def test_untrusted_evidence_cannot_produce_trusted_metrics(client: TestClient) -> None:
    metrics = build_behavior_metrics(
        raw_output='{"answer":"x"}',
        response_contract=_json_answer_contract(),
        pece_evaluator_decision="untrusted",
        pece_truth_decision="untrusted",
        truth_audit_required=True,
    )
    assert metrics["trust_status"] == "untrusted"


# --- D-096-6/7: Policy and taxonomy ---

from app.remediation.policy import ADAPTIVE_REMEDIATION_POLICY, get_remediation_policy
from app.remediation.taxonomy import formatting, simple_factual
from app.remediation.taxonomy import list_templates_for_wave
from app.golden_eval.suites import get_suite
from app.services.golden_eval_remediation_task_service import GoldenEvalRemediationTaskService


def test_adaptive_policy_limits_are_typed_and_deterministic() -> None:
    p = ADAPTIVE_REMEDIATION_POLICY
    assert p.foundation.minimum_tasks_per_category == 4
    assert p.transfer.minimum_trusted_success_ratio == 0.75
    assert p.target_holdout.minimum_trusted_success_ratio == 0.80
    assert p.maximum_total_tasks == 30
    assert p.maximum_wave_retries == 1
    assert get_remediation_policy("adaptive-remediation-v1").policy_version == "adaptive-remediation-v1"


def test_every_adaptive_template_has_response_contract_and_mode() -> None:
    for template in formatting.list_adaptive_templates():
        assert template.get("wave")
        assert template.get("expected_output_mode")
        assert template.get("response_contract")
        assert template.get("evaluation_contract")
    for template in simple_factual.list_adaptive_templates():
        assert template.get("wave")
        assert template.get("expected_output_mode")
        assert template.get("response_contract")


def test_foundation_transfer_holdout_templates_are_distinct() -> None:
    fmt = formatting.list_adaptive_templates()
    waves = {t["wave"] for t in fmt}
    assert waves >= {"foundation", "transfer", "target_holdout"}
    variant_ids = [t["variant_id"] for t in fmt]
    assert len(variant_ids) == len(set(variant_ids))


def test_golden_eval_overlap_rejected_for_adaptive(client: TestClient) -> None:
    suite = get_suite("core-specialist", "1")
    assert suite is not None
    gap = {"gap_id": "gap-fmt", "capability_category": "formatting", "domain": "formatting"}
    svc = GoldenEvalRemediationTaskService()
    accepted, rejected = svc.generate_tasks_for_gap(
        gap=gap,
        campaign_id="grc-test",
        suite=suite,
        minimum_tasks=1,
        maximum_tasks=20,
        wave="foundation",
        adaptive=True,
    )
    overlap_rejects = [r for r in rejected if r.get("reject_reason") == "golden_eval_content_overlap"]
    assert not overlap_rejects or len(accepted) > 0


# --- D-096-9: Adaptive campaign wave gates ---

from app.services.golden_eval_remediation_campaign_service import (
    GoldenEvalRemediationCampaignService,
)
from app.services.golden_eval_adaptive_campaign import compute_wave_category_progress
from tests.test_golden_eval_remediation import (
    _agent_id,
    _ge_service,
    _insert_failed_remediation_source_run,
    _remediation_service,
    make_executor,
)
from app.services.golden_eval_competency_gap_service import GoldenEvalCompetencyGapService


def _adaptive_service(client: TestClient) -> GoldenEvalRemediationCampaignService:
    from app.remediation.policy import ADAPTIVE_REMEDIATION_POLICY

    return GoldenEvalRemediationCampaignService(
        client.app.state.sqlite,
        config=client.app.state.config,
        golden_eval_execution=_ge_service(client),
        policy=ADAPTIVE_REMEDIATION_POLICY,
    )


def test_foundation_success_advances_wave_progress() -> None:
    policy = ADAPTIVE_REMEDIATION_POLICY
    tasks = [
        {
            "wave": "foundation",
            "taxonomy_category": "formatting",
            "variant_id": "a",
            "outcome_classification": "trusted_success",
        }
        for _ in range(4)
    ] + [
        {
            "wave": "foundation",
            "taxonomy_category": "simple_factual",
            "variant_id": "b",
            "outcome_classification": "trusted_success",
        }
        for _ in range(4)
    ]
    progress = compute_wave_category_progress(
        tasks=tasks, wave="foundation", wave_policy=policy.foundation
    )
    assert progress["wave_satisfied"] is True


def test_foundation_failure_blocks_wave_satisfaction() -> None:
    policy = ADAPTIVE_REMEDIATION_POLICY
    tasks = [
        {
            "wave": "foundation",
            "taxonomy_category": "formatting",
            "variant_id": f"v{i}",
            "outcome_classification": "trusted_failure",
        }
        for i in range(4)
    ]
    progress = compute_wave_category_progress(
        tasks=tasks, wave="foundation", wave_policy=policy.foundation
    )
    assert progress["wave_satisfied"] is False


def test_holdout_alone_does_not_imply_rerun_without_both_categories() -> None:
    policy = ADAPTIVE_REMEDIATION_POLICY
    tasks = [
        {
            "wave": "target_holdout",
            "taxonomy_category": "formatting",
            "variant_id": f"h{i}",
            "outcome_classification": "trusted_success",
        }
        for i in range(5)
    ]
    progress = compute_wave_category_progress(
        tasks=tasks, wave="target_holdout", wave_policy=policy.target_holdout
    )
    assert progress["wave_satisfied"] is False


def test_untrusted_result_blocks_wave_satisfaction() -> None:
    policy = ADAPTIVE_REMEDIATION_POLICY
    tasks = [
        {
            "wave": "transfer",
            "taxonomy_category": "formatting",
            "variant_id": "u1",
            "outcome_classification": "untrusted_result",
        },
        *[
            {
                "wave": "transfer",
                "taxonomy_category": "formatting",
                "variant_id": f"t{i}",
                "outcome_classification": "trusted_success",
            }
            for i in range(4)
        ],
    ]
    progress = compute_wave_category_progress(
        tasks=tasks, wave="transfer", wave_policy=policy.transfer
    )
    assert progress["wave_satisfied"] is False


def test_adaptive_campaign_reuses_campaign_completed_gaps(client: TestClient) -> None:
    _agent_id(client)
    run = _insert_failed_remediation_source_run(
        client, execution_request_id="d096-completed-gaps"
    )
    gap_svc = GoldenEvalCompetencyGapService(client.app.state.sqlite)
    for gap in gap_svc.list_gaps_for_run(source_run_id=run["run_id"]):
        gap_svc.update_gap_status(str(gap["gap_id"]), "campaign_completed")

    svc = _adaptive_service(client)
    result = svc.execute_campaign_sync(
        source_run_id=run["run_id"],
        campaign_request_id="d096-completed-gaps-campaign",
        battle_executor=make_executor("trusted_failure"),
        auto_rerun=False,
    )
    assert int(result.get("task_count") or 0) > 0


def test_adaptive_campaign_respects_task_cap(client: TestClient) -> None:
    _agent_id(client)
    run = _insert_failed_remediation_source_run(client, execution_request_id="d096-cap")
    svc = _adaptive_service(client)
    result = svc.execute_campaign_sync(
        source_run_id=run["run_id"],
        campaign_request_id="d096-cap-campaign",
        battle_executor=make_executor("trusted_failure"),
        auto_rerun=False,
    )
    assert result.get("campaign_id")
    assert int(result.get("task_count") or 0) <= ADAPTIVE_REMEDIATION_POLICY.maximum_total_tasks


def test_prompt_contract_audit_endpoint(client: TestClient) -> None:
    _agent_id(client)
    run = _insert_failed_remediation_source_run(client, execution_request_id="d096-audit")
    svc = _remediation_service(client)
    campaign = svc.execute_campaign_sync(
        source_run_id=run["run_id"],
        campaign_request_id="d096-audit-campaign",
        battle_executor=make_executor("trusted_success"),
        auto_rerun=False,
    )
    cid = campaign["campaign_id"]
    resp = client.get(f"/api/agent/golden-eval-remediation-campaigns/{cid}/prompt-contract-audit")
    assert resp.status_code == 200
    body = resp.json()
    assert body["campaign_id"] == cid
    assert "battle_audits" in body


def test_terminal_model_noncompliance_when_contract_delivered_with_evaluator_shape() -> None:
    from app.services.golden_eval_adaptive_campaign import classify_terminal_outcome

    decision = classify_terminal_outcome(
        policy=ADAPTIVE_REMEDIATION_POLICY,
        wave_progress={
            "foundation": {"wave_satisfied": False, "categories": {}},
        },
        prompt_contract_status="isolated",
        provider_capability_decision="",
        target_holdout_satisfied=False,
        rerun_eligible=False,
        behavior_delta={"behavior_improved": False},
        evaluator_shape_count=7,
        contract_delivery_status="delivered",
    )
    assert decision == "blocked_model_response_contract_noncompliance"


def test_terminal_blocked_prompt_contract_for_missing_contract() -> None:
    from app.services.golden_eval_adaptive_campaign import classify_terminal_outcome

    decision = classify_terminal_outcome(
        policy=ADAPTIVE_REMEDIATION_POLICY,
        wave_progress={},
        prompt_contract_status="missing_response_contract",
        provider_capability_decision="",
        target_holdout_satisfied=False,
        rerun_eligible=False,
        behavior_delta={"behavior_improved": False},
        evaluator_shape_count=0,
        contract_delivery_status="missing",
    )
    assert decision == "blocked_prompt_contract"


def test_terminal_blocked_contract_conflict() -> None:
    from app.services.golden_eval_adaptive_campaign import classify_terminal_outcome

    decision = classify_terminal_outcome(
        policy=ADAPTIVE_REMEDIATION_POLICY,
        wave_progress={},
        prompt_contract_status="learned_constraint_conflict",
        provider_capability_decision="",
        target_holdout_satisfied=False,
        rerun_eligible=False,
        behavior_delta={"behavior_improved": False},
        contract_delivery_status="conflict",
    )
    assert decision == "blocked_contract_conflict"


def test_executor_audits_from_metadata_not_unlinked_battle(client: TestClient) -> None:
    """D-096V: prompt audit must not depend on battle_task_id being written first."""
    import asyncio
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from app.services.golden_eval_remediation_campaign_service import (
        default_async_battle_executor,
    )

    _agent_id(client)
    fake_loop = SimpleNamespace(
        submit_task=AsyncMock(
            return_value=SimpleNamespace(
                task_id="task-d096v-audit",
                output='{"answer":"ok"}',
                selection_mode="autonomous",
            )
        )
    )
    svc = _adaptive_service(client)
    # classify_battle_outcome needs a real task row — stub it.
    svc.classify_battle_outcome = lambda **kwargs: {  # type: ignore[method-assign]
        "task_id": kwargs["task_id"],
        "outcome_classification": "trusted_success",
        "pece_evaluator_decision": "trusted",
        "pece_truth_decision": "trusted",
    }
    executor = default_async_battle_executor(fake_loop, svc)
    contract = {
        "expected_output_mode": "json",
        "required_fields": ["answer"],
        "optional_fields": [],
        "forbidden_fields": ["completion_score", "verdict"],
        "allow_extra_prose": False,
        "schema_identity": "d096v.test.v1",
        "content_type": "application/json",
        "maximum_response_length": 200,
    }
    outcome = asyncio.run(
        executor(
            'Reply with JSON {"answer":"ok"} only.',
            "formatting",
            "normal",
            {
                "origin": "golden_eval_remediation",
                "expected_output_contract": contract,
                "response_contract": contract,
                "require_response_contract": True,
                "response_contract_fingerprint": "test-fp",
                "truth_audit_required": False,
                "evaluation_contract": {},
            },
        )
    )
    assert outcome["prompt_audit_decision"] == "isolated"
    assert outcome["context_provenance"]["contract_delivery_status"] == "delivered"
    fake_loop.submit_task.assert_awaited_once()
    call_kwargs = fake_loop.submit_task.await_args.kwargs
    assert call_kwargs["require_response_contract"] is True
    assert call_kwargs["response_contract"]["expected_output_mode"] == "json"


def test_executor_preflight_blocks_missing_contract(client: TestClient) -> None:
    import asyncio
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    import pytest

    from app.services.agent_loop_service import MainAgentPromptContractError
    from app.services.golden_eval_remediation_campaign_service import (
        default_async_battle_executor,
    )

    fake_loop = SimpleNamespace(submit_task=AsyncMock())
    svc = _adaptive_service(client)
    executor = default_async_battle_executor(fake_loop, svc)
    with pytest.raises(MainAgentPromptContractError) as exc:
        asyncio.run(
            executor(
                "do something",
                "formatting",
                "normal",
                {
                    "require_response_contract": True,
                    "expected_output_contract": {},
                    "response_contract": {},
                },
            )
        )
    assert exc.value.decision == "missing_response_contract"
    fake_loop.submit_task.assert_not_awaited()

