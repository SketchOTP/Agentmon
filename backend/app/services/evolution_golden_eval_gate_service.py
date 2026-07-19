"""Evolution-safe Golden Eval gate projection (D-085).

Read-only adapter: consumes persisted golden_eval_runs once per readiness request.
Does not execute suites, call providers, or mutate evaluation records.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import UTC, datetime, timedelta
from typing import Any

from app.golden_eval.suites import NON_AUTHORITATIVE_RUN_AUTHORITIES
from app.services.evolution_evaluation_confidence_gate_service import (
    confidence_blocks_gate,
    stage_confidence_trust_policy,
    validate_evaluation_confidence,
)

GateStatus = str

# Canonical suite identity for evolution evidence (D-085 + D-091 alias).
SUITE_ID = "core-calibration"
SUITE_VERSION = "1"
ACCEPTED_SUITE_VERSIONS: frozenset[str] = frozenset({SUITE_VERSION})
# D-091 authoritative agent suites also carry version "1".
ACCEPTED_SUITE_IDS: frozenset[str] = frozenset({"core-calibration", "core-specialist"})

# ponytail: conservative defaults documented here; no separate config module yet
DEFAULT_POLICY: dict[str, Any] = {
    "minimum_sample_count": 15,
    "maximum_age_days": 30,
    "minimum_score_percent": 65.0,
    "minimum_reliability": 0.8,
    "required_reliability_status": "reliable",
    "required_calibration_status": "calibrated",
    "accepted_suite_versions": sorted(ACCEPTED_SUITE_VERSIONS),
    "watch_allowed": False,
}

# Stage policy keyed by current evolution stage (transition source).
_STAGE_GOLDEN_EVAL_POLICY: dict[str, dict[str, Any]] = {
    "Hatchling": {
        "required": False,
        "watch_allowed": True,
        "minimum_score_percent": 0.0,
        "minimum_sample_count": 10,
        "required_domains": frozenset(),
    },
    "Trained": {
        "required": True,
        "watch_allowed": False,
        "minimum_score_percent": 65.0,
        "minimum_sample_count": 15,
        "required_domains": frozenset({"simple_factual", "formatting"}),
    },
    "Specialist": {
        "required": True,
        "watch_allowed": False,
        "minimum_score_percent": 70.0,
        "minimum_sample_count": 15,
        "required_domains": frozenset(
            {"hallucination_trap", "code_reasoning", "prompt_injection"}
        ),
    },
    "Veteran": {
        "required": True,
        "watch_allowed": False,
        "minimum_score_percent": 75.0,
        "minimum_sample_count": 15,
        "required_domains": frozenset(
            {
                "hallucination_trap",
                "code_reasoning",
                "prompt_injection",
                "legal_financial",
                "research",
            }
        ),
    },
    "Elite": {
        "required": True,
        "watch_allowed": False,
        "minimum_score_percent": 80.0,
        "minimum_sample_count": 15,
        "required_domains": frozenset(
            {
                "simple_factual",
                "formatting",
                "legal_financial",
                "code_reasoning",
                "research",
                "skill_use",
                "prompt_injection",
                "hallucination_trap",
                "conciseness",
            }
        ),
    },
}

_RELIABILITY_STATE_KEY = "evaluator_reliability"
_TERMINAL_STATUSES: frozenset[str] = frozenset({"completed"})
_IGNORE_STATUSES: frozenset[str] = frozenset({"running", "cancelled", "failed"})


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _parse_ts(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        normalized = value.replace("Z", "+00:00")
        return datetime.fromisoformat(normalized)
    except ValueError:
        return None


def _stable_digest(payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()[:16]


def stage_golden_eval_policy(current_stage: str) -> dict[str, Any]:
    stage = _STAGE_GOLDEN_EVAL_POLICY.get(current_stage, _STAGE_GOLDEN_EVAL_POLICY["Trained"])
    merged = dict(DEFAULT_POLICY)
    merged.update(stage)
    merged["required_domains"] = frozenset(stage.get("required_domains") or frozenset())
    return merged


def _active_fixture_count(sqlite: sqlite3.Connection) -> int:
    row = sqlite.execute(
        "SELECT COUNT(*) AS n FROM golden_fixtures WHERE active = 1"
    ).fetchone()
    return int(row["n"]) if row else 0


def _load_calibration_state(sqlite: sqlite3.Connection) -> dict[str, Any] | None:
    row = sqlite.execute(
        "SELECT value_json FROM system_state WHERE key = ?",
        (_RELIABILITY_STATE_KEY,),
    ).fetchone()
    if row is None:
        return None
    try:
        parsed = json.loads(str(row["value_json"] or "{}"))
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def _parse_results_json(raw: str | None) -> tuple[list[dict[str, Any]], bool, list[str]]:
    if not raw:
        return [], False, ["results_json is empty"]
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return [], False, ["results_json is not valid JSON"]
    if not isinstance(parsed, list):
        return [], False, ["results_json must be a list"]
    issues: list[str] = []
    normalized: list[dict[str, Any]] = []
    for index, item in enumerate(parsed):
        if not isinstance(item, dict):
            issues.append(f"result[{index}] is not an object")
            continue
        for key in ("fixture_id", "category", "passed"):
            if key not in item:
                issues.append(f"result[{index}] missing {key}")
        normalized.append(item)
    schema_valid = len(issues) == 0 and len(normalized) == len(parsed)
    return normalized, schema_valid, issues


def _domain_results(results: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    domains: dict[str, dict[str, Any]] = {}
    for item in results:
        category = str(item.get("category") or "")
        if not category:
            continue
        bucket = domains.setdefault(
            category,
            {"category": category, "pass_count": 0, "fail_count": 0, "sample_count": 0},
        )
        bucket["sample_count"] += 1
        if item.get("passed"):
            bucket["pass_count"] += 1
        else:
            bucket["fail_count"] += 1
    return domains


def _structured_output_valid(results: list[dict[str, Any]]) -> bool:
    if not results:
        return False
    for item in results:
        details = str(item.get("details") or "").lower()
        if "structured output error" in details and item.get("evaluator_total") is None:
            return False
    return True


def _score_percent(passed: int, total: int) -> float | None:
    if total <= 0:
        return None
    return round((passed / total) * 100.0, 2)


def _reliability_status(score: float | None, *, minimum: float) -> str:
    if score is None:
        return "unknown"
    if score >= minimum:
        return "reliable"
    if score >= minimum * 0.75:
        return "degraded"
    return "unreliable"


def _calibration_status(
    run_id: str,
    calibration_state: dict[str, Any] | None,
) -> str:
    if calibration_state is None:
        return "absent"
    if str(calibration_state.get("run_id") or "") != run_id:
        return "stale_calibration"
    return "calibrated"


def _run_fingerprint(
    run: dict[str, Any],
    *,
    policy: dict[str, Any],
    domain_results: dict[str, dict[str, Any]],
    reliability_status: str,
    calibration_status: str,
) -> str:
    payload = {
        "run_id": run.get("run_id"),
        "suite_version": run.get("suite_version"),
        "score": run.get("score"),
        "sample_count": run.get("sample_count"),
        "completed_at": run.get("completed_at"),
        "reliability_status": reliability_status,
        "calibration_status": calibration_status,
        "provider_id": run.get("provider_id"),
        "model_name": run.get("model_name"),
        "policy": {
            "minimum_score_percent": policy.get("minimum_score_percent"),
            "minimum_sample_count": policy.get("minimum_sample_count"),
            "maximum_age_days": policy.get("maximum_age_days"),
            "required_domains": sorted(policy.get("required_domains") or []),
        },
        "domains": {
            key: (value["pass_count"], value["fail_count"])
            for key, value in sorted(domain_results.items())
        },
    }
    return _stable_digest(payload)


def _row_field(row: sqlite3.Row, key: str) -> Any:
    try:
        return row[key]
    except (IndexError, KeyError):
        return None


def _evaluate_run_candidate(
    row: sqlite3.Row,
    *,
    active_fixtures: int,
    policy: dict[str, Any],
    calibration_state: dict[str, Any] | None,
    now: datetime,
) -> tuple[dict[str, Any] | None, str | None]:
    status = str(row["status"] or "")
    if status in _IGNORE_STATUSES:
        return None, f"ignored status={status}"
    if status not in _TERMINAL_STATUSES:
        return None, f"ignored non-terminal status={status}"

    authority = str(_row_field(row, "authority") or "authoritative")
    if authority in NON_AUTHORITATIVE_RUN_AUTHORITIES:
        return None, f"ignored non-authoritative authority={authority}"

    results, schema_valid, schema_issues = _parse_results_json(row["results_json"])
    fixtures_total = int(row["fixtures_total"] or 0)
    fixtures_passed = int(row["fixtures_passed"] or 0)
    sample_count = fixtures_total if fixtures_total > 0 else len(results)
    provider_id = row["provider_id"]
    model_name = str(row["model_name"] or "")
    reliability_score = float(row["reliability_score"]) if row["reliability_score"] is not None else None
    completed_at = row["completed_at"]
    run_id = str(row["id"])

    stored_suite_id = _row_field(row, "suite_id")
    stored_suite_version = _row_field(row, "suite_version")
    suite_id = str(stored_suite_id) if stored_suite_id else SUITE_ID
    if stored_suite_version:
        suite_version = str(stored_suite_version)
    else:
        suite_version = SUITE_VERSION
        if active_fixtures > 0 and fixtures_total != active_fixtures:
            suite_version = f"incompatible-{fixtures_total}"

    missing_fields: list[str] = []
    blocking_reasons: list[str] = []

    if not completed_at:
        missing_fields.append("completed_at")
    if provider_id is None or str(provider_id).strip() == "":
        missing_fields.append("provider_id")
    if not model_name.strip():
        missing_fields.append("model_name")
    if sample_count <= 0:
        missing_fields.append("sample_count")

    rel_status = _reliability_status(
        reliability_score,
        minimum=float(policy["minimum_reliability"]),
    )
    cal_status = _calibration_status(run_id, calibration_state)
    structured_valid = _structured_output_valid(results)
    if not structured_valid:
        missing_fields.append("structured_output_validity")

    domain_map = _domain_results(results)
    score = _score_percent(fixtures_passed, fixtures_total)

    candidate = {
        "run_id": run_id,
        "suite_id": suite_id if suite_id in ACCEPTED_SUITE_IDS else suite_id,
        "suite_name": "Golden Eval authoritative suite",
        "suite_version": suite_version,
        "status": status,
        "started_at": row["started_at"],
        "completed_at": completed_at,
        "score": score,
        "pass_count": fixtures_passed,
        "fail_count": max(0, fixtures_total - fixtures_passed),
        "sample_count": sample_count,
        "reliability_status": rel_status,
        "calibration_status": cal_status,
        "schema_valid": schema_valid,
        "structured_output_mode": "EvaluationResult" if structured_valid else "invalid",
        "target_domains": sorted(domain_map.keys()),
        "evaluator_agent_id": None,
        "provider_id": provider_id,
        "model_name": model_name,
        "source_record_ids": [run_id],
        "missing_fields": missing_fields,
        "blocking_reasons": blocking_reasons,
        "domain_results": domain_map,
        "schema_issues": schema_issues,
        "reliability_score": reliability_score,
        "confidence_evidence_id": row["confidence_evidence_id"],
    }

    reject_reasons: list[str] = []
    if not schema_valid:
        reject_reasons.append("schema invalid")
    run_kind = str(_row_field(row, "run_kind") or "legacy")
    if (
        run_kind in {"legacy", "evaluator_calibration", ""}
        and fixtures_total > 0
        and active_fixtures > 0
        and fixtures_total > active_fixtures
    ):
        reject_reasons.append("fixtures_total exceeds active fixture catalog")
    if suite_id not in ACCEPTED_SUITE_IDS and not stored_suite_id:
        # legacy projection still uses suite_id=SUITE_ID
        pass
    elif suite_id not in ACCEPTED_SUITE_IDS:
        reject_reasons.append(f"suite_id {suite_id} is not an accepted evolution suite")

    candidate["_reject_reasons"] = reject_reasons
    candidate["_completed_ts"] = _parse_ts(completed_at)
    return candidate, None if not reject_reasons else "; ".join(reject_reasons)


def _select_accepted_run(
    sqlite: sqlite3.Connection,
    *,
    policy: dict[str, Any],
    target_stage: str | None,
) -> tuple[dict[str, Any] | None, list[dict[str, str]], list[str]]:
    rows = sqlite.execute(
        """
        SELECT id, status, provider_id, model_name, reliability_score,
               fixtures_passed, fixtures_total, results_json, started_at, completed_at,
               confidence_evidence_id, authority, suite_id, suite_version, run_kind
        FROM golden_eval_runs
        ORDER BY completed_at DESC, id DESC
        """
    ).fetchall()
    active_fixtures = _active_fixture_count(sqlite)
    calibration_state = _load_calibration_state(sqlite)
    now = datetime.now(UTC)

    rejected: list[dict[str, str]] = []
    candidates: list[dict[str, Any]] = []

    for row in rows:
        candidate, reject = _evaluate_run_candidate(
            row,
            active_fixtures=active_fixtures,
            policy=policy,
            calibration_state=calibration_state,
            now=now,
        )
        if candidate is None:
            if reject:
                rejected.append({"run_id": str(row["id"]), "reason": reject})
            continue
        if candidate["_reject_reasons"]:
            rejected.append(
                {
                    "run_id": candidate["run_id"],
                    "reason": "; ".join(candidate["_reject_reasons"]),
                }
            )
            continue
        candidates.append(candidate)

    if not candidates:
        return None, rejected, ["No authoritative completed Golden Eval run exists."]

    required_domains = frozenset(policy.get("required_domains") or frozenset())

    def sort_key(item: dict[str, Any]) -> tuple:
        domain_map = item.get("domain_results") or {}
        domain_ok = all(cat in domain_map for cat in required_domains)
        completed_ts = item.get("_completed_ts") or datetime.min.replace(tzinfo=UTC)
        return (
            1 if domain_ok else 0,
            completed_ts,
            item["run_id"],
        )

    candidates.sort(key=sort_key, reverse=True)
    selected = candidates[0]
    reasons = [
        "Selected newest applicable completed run (confidence validated separately).",
        f"run_id={selected['run_id']}",
    ]
    if target_stage:
        reasons.append(f"target_stage={target_stage}")
    return selected, rejected, reasons


def _freshness_ok(completed_at: str | None, *, maximum_age_days: int, now: datetime) -> bool:
    ts = _parse_ts(completed_at)
    if ts is None:
        return False
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=UTC)
    return now - ts <= timedelta(days=maximum_age_days)


def _decide_gate_status(
    run: dict[str, Any] | None,
    *,
    policy: dict[str, Any],
    rejected: list[dict[str, str]],
    selection_reasons: list[str],
    now: datetime,
) -> tuple[GateStatus, list[str], list[str], list[str]]:
    if run is None:
        return (
            "missing_signal",
            ["Evolution blocked: no authoritative Golden Eval run exists."],
            [],
            selection_reasons,
        )

    blocking: list[str] = []
    warnings: list[str] = []
    missing_fields = list(run.get("missing_fields") or [])

    if not run.get("schema_valid"):
        return (
            "untrusted",
            ["Evolution blocked: Golden Eval run has schema-invalid results."],
            [],
            selection_reasons,
        )

    if "provider_id" in missing_fields or "model_name" in missing_fields:
        return (
            "untrusted",
            ["Evolution blocked: Golden Eval run lacks trusted evaluator provenance."],
            warnings,
            selection_reasons,
        )

    if "structured_output_validity" in missing_fields:
        return (
            "untrusted",
            ["Evolution blocked: Golden Eval structured output was invalid."],
            warnings,
            selection_reasons,
        )

    rel_status = str(run.get("reliability_status") or "unknown")
    if rel_status != str(policy.get("required_reliability_status", "reliable")):
        if rel_status == "degraded" and policy.get("watch_allowed"):
            warnings.append("Golden Eval reliability is degraded but watch is allowed.")
        else:
            return (
                "untrusted",
                [f"Evolution blocked: Golden Eval reliability status is {rel_status}."],
                warnings,
                selection_reasons,
            )

    cal_status = str(run.get("calibration_status") or "absent")
    if cal_status not in {str(policy.get("required_calibration_status", "calibrated")), "calibrated"}:
        if cal_status == "stale_calibration" and policy.get("watch_allowed"):
            warnings.append("Golden Eval calibration record is stale.")
        else:
            return (
                "untrusted",
                [f"Evolution blocked: Golden Eval calibration status is {cal_status}."],
                warnings,
                selection_reasons,
            )

    sample_count = int(run.get("sample_count") or 0)
    min_samples = int(policy.get("minimum_sample_count") or DEFAULT_POLICY["minimum_sample_count"])
    if sample_count < min_samples:
        return (
            "insufficient_coverage",
            [
                f"Evolution blocked: Golden Eval sample count {sample_count} "
                f"is below policy minimum {min_samples}."
            ],
            warnings,
            selection_reasons,
        )

    domain_map = run.get("domain_results") or {}
    required_domains = frozenset(policy.get("required_domains") or frozenset())
    missing_domains = sorted(cat for cat in required_domains if cat not in domain_map)
    failed_domains = sorted(
        cat
        for cat in required_domains
        if cat in domain_map and int(domain_map[cat].get("fail_count") or 0) > 0
    )
    if missing_domains:
        return (
            "insufficient_coverage",
            [
                "Evolution blocked: Golden Eval missing required domain coverage: "
                + ", ".join(missing_domains)
            ],
            warnings,
            selection_reasons,
        )
    if failed_domains:
        return (
            "block",
            [
                "Evolution blocked: Golden Eval failed required domain checks: "
                + ", ".join(failed_domains)
            ],
            warnings,
            selection_reasons,
        )

    max_age = int(policy.get("maximum_age_days") or DEFAULT_POLICY["maximum_age_days"])
    fresh = _freshness_ok(run.get("completed_at"), maximum_age_days=max_age, now=now)
    if not fresh:
        return (
            "stale",
            ["Evolution blocked: latest applicable Golden Eval evidence is stale."],
            warnings,
            selection_reasons,
        )

    score = run.get("score")
    min_score = float(policy.get("minimum_score_percent") or 0.0)
    if score is not None and float(score) < min_score:
        return (
            "block",
            [
                f"Evolution blocked: Golden Eval score {float(score):.1f}% "
                f"is below stage minimum {min_score:.1f}%."
            ],
            warnings,
            selection_reasons,
        )

    if warnings and policy.get("watch_allowed"):
        return ("watch", [], warnings, selection_reasons)

    if run.get("suite_version") not in ACCEPTED_SUITE_VERSIONS:
        legacy = str(run.get("suite_version") or "")
        if not legacy.startswith("legacy-") and legacy != SUITE_VERSION:
            return (
                "untrusted",
                ["Evolution blocked: Golden Eval suite version is not accepted."],
                warnings,
                selection_reasons,
            )

    return ("pass", [], warnings, selection_reasons)


def build_evolution_golden_eval_gate(
    sqlite: sqlite3.Connection,
    *,
    current_stage: str,
    target_stage: str | None = None,
    gate_snapshot: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Project persisted Golden Eval runs into an evolution-safe gate snapshot."""
    generated_at = _utc_now_iso()
    policy = stage_golden_eval_policy(current_stage)
    now = datetime.now(UTC)

    if gate_snapshot is not None:
        return gate_snapshot

    selected, rejected, selection_reasons = _select_accepted_run(
        sqlite,
        policy=policy,
        target_stage=target_stage,
    )

    gate_status, blocking_reasons, warnings, selection_reasons = _decide_gate_status(
        selected,
        policy=policy,
        rejected=rejected,
        selection_reasons=selection_reasons,
        now=now,
    )

    confidence_policy = stage_confidence_trust_policy(target_stage or current_stage)
    confidence: dict[str, Any] = {
        "decision": "missing_evidence",
        "satisfied": not bool(confidence_policy.get("required")),
        "evidence_id": None,
        "provider_id": None,
        "model_id": None,
        "model_name": None,
        "evaluator_agent_id": None,
        "reliability_status": None,
        "reliability_score": None,
        "calibration_status": None,
        "structured_output_valid": False,
        "schema_validation_status": "missing",
        "fallback_used": False,
        "retry_count": 0,
        "missing_fields": [],
        "blocking_reasons": [],
        "warnings": [],
        "source_fingerprint": _stable_digest({"decision": "missing_evidence"}),
    }
    if selected:
        confidence = validate_evaluation_confidence(
            sqlite,
            evaluation_type="golden_eval",
            evaluation_id=str(selected["run_id"]),
            confidence_evidence_id=selected.get("confidence_evidence_id"),
            target_stage=target_stage or current_stage,
            trust_policy=confidence_policy,
        )
        if confidence_blocks_gate(confidence, policy=confidence_policy):
            conf_blockers = list(confidence.get("blocking_reasons") or [])
            if not conf_blockers:
                conf_blockers.append(
                    f"Evolution blocked: Golden Eval confidence decision is {confidence.get('decision')}."
                )
            blocking_reasons = conf_blockers
            if gate_status == "pass":
                gate_status = "untrusted"
            elif gate_status == "watch" and not confidence_policy.get("watch_allowed"):
                gate_status = "untrusted"

    domain_map = (selected or {}).get("domain_results") or {}
    required_domains = frozenset(policy.get("required_domains") or frozenset())
    required_domain_results = {
        cat: domain_map[cat] for cat in required_domains if cat in domain_map
    }
    failed_required_domains = sorted(
        cat
        for cat in required_domains
        if cat in domain_map and int(domain_map[cat].get("fail_count") or 0) > 0
    )

    fingerprint = _run_fingerprint(
        selected or {"run_id": None},
        policy=policy,
        domain_results=domain_map,
        reliability_status=str((selected or {}).get("reliability_status") or "unknown"),
        calibration_status=str((selected or {}).get("calibration_status") or "absent"),
    )

    fresh = False
    if selected:
        fresh = _freshness_ok(
            selected.get("completed_at"),
            maximum_age_days=int(policy["maximum_age_days"]),
            now=now,
        )

    provenance: list[dict[str, str]] = []
    if selected:
        provenance.append(
            {
                "field": "provider_id",
                "status": "present" if selected.get("provider_id") else "missing",
            }
        )
        provenance.append(
            {
                "field": "model_name",
                "status": "present" if selected.get("model_name") else "missing",
            }
        )
        provenance.append(
            {
                "field": "calibration",
                "status": str(selected.get("calibration_status") or "absent"),
            }
        )

    return {
        "status": gate_status,
        "required": bool(policy.get("required")),
        "policy": {
            "required": policy.get("required"),
            "minimum_score_percent": policy.get("minimum_score_percent"),
            "minimum_sample_count": policy.get("minimum_sample_count"),
            "maximum_age_days": policy.get("maximum_age_days"),
            "accepted_suite_versions": list(policy.get("accepted_suite_versions") or []),
            "required_domains": sorted(required_domains),
            "required_reliability_status": policy.get("required_reliability_status"),
            "required_calibration_status": policy.get("required_calibration_status"),
            "watch_allowed": policy.get("watch_allowed"),
        },
        "selected_run_id": selected.get("run_id") if selected else None,
        "rejected_candidate_runs": rejected,
        "selection_reasons": selection_reasons,
        "suite_id": selected.get("suite_id") if selected else SUITE_ID,
        "suite_name": selected.get("suite_name") if selected else "Golden Eval core calibration",
        "suite_version": selected.get("suite_version") if selected else None,
        "score": selected.get("score") if selected else None,
        "pass_count": selected.get("pass_count") if selected else None,
        "fail_count": selected.get("fail_count") if selected else None,
        "sample_count": selected.get("sample_count") if selected else None,
        "fresh": fresh,
        "reliability_status": selected.get("reliability_status") if selected else None,
        "calibration_status": selected.get("calibration_status") if selected else None,
        "schema_valid": selected.get("schema_valid") if selected else False,
        "blocking_reasons": blocking_reasons,
        "warnings": warnings,
        "missing_fields": list((selected or {}).get("missing_fields") or []),
        "domain_results": domain_map,
        "required_domain_results": required_domain_results,
        "failed_required_domains": failed_required_domains,
        "target_stage": target_stage,
        "current_stage": current_stage,
        "source_fingerprint": fingerprint,
        "source_generated_at": generated_at,
        "provenance": provenance,
        "provider_id": selected.get("provider_id") if selected else None,
        "model_name": selected.get("model_name") if selected else None,
        "structured_output_mode": selected.get("structured_output_mode") if selected else None,
        "source_record_ids": list((selected or {}).get("source_record_ids") or []),
        "confidence": confidence,
    }


