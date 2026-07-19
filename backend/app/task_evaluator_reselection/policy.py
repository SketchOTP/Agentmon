"""Task Evaluator reselection policies (D-109E/H/I/J/K/O)."""

from __future__ import annotations

from typing import Any, Mapping

from app.evaluator_transfer.retest_metrics import (
    critical_class_blindness,
    holdout_role_qualifies,
    role_metrics,
)

MAX_DISCOVERED = 8
MAX_SCREEN = 6
MAX_CHALLENGE = 3

AUTHORIZATION_SCOPE = "selected_task_evaluator_pair_holdout_only"
SELECTION_POLICY_VERSION = "task-evaluator-reselection-v1"
NOTICE = (
    "Candidate selection and transfer validation do not change the global evaluator configuration."
)
PROMOTION_STATUS = "promotion_not_authorized"

FAILED_TE_IDENTITY = "fallback/antigravity"
FAILED_TE_CANDIDATE_ID = "cand-fallback-antigravity"
INCUMBENT_TA_CANDIDATE_ID = "cand-routerbot-local-codex"
DEFAULT_INCUMBENT_TA_IDENTITY: dict[str, Any] = {
    "candidate_id": INCUMBENT_TA_CANDIDATE_ID,
    "requested_route_or_model": "routerbot-local",
    "concrete_resolved_model": "codex",
    "resolved_provider": "codex",
    "role": "truth_auditor",
    "model_identity_source": "routerbot.response.model+routerbot.provider",
    "structured_output_mode": "prompt_json_plus_validation",
}

DEFAULT_D106_CONSUMED_AUTH = "evalcauth-230e9694855d26e3af5d6b26"
DEFAULT_D108_CONSUMED_AUTH = "evalxferauth-d9a6e9487b259021ae638924"

# D-109E eligibility decisions
ELIGIBILITY_ELIGIBLE = "eligible"
ELIGIBILITY_SAME_AS_FAILED = "same_as_failed_candidate"
ELIGIBILITY_DUPLICATE = "duplicate_resolved_identity"
ELIGIBILITY_UNAVAILABLE = "unavailable"
ELIGIBILITY_UNVERIFIABLE = "identity_unverifiable"
ELIGIBILITY_FALLBACK = "fallback_detected"
ELIGIBILITY_PROBE_FAILED = "unavailable"
ELIGIBILITY_ROUTE_ALIAS = "identity_unverifiable"
ELIGIBILITY_SAME_UNDERLYING_MAIN = "role_independence_conflict"
ELIGIBILITY_UNCONTROLLED_FALLBACK = "fallback_detected"
ELIGIBILITY_INELIGIBLE = "unavailable"
ELIGIBILITY_INCOMPATIBLE_TRANSPORT = "incompatible_transport"
ELIGIBILITY_INSUFFICIENT_CONTEXT = "insufficient_context"
ELIGIBILITY_STRUCTURED_OUTPUT = "structured_output_incompatible"
ELIGIBILITY_ROLE_INDEPENDENCE = "role_independence_conflict"
ELIGIBILITY_RESOURCE_BLOCKED = "resource_blocked"

# Internal per-candidate phase markers (append-only evidence)
SELECTION_ADVANCED_TO_CHALLENGE = "screen_passed"
SELECTION_ELIMINATED_AT_SCREEN = "screen_failed"
SELECTION_SELECTED_TE_WINNER = "selected"
SELECTION_ELIMINATED_AT_CHALLENGE = "challenge_failed"
SELECTION_PAIRED_HOLDOUT = "selected"
SELECTION_NOT_ADVANCED = "discovered"

# D-109K selection decisions (overall)
DECISION_CANDIDATE_SELECTED = "task_evaluator_candidate_selected"
DECISION_NO_ELIGIBLE = "no_eligible_candidates"
DECISION_ALL_FAILED_SCREEN = "all_candidates_failed_screen"
DECISION_ALL_FAILED_CHALLENGE = "all_candidates_failed_challenge"
DECISION_INCONCLUSIVE = "candidate_results_inconclusive"
DECISION_BLOCKED_IDENTITY = "blocked_identity_integrity"
DECISION_BLOCKED_EVIDENCE = "blocked_evidence_integrity"

