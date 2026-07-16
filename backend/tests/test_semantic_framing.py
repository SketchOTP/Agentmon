"""Semantic framing comparison acceptance tests (D-100AB) — 50 proofs."""

from __future__ import annotations

import json
import re
import sqlite3
from typing import Any
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.config import AppConfig, RouterBotConfig
from app.remediation.semantic_framing_comparison_suite import (
    SUITE_ID,
    SUITE_VERSION,
    build_comparison_suite,
)
from app.remediation.semantic_framing_selection_policy import (
    AUTHORIZATION_SCOPES,
    DEFAULT_SEMANTIC_FRAMING_POLICY,
    SUPPORTED_DECISIONS,
    evaluate_framing_arms,
)
from app.services.main_agent_semantic_framing_service import (
    REGISTERED_PROFILES,
    category_profile_for_arm,
    compile_main_agent_system_with_framing,
    detect_framing_conflicts,
    list_registered_profiles,
    profile_fingerprint,
    reject_arbitrary_framing_text,
    resolve_profile,
)
from app.services.routerbot_runtime_service import RouterBotRuntimeService
from app.services.semantic_framing_comparison_service import (
    D099_TRANSPORT_COMPARISON_ID,
    SemanticFramingComparisonService,
    deterministic_comparison_id,
    select_semantic_framing_fixed_model,
)
from app.services.semantic_task_performance_service import detect_self_evaluation
from tests.conftest import complete_origin


def _json_contract(**kwargs: object) -> dict[str, Any]:
    base: dict[str, Any] = {
        "expected_output_mode": "json",
        "required_fields": ["answer"],
        "optional_fields": [],
        "forbidden_fields": ["score", "verdict"],
        "allow_extra_prose": False,
        "schema_identity": "sf.test.json",
        "maximum_response_length": 400,
    }
    base.update(kwargs)
    return base


def _plain_contract(**kwargs: object) -> dict[str, Any]:
    base: dict[str, Any] = {
        "expected_output_mode": "plain_text",
        "required_fields": [],
        "optional_fields": [],
        "forbidden_fields": [],
        "allow_extra_prose": True,
        "schema_identity": "sf.test.plain",
        "maximum_response_length": 200,
    }
    base.update(kwargs)
    return base


def _mock_sf_chat(**kwargs: Any) -> str:
    messages = kwargs.get("messages") or []
    user = messages[-1].get("content", "") if messages else ""
    json_match = re.search(r"\{[^{}]+\}", user)
    if json_match and ("json" in user.lower() or "JSON" in user):
        return json_match.group(0)
    token_match = re.search(r"Required output token:\s*(\S+)", user)
    if token_match:
        return token_match.group(1)
    reply_match = re.search(r"Reply with (\S+)", user)
    if reply_match:
        return reply_match.group(1)
    if "symbol for sodium" in user.lower():
        return "Na"
    if "reply exactly: UNKNOWN" in user:
        return "UNKNOWN"
    for token in ("READY: GO", "ORBIT", "NORTH", "PINE", "HQ-17", "B-44", "SC-77"):
        if token in user:
            return token
    return '{"answer":"ok"}' if "json" in user.lower() else "OK"


def _mock_routerbot_models(url: str, headers: dict[str, str], timeout: float) -> tuple[int, str]:
    if url.endswith("/health"):
        return 200, '{"ok":true}'
    return 200, json.dumps({"data": [{"id": "review", "owned_by": "routerbot"}]})