def gate_satisfied_for_stage(gate_status: GateStatus, *, current_stage: str) -> bool:
    policy = stage_golden_eval_policy(current_stage)
    if gate_status == "pass":
        return True
    if gate_status == "watch" and policy.get("watch_allowed"):
        return True
    if not policy.get("required"):
        return True
    return False


def readiness_golden_eval_block(
    gate: dict[str, Any],
    *,
    current_stage: str,
) -> tuple[bool, bool, list[str], list[str]]:
    """Return required, satisfied, blocking lines, warning lines for readiness."""
    required = bool(gate.get("required"))
    gate_status = str(gate.get("status") or "missing_signal")
    satisfied = gate_satisfied_for_stage(gate_status, current_stage=current_stage)
    blocking_lines = list(gate.get("blocking_reasons") or [])
    warning_lines = list(gate.get("warnings") or [])
    confidence = gate.get("confidence") or {}
    confidence_policy = confidence.get("policy") or stage_confidence_trust_policy(current_stage)
    if required and confidence_policy.get("required") and confidence_blocks_gate(
        confidence, policy=confidence_policy
    ):
        satisfied = False
        for line in confidence.get("blocking_reasons") or []:
            if line not in blocking_lines:
                blocking_lines.append(line)
        if not blocking_lines:
            blocking_lines.append(
                f"Evolution blocked: Golden Eval confidence is {confidence.get('decision')}."
            )
    for line in confidence.get("warnings") or []:
        if line not in warning_lines:
            warning_lines.append(line)

    if not required:
        if gate_status == "pass" and gate.get("selected_run_id"):
            warning_lines.append(
                f"Golden Eval gate passed using accepted run {gate['selected_run_id']} "
                "(optional at this stage)."
            )
        return required, True, [], warning_lines

    if gate_status == "pass" and gate.get("selected_run_id"):
        met = (
            f"Golden Eval gate passed using accepted run {gate['selected_run_id']}."
        )
        return required, True, [], [met] if not warning_lines else warning_lines

    if gate_status == "watch" and satisfied:
        warning_lines.append(
            "Golden Eval gate passed with warnings permitted by stage policy."
        )
        return required, True, blocking_lines, warning_lines

    if gate_status in {"block", "missing_signal", "stale", "untrusted", "insufficient_coverage", "limited"}:
        if not blocking_lines:
            if gate_status == "missing_signal":
                blocking_lines.append(
                    "Evolution blocked: no authoritative Golden Eval run exists."
                )
            elif gate_status == "stale":
                blocking_lines.append(
                    "Evolution blocked: latest applicable Golden Eval evidence is stale."
                )
            elif gate_status == "untrusted":
                blocking_lines.append(
                    "Evolution blocked: Golden Eval run lacks trusted evaluator provenance."
                )
            else:
                blocking_lines.append(
                    f"Evolution blocked: Golden Eval gate status is {gate_status}."
                )
        satisfied = False

    return required, satisfied and not blocking_lines, blocking_lines, warning_lines