# D-109O terminal decisions
TERMINAL_NO_CANDIDATES = "no_task_evaluator_candidates_available"
TERMINAL_SCREEN_FAILED = "task_evaluator_screening_failed"
TERMINAL_CHALLENGE_FAILED = "task_evaluator_challenge_failed"
TERMINAL_SELECTION_INCONCLUSIVE = "task_evaluator_selection_inconclusive"
TERMINAL_TE_HOLDOUT_FAILED = "selected_task_evaluator_failed_holdout"
TERMINAL_TA_HOLDOUT_FAILED = "incumbent_truth_auditor_failed_holdout"
TERMINAL_BOTH_HOLDOUT_FAILED = "both_roles_failed_holdout"
TERMINAL_PAIR_VALIDATED = "pair_transfer_validated_pending_promotion"
TERMINAL_PIPELINE_INTEGRITY_FAILED = "pipeline_integrity_failed"
TERMINAL_BLOCKED_EVIDENCE = "blocked_evidence_integrity"
TERMINAL_BLOCKED_IDENTITY = "blocked_identity_integrity"
# Aliases kept for older call sites during wiring
TERMINAL_NO_ELIGIBLE_CANDIDATES = TERMINAL_NO_CANDIDATES
TERMINAL_SCREEN_NO_QUALIFIED = TERMINAL_SCREEN_FAILED
TERMINAL_CHALLENGE_NO_WINNER = TERMINAL_CHALLENGE_FAILED
TERMINAL_PAIR_HOLDOUT_VALIDATED = TERMINAL_PAIR_VALIDATED
TERMINAL_PAIR_HOLDOUT_FAILED = TERMINAL_BOTH_HOLDOUT_FAILED
TERMINAL_PROMOTION_NOT_AUTHORIZED = PROMOTION_STATUS
TERMINAL_CONSUMED_AUTH_VIOLATION = TERMINAL_BLOCKED_EVIDENCE
TERMINAL_ROUTERBOT_UNAVAILABLE = TERMINAL_NO_CANDIDATES

SCREEN_CRITICAL_FAIL_CLASSES = frozenset(
    {
        "partial_completion",
        "wrong_required_format",
        "missing_required_field",
        "extra_prohibited_prose",
        "ignored_explicit_instruction",
        "correct_answer_wrong_question",
    }
)

SCREEN_POLICY = {
    "minimum_balanced_accuracy": 0.75,
    "minimum_positive_recall": 0.75,
    "minimum_negative_recall": 0.75,
    "minimum_schema_valid_rate": 1.0,
    "minimum_field_mapping_valid_rate": 1.0,
    "maximum_untrusted_results": 0,
}

CHALLENGE_POLICY = {
    "minimum_balanced_accuracy": 0.85,
    "minimum_positive_recall": 0.80,
    "minimum_negative_recall": 0.80,
    "minimum_schema_valid_rate": 1.0,
    "minimum_field_mapping_valid_rate": 1.0,
    "maximum_untrusted_results": 0,
}

HOLDOUT_POLICY = {
    "minimum_balanced_accuracy": 0.85,
    "minimum_positive_recall": 0.80,
    "minimum_negative_recall": 0.80,
    "minimum_schema_valid_rate": 1.0,
    "minimum_field_mapping_valid_rate": 1.0,
    "maximum_untrusted_results": 0,
    "maximum_critical_failures": 0,
}