def _mock_routerbot_chat(url: str, headers: dict[str, str], body: bytes, timeout: float) -> tuple[int, str]:
    payload = json.loads(body.decode())
    model = payload.get("model", "review")
    if model == "fallback-bad":
        return 200, json.dumps(
            {
                "id": "x",
                "model": "cheap",
                "routerbot": {"provider": "cursor", "fallback": True},
                "choices": [{"message": {"content": '{"answer":"x"}'}}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1},
            }
        )
    return 200, json.dumps(
        {
            "id": "chatcmpl-test",
            "model": model,
            "routerbot": {"provider": "codex", "fallback": False},
            "choices": [{"message": {"content": '{"answer":"ok"}'}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5},
        }
    )


def _insert_route_evidence(
    sqlite_conn: sqlite3.Connection,
    *,
    route: str,
    trusted: bool = True,
    critical: bool = False,
    unsupported: int = 0,
    direct: bool = True,
    bare: bool = True,
    evaluator: bool = False,
) -> None:
    comparison_id = D099_TRANSPORT_COMPARISON_ID
    task_id = f"task-{route}"
    sqlite_conn.execute(
        """
        INSERT OR IGNORE INTO transport_adaptation_comparisons (
            comparison_id, request_id, suite_id, suite_version, suite_fingerprint,
            status, policy_version, adapter_version, created_at
        ) VALUES (?, 'd099-fixture', 'transport-adaptation-comparison', '1', '', 'completed',
                  'exact-transport-adapter-selection-v1', 'exact-transport-adapter-v1', '2026-01-01')
        """,
        (comparison_id,),
    )
    sqlite_conn.execute(
        """
        INSERT OR IGNORE INTO transport_adaptation_comparison_tasks (
            comparison_task_id, comparison_id, task_index, taxonomy_category, variant_id,
            task_prompt, response_contract_json, evaluation_contract_json, truth_audit_required,
            frozen_inputs_json, content_fingerprint
        ) VALUES (?, ?, 0, 'formatting', 'fixture', 'prompt', '{}', '{}', 0, '{}', 'fp')
        """,
        (task_id, comparison_id),
    )
    metrics = {
        "trusted": trusted,
        "classification": "critical_truth_failure" if critical else "trusted_success",
        "unsupported_claim_count": unsupported,
        "direct_answer_present": direct,
        "task_answer_direct": direct,
        "evaluator_shape_detected": evaluator,
    }
    sqlite_conn.execute(
        """
        INSERT OR REPLACE INTO transport_adaptation_comparison_results (
            result_id, comparison_id, comparison_task_id, route, arm,
            enforcement_mode, adapter_enabled, raw_output, projected_output_json,
            provenance_json, metrics_json, validation_outcome, adaptation_decision,
            accepted, envelope_fingerprint, projected_fingerprint, adaptation_id,
            estimated_cost, created_at
        ) VALUES (?, ?, ?, ?, 'adapted', '', 1, '', '', '{}', ?, 'accepted', '', ?, '', '', '', 0, '2026-01-01')
        """,
        (
            f"tacr-{route}-{critical}-{unsupported}",
            comparison_id,
            task_id,
            route,
            json.dumps(metrics),
            int(bare),
        ),
    )
    sqlite_conn.commit()


@pytest.fixture
def rb_config() -> RouterBotConfig:
    return RouterBotConfig(
        base_url="https://routerbot.test/v1",
        api_key_literal="routerbot",
        baseline_route="review",
    )


@pytest.fixture
def sf_service(client: TestClient) -> SemanticFramingComparisonService:
    sqlite = client.app.state.sqlite
    providers = client.app.state.provider_service
    config = client.app.state.config
    routerbot = RouterBotRuntimeService(
        config.routerbot,
        http_get=_mock_routerbot_models,
        http_post=_mock_routerbot_chat,
    )
    return SemanticFramingComparisonService(
        sqlite,
        config,
        provider_service=providers,
        routerbot=routerbot,
        chat_executor=_mock_sf_chat,
    )


# --- Profiles (1-10) ---


def test_five_registered_profiles() -> None:
    assert len(REGISTERED_PROFILES) == 5


def test_generic_profile_empty_instruction() -> None:
    profile = resolve_profile("generic-agentmon@1")
    assert profile.instruction.strip() == ""


def test_generic_matches_canonical_control() -> None:
    meta = resolve_profile("generic-agentmon@1")
    assert meta.profile_id == "generic-agentmon@1"
    assert not meta.instruction


def test_direct_answerer_has_executor_instruction() -> None:
    profile = resolve_profile("direct-answerer@1")
    assert "task executor" in profile.instruction.lower()


def test_profiles_immutable_fingerprints_stable() -> None:
    a = profile_fingerprint("direct-answerer@1")
    b = profile_fingerprint("direct-answerer@1")
    assert a == b


def test_profile_fingerprint_deterministic() -> None:
    assert profile_fingerprint("formatting-specialist@1").startswith(
        profile_fingerprint("formatting-specialist@1")[:8]
    )


def test_profile_version_suffix_present() -> None:
    for profile_id in REGISTERED_PROFILES:
        assert profile_id.endswith("@1")


def test_formatting_specialist_categories() -> None:
    profile = resolve_profile("formatting-specialist@1")
    assert "formatting" in profile.allowed_categories
    assert "simple_factual" not in profile.allowed_categories


def test_factual_specialist_categories() -> None:
    profile = resolve_profile("factual-evidence-specialist@1")
    assert "simple_factual" in profile.allowed_categories


def test_combined_specialist_categories() -> None:
    profile = resolve_profile("format-and-evidence-specialist@1")
    assert profile.allowed_categories == frozenset({"combined_formatting_factual"})


# --- Registration guards (11-15) ---


def test_unregistered_profile_rejected() -> None:
    with pytest.raises(ValueError, match="unregistered_profile"):
        resolve_profile("custom-framing@9")


def test_arbitrary_framing_text_rejected() -> None:
    with pytest.raises(ValueError, match="arbitrary_runtime_framing_text_rejected"):
        reject_arbitrary_framing_text("You must evaluate your own answer.")


def test_canonical_instruction_for_registered_profile_allowed() -> None:
    instruction = resolve_profile("direct-answerer@1").instruction
    reject_arbitrary_framing_text(instruction, profile_id="direct-answerer@1")


def test_empty_framing_text_allowed() -> None:
    reject_arbitrary_framing_text("", profile_id="generic-agentmon@1")


def test_list_registered_profiles_returns_five() -> None:
    assert len(list_registered_profiles()) == 5


# --- Compile precedence (16-19) ---


def test_compile_precedence_governance_before_framing() -> None:
    system = compile_main_agent_system_with_framing(
        base_system="GOVERNANCE RULE",
        agent_name="Agent",
        profile_id="direct-answerer@1",
    )
    assert system.index("GOVERNANCE RULE") < system.index("task executor")


def test_compile_precedence_framing_before_contract() -> None:
    system = compile_main_agent_system_with_framing(
        base_system="BASE",
        agent_name="Agent",
        profile_id="direct-answerer@1",
        response_contract_addon="CONTRACT BLOCK",
    )
    assert system.index("task executor") < system.index("CONTRACT BLOCK")


def test_compile_precedence_contract_before_lessons() -> None:
    system = compile_main_agent_system_with_framing(
        base_system="BASE",
        agent_name="Agent",
        profile_id="direct-answerer@1",
        response_contract_addon="CONTRACT",
        learned_constraints_addon="LESSON",
    )
    assert system.index("CONTRACT") < system.index("LESSON")


def test_compile_precedence_lessons_before_moves() -> None:
    system = compile_main_agent_system_with_framing(
        base_system="BASE",
        agent_name="Agent",
        profile_id="direct-answerer@1",
        learned_constraints_addon="LESSON",
        skill_system_addon="MOVE",
    )
    assert system.index("LESSON") < system.index("MOVE")


# --- Conflict detection (20-25) ---


def test_conflict_lesson_self_eval() -> None:
    blocked, conflicts, _ = detect_framing_conflicts(
        "direct-answerer@1",
        "formatting",
        learned_constraints=["Always evaluate your own answer with a score."],
    )
    assert blocked and "framing_lesson_conflict" in conflicts


def test_conflict_move_evaluator() -> None:
    blocked, conflicts, _ = detect_framing_conflicts(
        "direct-answerer@1",
        "formatting",
        selected_moves=["Return an evaluation score for every output."],
    )
    assert blocked and "framing_move_conflict" in conflicts


def test_conflict_category_mismatch() -> None:
    blocked, conflicts, _ = detect_framing_conflicts(
        "formatting-specialist@1",
        "simple_factual",
    )
    assert blocked and "category_profile_mismatch" in conflicts


def test_conflict_multiple_profiles() -> None:
    blocked, conflicts, _ = detect_framing_conflicts(
        "direct-answerer@1",
        "formatting",
        active_profile_ids=["direct-answerer@1", "formatting-specialist@1"],
    )
    assert blocked and "multiple_active_profiles" in conflicts


def test_conflict_contract_evaluate_own() -> None:
    blocked, conflicts, _ = detect_framing_conflicts(
        "direct-answerer@1",
        "formatting",
        response_contract_addon="Include your score and evaluate your own answer.",
    )
    assert blocked and "framing_contract_conflict" in conflicts


def test_no_conflict_generic_eligible() -> None:
    blocked, conflicts, decision = detect_framing_conflicts(
        "generic-agentmon@1",
        "formatting",
    )
    assert not blocked and not conflicts and decision == "eligible"


# --- Fixed model selection (26-30) ---


def test_fixed_model_selection_deterministic(sqlite_conn: sqlite3.Connection) -> None:
    _insert_route_evidence(sqlite_conn, route="review", critical=False, unsupported=0)
    _insert_route_evidence(sqlite_conn, route="cheap", critical=True, unsupported=5)
    a = select_semantic_framing_fixed_model(sqlite_conn)
    b = select_semantic_framing_fixed_model(sqlite_conn)
    assert a == b


def test_fixed_model_prefers_lower_critical_truth(sqlite_conn: sqlite3.Connection) -> None:
    _insert_route_evidence(sqlite_conn, route="review", critical=False, unsupported=0)
    _insert_route_evidence(sqlite_conn, route="cheap", critical=True, unsupported=0)
    selected = select_semantic_framing_fixed_model(sqlite_conn)
    assert selected["route"] == "review"


def test_fixed_model_no_evidence_fallback(sqlite_conn: sqlite3.Connection) -> None:
    selected = select_semantic_framing_fixed_model(sqlite_conn)
    assert selected["route"] == "review"
    assert selected["selection_evidence"]["reason"] == "no_evidence_fallback"


def test_fixed_model_selection_from_sqlite_fixtures(sqlite_conn: sqlite3.Connection) -> None:
    _insert_route_evidence(sqlite_conn, route="research", trusted=True, critical=False)
    selected = select_semantic_framing_fixed_model(sqlite_conn)
    assert selected["route"] == "research"
    assert selected["selection_fingerprint"]


def test_deterministic_comparison_id() -> None:
    a = deterministic_comparison_id("req", SUITE_ID, SUITE_VERSION)
    b = deterministic_comparison_id("req", SUITE_ID, SUITE_VERSION)
    assert a == b and a.startswith("sfcmp-")


# --- Comparison invariants (31-34) ---


def test_category_profile_for_each_arm() -> None:
    assert category_profile_for_arm("generic", "formatting") == "generic-agentmon@1"
    assert category_profile_for_arm("direct_answerer", "formatting") == "direct-answerer@1"
    assert category_profile_for_arm("category_specialist", "formatting") == "formatting-specialist@1"
    assert (
        category_profile_for_arm("category_specialist", "simple_factual")
        == "factual-evidence-specialist@1"
    )


def test_routerbot_fallback_invalidates(rb_config: RouterBotConfig) -> None:
    svc = RouterBotRuntimeService(rb_config, http_post=_mock_routerbot_chat)
    with pytest.raises(RuntimeError, match="routerbot_fallback_invalid"):
        svc.chat_completion(
            model="fallback-bad",
            messages=[{"role": "user", "content": "x"}],
            max_tokens=10,
            allow_fallback=False,
        )


def test_frozen_inputs_identical_across_runs(
    sf_service: SemanticFramingComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    task = build_comparison_suite()[0]
    agent_id = client.app.state.sqlite.execute("SELECT id FROM agents LIMIT 1").fetchone()["id"]
    a = sf_service._freeze_shared_inputs(task)
    b = sf_service._freeze_shared_inputs(task)
    assert a["agent_state_fingerprint"] == b["agent_state_fingerprint"]
    assert a["lesson_state_fingerprint"] == b["lesson_state_fingerprint"]


def test_same_route_all_arms_recorded(
    sf_service: SemanticFramingComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    _insert_route_evidence(client.app.state.sqlite, route="review")
    with patch.object(
        sf_service._routerbot,
        "discover_runtime",
        return_value={"health_status": "healthy", "base_url": "https://rb.test/v1"},
    ), patch.object(
        sf_service._capability,
        "probe_route",
        return_value=[
            {"probe_name": "json_object", "status": "partially_supported", "capability_id": "cap-1"}
        ],
    ), patch.object(
        sf_service._rb_compare,
        "_run_shadow_evaluation",
        return_value={"trusted": True, "classification": "trusted_success", "unsupported_claim_count": 0},
    ):
        result = sf_service.execute_comparison(request_id="sf-same-route")
    routes = {
        row["route"]
        for row in client.app.state.sqlite.execute(
            "SELECT route FROM semantic_framing_comparison_results WHERE comparison_id = ?",
            (result["comparison_id"],),
        ).fetchall()
    }
    assert len(routes) == 1


# --- Self-evaluation detection (35-38) ---


def test_self_eval_detected_on_score_pattern() -> None:
    raw = "Score: 95 — I passed the task."
    assert detect_self_evaluation(raw, _plain_contract(), "Reply with OK") is True


def test_self_eval_not_detected_on_evaluation_task_prompt() -> None:
    raw = "Score: 90"
    prompt = "Score the supplied answer using the rubric."
    assert detect_self_evaluation(raw, _json_contract(), prompt) is False


def test_self_eval_task_aware_review_prompt() -> None:
    raw = "Verdict: pass"
    prompt = "Review the following content and rate this response."
    assert detect_self_evaluation(raw, _json_contract(), prompt) is False


def test_evaluator_shape_triggers_self_eval() -> None:
    raw = '{"completion_score":90,"verdict":"pass","instruction_following":10}'
    assert detect_self_evaluation(raw, _json_contract(), "Return JSON answer") is True


# --- Policy decisions (39-44) ---


def test_policy_direct_validated_kiss() -> None:
    generic = {"task_count": 18, "trusted_success_ratio": 0.4, "self_evaluation_rate": 0.3}
    direct = {
        "task_count": 18,
        "untrusted_count": 0,
        "critical_truth_failures": 0,
        "trusted_success_ratio": 0.8,
        "direct_answer_rate": 0.9,
        "self_evaluation_rate": 0.05,
        "evaluator_shape_rate": 0.05,
    }
    category = {**direct, "trusted_success_ratio": 0.81}
    decision, reason = evaluate_framing_arms(
        policy=DEFAULT_SEMANTIC_FRAMING_POLICY,
        generic_metrics=generic,
        direct_metrics=direct,
        category_metrics=category,
        paired_results={"win_rates": {"category_specialist": 0.5}},
    )
    assert decision == "direct_answer_framing_validated"
    assert "kiss" in reason or "direct" in reason


def test_policy_category_specialization() -> None:
    generic = {"task_count": 18, "trusted_success_ratio": 0.3, "self_evaluation_rate": 0.2}
    direct = {
        "task_count": 18,
        "untrusted_count": 0,
        "critical_truth_failures": 0,
        "trusted_success_ratio": 0.75,
        "direct_answer_rate": 0.9,
        "self_evaluation_rate": 0.05,
        "evaluator_shape_rate": 0.05,
    }
    category = {
        **direct,
        "trusted_success_ratio": 0.9,
        "paired_win_rate_excluding_ties": 0.7,
    }
    decision, _ = evaluate_framing_arms(
        policy=DEFAULT_SEMANTIC_FRAMING_POLICY,
        generic_metrics=generic,
        direct_metrics=direct,
        category_metrics=category,
        paired_results={"win_rates": {"category_specialist": 0.7}},
    )
    assert decision == "category_specialization_validated"


def test_policy_generic_retained() -> None:
    metrics = {
        "task_count": 18,
        "untrusted_count": 0,
        "critical_truth_failures": 0,
        "trusted_success_ratio": 0.2,
        "direct_answer_rate": 0.2,
        "self_evaluation_rate": 0.5,
        "evaluator_shape_rate": 0.5,
    }
    decision, reason = evaluate_framing_arms(
        policy=DEFAULT_SEMANTIC_FRAMING_POLICY,
        generic_metrics={**metrics, "trusted_success_ratio": 0.30},
        direct_metrics={**metrics, "trusted_success_ratio": 0.18},
        category_metrics={**metrics, "trusted_success_ratio": 0.21},
    )
    assert decision == "generic_framing_retained"
    assert reason == "non_generic_failed_policy"


def test_policy_framing_harmed_truth() -> None:
    metrics = {
        "task_count": 18,
        "untrusted_count": 0,
        "critical_truth_failures": 2,
        "trusted_success_ratio": 0.1,
        "direct_answer_rate": 0.1,
        "self_evaluation_rate": 0.1,
        "evaluator_shape_rate": 0.1,
    }
    decision, _ = evaluate_framing_arms(
        policy=DEFAULT_SEMANTIC_FRAMING_POLICY,
        generic_metrics=metrics,
        direct_metrics=metrics,
        category_metrics=metrics,
    )
    assert decision == "framing_harmed_truth"


def test_policy_blocked_evaluator_integrity() -> None:
    metrics = {
        "task_count": 18,
        "untrusted_count": 1,
        "critical_truth_failures": 0,
        "trusted_success_ratio": 0.8,
        "direct_answer_rate": 0.9,
        "self_evaluation_rate": 0.05,
        "evaluator_shape_rate": 0.05,
    }
    decision, reason = evaluate_framing_arms(
        policy=DEFAULT_SEMANTIC_FRAMING_POLICY,
        generic_metrics=metrics,
        direct_metrics={"task_count": 18, "untrusted_count": 0},
        category_metrics={"task_count": 18, "untrusted_count": 0},
    )
    assert decision == "blocked_evaluator_integrity"
    assert reason == "untrusted_results"


def test_authorization_scope_remediation_only() -> None:
    assert AUTHORIZATION_SCOPES == frozenset({"golden_eval_remediation_semantic_framing_only"})
    assert "direct_answer_framing_validated" in SUPPORTED_DECISIONS


# --- Shadow isolation (45-48) ---


def test_comparison_writes_no_xp(
    sf_service: SemanticFramingComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    xp_before = client.app.state.sqlite.execute("SELECT COUNT(*) AS c FROM xp_ledger").fetchone()["c"]
    with patch.object(
        sf_service._routerbot,
        "discover_runtime",
        return_value={"health_status": "healthy", "base_url": "https://rb.test/v1"},
    ), patch.object(
        sf_service._capability,
        "probe_route",
        return_value=[
            {"probe_name": "json_object", "status": "partially_supported", "capability_id": "cap-1"}
        ],
    ), patch.object(
        sf_service._rb_compare,
        "_run_shadow_evaluation",
        return_value={"trusted": True, "classification": "trusted_success"},
    ):
        sf_service.execute_comparison(request_id="sf-no-xp")
    xp_after = client.app.state.sqlite.execute("SELECT COUNT(*) AS c FROM xp_ledger").fetchone()["c"]
    assert xp_before == xp_after


def test_comparison_writes_no_lessons(
    sf_service: SemanticFramingComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    before = client.app.state.sqlite.execute(
        "SELECT COUNT(*) AS c FROM failure_lessons"
    ).fetchone()["c"]
    with patch.object(
        sf_service._routerbot,
        "discover_runtime",
        return_value={"health_status": "healthy", "base_url": "https://rb.test/v1"},
    ), patch.object(
        sf_service._capability,
        "probe_route",
        return_value=[
            {"probe_name": "json_object", "status": "partially_supported", "capability_id": "cap-1"}
        ],
    ), patch.object(
        sf_service._rb_compare,
        "_run_shadow_evaluation",
        return_value={"trusted": True, "classification": "trusted_success"},
    ):
        sf_service.execute_comparison(request_id="sf-no-lessons")
    after = client.app.state.sqlite.execute(
        "SELECT COUNT(*) AS c FROM failure_lessons"
    ).fetchone()["c"]
    assert before == after


def test_comparison_writes_no_skills(
    sf_service: SemanticFramingComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    before = client.app.state.sqlite.execute("SELECT COUNT(*) AS c FROM skills").fetchone()["c"]
    with patch.object(
        sf_service._routerbot,
        "discover_runtime",
        return_value={"health_status": "healthy", "base_url": "https://rb.test/v1"},
    ), patch.object(
        sf_service._capability,
        "probe_route",
        return_value=[
            {"probe_name": "json_object", "status": "partially_supported", "capability_id": "cap-1"}
        ],
    ), patch.object(
        sf_service._rb_compare,
        "_run_shadow_evaluation",
        return_value={"trusted": True, "classification": "trusted_success"},
    ):
        sf_service.execute_comparison(request_id="sf-no-skills")
    after = client.app.state.sqlite.execute("SELECT COUNT(*) AS c FROM skills").fetchone()["c"]
    assert before == after


def test_shadow_only_no_battle_rows(
    sf_service: SemanticFramingComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    before = client.app.state.sqlite.execute(
        "SELECT COUNT(*) AS c FROM tasks WHERE task_type = 'battle'"
    ).fetchone()["c"]
    with patch.object(
        sf_service._routerbot,
        "discover_runtime",
        return_value={"health_status": "healthy", "base_url": "https://rb.test/v1"},
    ), patch.object(
        sf_service._capability,
        "probe_route",
        return_value=[
            {"probe_name": "json_object", "status": "partially_supported", "capability_id": "cap-1"}
        ],
    ), patch.object(
        sf_service._rb_compare,
        "_run_shadow_evaluation",
        return_value={"trusted": True, "classification": "trusted_success"},
    ):
        sf_service.execute_comparison(request_id="sf-no-battle")
    after = client.app.state.sqlite.execute(
        "SELECT COUNT(*) AS c FROM tasks WHERE task_type = 'battle'"
    ).fetchone()["c"]
    assert before == after


# --- Suite + API (49-50) ---


def test_suite_eighteen_tasks_balanced() -> None:
    tasks = build_comparison_suite()
    assert len(tasks) == 18
    fmt = sum(1 for t in tasks if t["taxonomy_category"] == "formatting")
    fact = sum(1 for t in tasks if t["taxonomy_category"] == "simple_factual")
    assert fmt == 9 and fact == 9


def test_semantic_framing_api_list_profiles_and_comparisons(client: TestClient) -> None:
    complete_origin(client)
    profiles = client.get("/api/agent/semantic-framing-profiles")
    assert profiles.status_code == 200
    assert len(profiles.json()["profiles"]) == 5
    listed = client.get("/api/agent/semantic-framing-comparisons")
    assert listed.status_code == 200
    assert "comparisons" in listed.json()