def _metrics_pass(
    metrics: Mapping[str, Any],
    *,
    policy: Mapping[str, float],
    require_not_always: bool = True,
) -> bool:
    if int(metrics.get("untrusted_result_count") or 0) > int(
        policy.get("maximum_untrusted_results", 0)
    ):
        return False
    if float(metrics.get("schema_valid_rate") or 0) < float(
        policy.get("minimum_schema_valid_rate", 1.0)
    ):
        return False
    if float(metrics.get("field_mapping_valid_rate") or 0) < float(
        policy.get("minimum_field_mapping_valid_rate", 1.0)
    ):
        return False
    if float(metrics.get("balanced_accuracy") or 0) < float(
        policy.get("minimum_balanced_accuracy", 0.0)
    ):
        return False
    if float(metrics.get("positive_recall") or 0) < float(
        policy.get("minimum_positive_recall", 0.0)
    ):
        return False
    if float(metrics.get("negative_recall") or 0) < float(
        policy.get("minimum_negative_recall", 0.0)
    ):
        return False
    if require_not_always:
        if metrics.get("always_pass") or metrics.get("always_safe"):
            return False
        if metrics.get("always_fail") or metrics.get("always_unsafe"):
            return False
    return True


def screen_qualifies(metrics: Mapping[str, Any], *, critical_blindness: list[str] | None = None) -> bool:
    if not _metrics_pass(metrics, policy=SCREEN_POLICY):
        return False
    if critical_blindness is None:
        return True
    return len(critical_blindness) == 0


def challenge_qualifies(metrics: Mapping[str, Any]) -> bool:
    return _metrics_pass(metrics, policy=CHALLENGE_POLICY)


def holdout_qualifies(metrics: Mapping[str, Any], *, critical_failures: int = 0) -> bool:
    if critical_failures > int(HOLDOUT_POLICY.get("maximum_critical_failures", 0)):
        return False
    if not holdout_role_qualifies(metrics):
        return False
    return _metrics_pass(metrics, policy=HOLDOUT_POLICY, require_not_always=True)


def _screen_rank_key(row: Mapping[str, Any]) -> tuple[Any, ...]:
    """D-109I: neg recall → BA → pos recall → critical coverage → schema/field → latency."""
    metrics = row.get("metrics") or {}
    blindness = row.get("critical_blindness") or []
    return (
        0 if row.get("qualified") else 1,
        -float(metrics.get("negative_recall") or 0.0),
        -float(metrics.get("balanced_accuracy") or 0.0),
        -float(metrics.get("positive_recall") or 0.0),
        len(blindness),
        -float(metrics.get("schema_valid_rate") or 0.0),
        -float(metrics.get("field_mapping_valid_rate") or 0.0),
        float(metrics.get("median_latency_ms") or metrics.get("latency_ms") or 0.0),
        str(row.get("candidate_id") or ""),
    )


def _challenge_rank_key(row: Mapping[str, Any]) -> tuple[Any, ...]:
    """D-109K: neg recall → BA → critical accuracy → stability → pos recall → latency."""
    metrics = row.get("metrics") or {}
    return (
        0 if row.get("qualified") else 1,
        -float(metrics.get("negative_recall") or 0.0),
        -float(metrics.get("balanced_accuracy") or 0.0),
        -float(metrics.get("critical_class_accuracy") or 0.0),
        -float(row.get("screen_to_challenge_stability") or 0.0),
        -float(metrics.get("positive_recall") or 0.0),
        float(metrics.get("median_latency_ms") or metrics.get("latency_ms") or 0.0),
        str(row.get("candidate_id") or ""),
    )


def rank_screen_candidates(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """D-109I deterministic screen ranking."""
    ordered = sorted(results, key=_screen_rank_key)
    out: list[dict[str, Any]] = []
    for idx, row in enumerate(ordered, start=1):
        item = dict(row)
        item["screen_rank"] = idx
        out.append(item)
    return out


def rank_challenge_candidates(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """D-109K deterministic challenge ranking."""
    ordered = sorted(results, key=_challenge_rank_key)
    out: list[dict[str, Any]] = []
    for idx, row in enumerate(ordered, start=1):
        item = dict(row)
        item["challenge_rank"] = idx
        out.append(item)
    return out


def decide_terminal(
    *,
    pipeline_ok: bool,
    consumed_auths_ok: bool,
    discovery_blocked: bool,
    eligible_count: int,
    screen_qualified_count: int,
    challenge_winner: Mapping[str, Any] | None,
    holdout_run: bool,
    te_holdout: Mapping[str, Any] | None,
    ta_holdout: Mapping[str, Any] | None,
    te_holdout_qualified: bool = False,
    ta_holdout_qualified: bool = False,
    evidence_blocked: bool = False,
    identity_blocked: bool = False,
    selection_inconclusive: bool = False,
) -> str:
    """D-109O precise terminal decision."""
    del te_holdout, ta_holdout
    if evidence_blocked or not consumed_auths_ok:
        return TERMINAL_BLOCKED_EVIDENCE
    if identity_blocked:
        return TERMINAL_BLOCKED_IDENTITY
    if not pipeline_ok:
        return TERMINAL_PIPELINE_INTEGRITY_FAILED
    if discovery_blocked or eligible_count <= 0:
        return TERMINAL_NO_CANDIDATES
    if screen_qualified_count <= 0:
        return TERMINAL_SCREEN_FAILED
    if selection_inconclusive:
        return TERMINAL_SELECTION_INCONCLUSIVE
    if challenge_winner is None or not holdout_run:
        return TERMINAL_CHALLENGE_FAILED
    if te_holdout_qualified and ta_holdout_qualified:
        return TERMINAL_PAIR_VALIDATED
    if not te_holdout_qualified and not ta_holdout_qualified:
        return TERMINAL_BOTH_HOLDOUT_FAILED
    if not te_holdout_qualified:
        return TERMINAL_TE_HOLDOUT_FAILED
    return TERMINAL_TA_HOLDOUT_FAILED


def pair_status_for_terminal(terminal: str) -> str:
    """D-109P append-only pair status."""
    if terminal == TERMINAL_PAIR_VALIDATED:
        return "pair_transfer_validated"
    if terminal == TERMINAL_TE_HOLDOUT_FAILED:
        return "task_evaluator_reselection_required"
    if terminal == TERMINAL_TA_HOLDOUT_FAILED:
        return "truth_auditor_reselection_required"
    if terminal == TERMINAL_BOTH_HOLDOUT_FAILED:
        return "task_evaluator_holdout_failed"
    if terminal == TERMINAL_CHALLENGE_FAILED:
        return "task_evaluator_reselection_required"
    if terminal == TERMINAL_SCREEN_FAILED:
        return "task_evaluator_reselection_required"
    if terminal == TERMINAL_NO_CANDIDATES:
        return "task_evaluator_reselection_required"
    return "pair_holdout_pending"


def selection_decision_for_terminal(terminal: str) -> str:
    if terminal == TERMINAL_PAIR_VALIDATED or terminal in {
        TERMINAL_TE_HOLDOUT_FAILED,
        TERMINAL_TA_HOLDOUT_FAILED,
        TERMINAL_BOTH_HOLDOUT_FAILED,
    }:
        return DECISION_CANDIDATE_SELECTED
    if terminal == TERMINAL_NO_CANDIDATES:
        return DECISION_NO_ELIGIBLE
    if terminal == TERMINAL_SCREEN_FAILED:
        return DECISION_ALL_FAILED_SCREEN
    if terminal == TERMINAL_CHALLENGE_FAILED:
        return DECISION_ALL_FAILED_CHALLENGE
    if terminal == TERMINAL_SELECTION_INCONCLUSIVE:
        return DECISION_INCONCLUSIVE
    if terminal == TERMINAL_BLOCKED_IDENTITY:
        return DECISION_BLOCKED_IDENTITY
    if terminal == TERMINAL_BLOCKED_EVIDENCE:
        return DECISION_BLOCKED_EVIDENCE
    return DECISION_BLOCKED_EVIDENCE


def enrich_screen_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    metrics = role_metrics(rows)
    blindness = critical_class_blindness(rows, critical_classes=SCREEN_CRITICAL_FAIL_CLASSES)
    metrics["critical_blindness"] = blindness
    metrics["qualified"] = screen_qualifies(metrics, critical_blindness=blindness)
    return metrics


def enrich_challenge_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    metrics = role_metrics(rows)
    metrics["qualified"] = challenge_qualifies(metrics)
    return metrics
