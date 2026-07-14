"""Read-only domain badge evidence projection for evolution readiness (D-092).

Consumes SQLite award/definition authority, Kuzu projection, Golden Eval runs,
and PECE trust decisions. Does not award, revoke, evaluate, or mutate state.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import UTC, datetime, timedelta
from typing import Any

import kuzu

from app.domain_badges.definitions import (
    get_badge_definition,
    list_active_badge_definitions,
)
from app.golden_eval.suites import NON_AUTHORITATIVE_RUN_AUTHORITIES
from app.services.evolution_evaluation_confidence_gate_service import (
    validate_evaluation_confidence,
)

_QUALIFYING_CLASSIFICATIONS = frozenset(
    {
        "autonomously_earned",
        "governed_award",
        "operator_confirmed",
        "repair_restored",
    }
)
_OPERATOR_GRANT_SOURCES = frozenset({"operator_granted"})
_FIXTURE_KINDS = frozenset({"fixture", "demo", "synthetic", "calibration_only"})

# Stage policy: only Trained→Specialist currently requires badges in live architecture.
_STAGE_BADGE_POLICY: dict[str, dict[str, Any]] = {
    "Hatchling": {
        "required_badge_count": 0,
        "required_domains": [],
        "allowed_classifications": sorted(_QUALIFYING_CLASSIFICATIONS),
        "minimum_trusted_domain_eval_count": 0,
        "maximum_badge_age_days": None,
        "require_sqlite_kuzu_consistency": False,
        "allow_operator_confirmed": True,
        "allow_legacy_unknown": False,
    },
    "Trained": {
        "required_badge_count": 1,
        "required_domains": [],
        "allowed_classifications": sorted(_QUALIFYING_CLASSIFICATIONS),
        "minimum_trusted_domain_eval_count": 1,
        "maximum_badge_age_days": 90,
        "require_sqlite_kuzu_consistency": False,
        "allow_operator_confirmed": True,
        "allow_legacy_unknown": False,
    },
    "Specialist": {
        "required_badge_count": 0,
        "required_domains": [],
        "allowed_classifications": sorted(_QUALIFYING_CLASSIFICATIONS),
        "minimum_trusted_domain_eval_count": 0,
        "maximum_badge_age_days": None,
        "require_sqlite_kuzu_consistency": False,
        "allow_operator_confirmed": True,
        "allow_legacy_unknown": False,
    },
    "Veteran": {
        "required_badge_count": 0,
        "required_domains": [],
        "allowed_classifications": sorted(_QUALIFYING_CLASSIFICATIONS),
        "minimum_trusted_domain_eval_count": 0,
        "maximum_badge_age_days": None,
        "require_sqlite_kuzu_consistency": False,
        "allow_operator_confirmed": True,
        "allow_legacy_unknown": False,
    },
    "Elite": {
        "required_badge_count": 0,
        "required_domains": [],
        "allowed_classifications": sorted(_QUALIFYING_CLASSIFICATIONS),
        "minimum_trusted_domain_eval_count": 0,
        "maximum_badge_age_days": None,
        "require_sqlite_kuzu_consistency": False,
        "allow_operator_confirmed": True,
        "allow_legacy_unknown": False,
    },
}


def stage_domain_badge_policy(current_stage: str | None) -> dict[str, Any]:
    stage = current_stage or "Hatchling"
    base = dict(_STAGE_BADGE_POLICY.get(stage) or _STAGE_BADGE_POLICY["Hatchling"])
    base["current_stage"] = stage
    return base


def _stable_digest(payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode()).hexdigest()[:32]


def _parse_ts(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _load_sqlite_awards(sqlite: sqlite3.Connection, agent_id: str) -> list[dict[str, Any]]:
    rows = sqlite.execute(
        """
        SELECT * FROM domain_badge_awards
        WHERE agent_id = ?
        ORDER BY awarded_at DESC, award_event_id ASC
        """,
        (agent_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def _load_sqlite_definition(
    sqlite: sqlite3.Connection, badge_id: str, badge_version: str
) -> dict[str, Any] | None:
    row = sqlite.execute(
        """
        SELECT * FROM domain_badge_definitions
        WHERE badge_id = ? AND badge_version = ?
        """,
        (badge_id, badge_version),
    ).fetchone()
    if row:
        return dict(row)
    return get_badge_definition(badge_id, badge_version)


def _kuzu_badges(kuzu_conn: kuzu.Connection | None, agent_id: str) -> list[dict[str, Any]]:
    if kuzu_conn is None:
        return []
    items: list[dict[str, Any]] = []
    try:
        result = kuzu_conn.execute(
            """
            MATCH (a:Agent {id: $agent_id})-[r:AGENT_EARNED_BADGE]->(b:Badge)
            RETURN b.id AS id, b.name AS name, b.domain AS domain, r.earned_at AS earned_at
            """,
            {"agent_id": agent_id},
        )
        while result.has_next():
            row = result.get_next()
            items.append(
                {
                    "badge_id": str(row[0]),
                    "name": str(row[1]) if row[1] is not None else "",
                    "domain": str(row[2]) if row[2] is not None else "",
                    "earned_at": str(row[3]) if row[3] is not None else "",
                    "relationship": "AGENT_EARNED_BADGE",
                }
            )
    except Exception:
        return items
    return items


def _load_golden_run(sqlite: sqlite3.Connection, run_id: str | None) -> dict[str, Any] | None:
    if not run_id:
        return None
    row = sqlite.execute(
        "SELECT * FROM golden_eval_runs WHERE id = ?",
        (run_id,),
    ).fetchone()
    if not row:
        return None
    data = dict(row)
    agg: dict[str, Any] = {}
    raw_agg = data.get("aggregation_json") or "{}"
    try:
        loaded = json.loads(raw_agg) if isinstance(raw_agg, str) else raw_agg
        if isinstance(loaded, dict):
            agg = loaded
    except json.JSONDecodeError:
        agg = {}
    results_raw = data.get("results_json") or "[]"
    try:
        results = json.loads(results_raw) if isinstance(results_raw, str) else results_raw
    except json.JSONDecodeError:
        results = []
    domain_results = agg.get("domain_results") if isinstance(agg.get("domain_results"), dict) else {}
    if not domain_results and isinstance(results, list):
        # Fallback: count per domain from results_json
        for item in results:
            if not isinstance(item, dict):
                continue
            domain = str(item.get("domain") or "")
            if not domain:
                continue
            bucket = domain_results.setdefault(
                domain, {"sample_count": 0, "pass_count": 0, "score_sum": 0.0}
            )
            bucket["sample_count"] += 1
            passed = bool(item.get("passed") or item.get("pass"))
            if passed:
                bucket["pass_count"] += 1
            score = item.get("score")
            if score is not None:
                bucket["score_sum"] = float(bucket.get("score_sum") or 0) + float(score)
        for domain, bucket in domain_results.items():
            samples = int(bucket.get("sample_count") or 0)
            if samples and "domain_score" not in bucket:
                if bucket.get("score_sum"):
                    bucket["domain_score"] = float(bucket["score_sum"]) / samples
                else:
                    bucket["domain_score"] = (
                        100.0 * int(bucket.get("pass_count") or 0) / samples
                    )
    data["domain_results"] = domain_results
    data["aggregation"] = agg
    return data


def _task_evidence(
    sqlite: sqlite3.Connection, agent_id: str, domain: str
) -> dict[str, Any]:
    rows = sqlite.execute(
        """
        SELECT DISTINCT t.id AS task_id, e.id AS evaluation_id, e.created_at
        FROM tasks t
        JOIN task_attempts ta ON ta.task_id = t.id
        JOIN evaluations e ON e.task_attempt_id = ta.id
        WHERE ta.agent_id = ?
          AND lower(COALESCE(t.domain, '')) = lower(?)
          AND e.verdict IN ('excellent', 'pass')
        ORDER BY e.created_at DESC
        """,
        (agent_id, domain),
    ).fetchall()
    task_ids: list[str] = []
    trusted_tasks: set[str] = set()
    last_success = None
    for row in rows:
        tid = str(row["task_id"])
        if tid not in task_ids:
            task_ids.append(tid)
        if last_success is None:
            last_success = str(row["created_at"])
        confidence = validate_evaluation_confidence(
            sqlite,
            evaluation_type="task_evaluator",
            evaluation_id=str(row["evaluation_id"]),
            confidence_evidence_id=None,
            target_stage="Specialist",
            trust_policy=None,
        )
        if confidence.get("decision") == "trusted":
            trusted_tasks.add(tid)
    return {
        "required": True,
        "trusted_task_count": len(trusted_tasks),
        "distinct_task_count": len(task_ids),
        "last_success_at": last_success,
    }


def _validate_golden_for_badge(
    sqlite: sqlite3.Connection,
    *,
    defn: dict[str, Any],
    run_id: str | None,
    stored_pece_id: str | None,
    target_stage: str | None,
) -> tuple[dict[str, Any], list[str], list[str]]:
    blocking: list[str] = []
    warnings: list[str] = []
    suite = defn.get("required_golden_eval_suite")
    required = bool(suite)
    payload: dict[str, Any] = {
        "required": required,
        "run_id": run_id,
        "suite_id": None,
        "suite_version": None,
        "benchmark_passed": None,
        "domain_score": None,
        "domain_case_count": None,
        "confidence_evidence_id": stored_pece_id,
        "confidence_decision": None,
    }
    if not required:
        return payload, blocking, warnings
    if not run_id:
        blocking.append("missing_domain_golden_eval_run")
        return payload, blocking, warnings

    run = _load_golden_run(sqlite, run_id)
    if run is None:
        blocking.append("golden_eval_run_not_found")
        return payload, blocking, warnings

    authority = str(run.get("authority") or "authoritative")
    run_kind = str(run.get("run_kind") or "legacy")
    payload["suite_id"] = run.get("suite_id")
    payload["suite_version"] = run.get("suite_version")
    payload["benchmark_passed"] = bool(run.get("benchmark_passed"))
    payload["confidence_evidence_id"] = run.get("confidence_evidence_id") or stored_pece_id

    if authority in NON_AUTHORITATIVE_RUN_AUTHORITIES or authority != "authoritative":
        blocking.append(f"golden_eval_non_authoritative:{authority}")
    if run_kind in _FIXTURE_KINDS or run_kind == "calibration":
        blocking.append(f"golden_eval_disallowed_kind:{run_kind}")
    if int(run.get("gate_eligible") or 0) != 1:
        blocking.append("golden_eval_not_gate_eligible")
    if str(run.get("status") or "") not in {"completed", "complete"}:
        blocking.append("golden_eval_incomplete")
    if run.get("suite_id") != suite:
        blocking.append(
            f"golden_eval_suite_mismatch:{run.get('suite_id')}!={suite}"
        )
    required_version = defn.get("required_golden_eval_version")
    if required_version and str(run.get("suite_version") or "") != str(required_version):
        blocking.append("golden_eval_version_mismatch")
    if not bool(run.get("benchmark_passed")):
        blocking.append("golden_eval_benchmark_failed")

    domain = str(defn.get("domain") or "")
    domain_map = run.get("domain_results") or {}
    domain_bucket = domain_map.get(domain) if isinstance(domain_map, dict) else None
    if not isinstance(domain_bucket, dict):
        blocking.append(f"missing_domain_coverage:{domain}")
    else:
        score = domain_bucket.get("domain_score")
        if score is None and domain_bucket.get("sample_count"):
            samples = int(domain_bucket["sample_count"])
            score = (
                100.0 * int(domain_bucket.get("pass_count") or 0) / samples
                if samples
                else 0.0
            )
        case_count = int(domain_bucket.get("sample_count") or domain_bucket.get("case_count") or 0)
        payload["domain_score"] = float(score) if score is not None else None
        payload["domain_case_count"] = case_count
        min_score = float(defn.get("minimum_domain_score") or 65.0)
        min_cases = int(defn.get("minimum_domain_case_count") or 1)
        if payload["domain_score"] is None or payload["domain_score"] < min_score:
            blocking.append(
                f"domain_score_below_minimum:{payload['domain_score']}<{min_score}"
            )
        if case_count < min_cases:
            blocking.append(f"domain_case_count_below_minimum:{case_count}<{min_cases}")

    # Freshness from completed_at / started_at
    completed = _parse_ts(str(run.get("completed_at") or run.get("started_at") or ""))
    if completed:
        age_days = (datetime.now(UTC) - completed).days
        max_age = defn.get("expiry_policy_days")
        if max_age is not None and age_days > int(max_age):
            blocking.append(f"golden_eval_stale:{age_days}d")

    pece_id = payload.get("confidence_evidence_id")
    if not pece_id:
        blocking.append("missing_pece")
        payload["confidence_decision"] = "missing_evidence"
    else:
        confidence = validate_evaluation_confidence(
            sqlite,
            evaluation_type="golden_eval",
            evaluation_id=str(run_id),
            confidence_evidence_id=str(pece_id),
            target_stage=target_stage,
            trust_policy=None,
        )
        decision = str(confidence.get("decision") or "missing_evidence")
        payload["confidence_decision"] = decision
        if decision != "trusted":
            blocking.append(f"pece_not_trusted:{decision}")

    return payload, blocking, warnings


def _classify_award(
    *,
    award: dict[str, Any] | None,
    defn: dict[str, Any] | None,
    sqlite_present: bool,
    kuzu_present: bool,
    kuzu_count: int,
    ge_blocking: list[str],
    task_evidence: dict[str, Any],
    policy: dict[str, Any],
    definition_fp_match: bool,
) -> tuple[str, list[str], list[str], bool]:
    blocking: list[str] = []
    warnings: list[str] = []

    if not sqlite_present and kuzu_present:
        return "unsupported", ["kuzu_only_badge"], warnings, False

    if not sqlite_present:
        return "unsupported", ["missing_sqlite_award"], warnings, False

    assert award is not None
    status = str(award.get("status") or "active")
    if status == "revoked":
        return "revoked", ["badge_revoked"], warnings, False

    if defn is None:
        return "unsupported", ["missing_badge_definition"], warnings, False

    defn_status = str(defn.get("status") or "active")
    if defn_status not in {"active"}:
        return "unsupported", [f"definition_status:{defn_status}"], warnings, False

    if not definition_fp_match:
        return "inconsistent", ["definition_fingerprint_mismatch"], warnings, False

    if kuzu_count > 1:
        return "inconsistent", ["duplicate_kuzu_relationships"], warnings, False

    if kuzu_present and str(award.get("domain") or "") and False:
        pass  # domain mismatch checked below

    source = str(award.get("award_source") or "legacy_unknown")
    operator_action = str(award.get("operator_action") or "none")

    if source == "legacy_unknown":
        return "legacy_unknown", ["legacy_unknown_provenance"], warnings, False
    if source == "operator_granted" or operator_action in {
        "granted",
        "forced",
        "operator_granted",
    }:
        return "operator_granted", ["operator_granted_award"], warnings, False

    max_age = policy.get("maximum_badge_age_days")
    awarded_at = _parse_ts(str(award.get("awarded_at") or ""))
    if max_age is not None and awarded_at is not None:
        if datetime.now(UTC) - awarded_at > timedelta(days=int(max_age)):
            return "stale", ["badge_stale"], warnings, False
    if any("stale" in b for b in ge_blocking):
        return "stale", list(ge_blocking), warnings, False

    blocking.extend(ge_blocking)

    if defn.get("required_task_evidence"):
        min_tasks = int(defn.get("minimum_trusted_task_count") or 0)
        if int(task_evidence.get("trusted_task_count") or 0) < min_tasks:
            blocking.append(
                f"trusted_task_count_below_minimum:"
                f"{task_evidence.get('trusted_task_count')}<{min_tasks}"
            )

    if sqlite_present and not kuzu_present:
        warnings.append("kuzu_projection_missing")

    if source == "repair_restored":
        classification = "repair_restored"
    elif source == "operator_confirmed":
        classification = "operator_confirmed"
    elif source == "autonomously_earned":
        classification = "autonomously_earned"
    elif source == "governed_award":
        classification = "governed_award"
    else:
        classification = "unsupported"
        blocking.append(f"unknown_award_source:{source}")

    allowed = set(policy.get("allowed_classifications") or [])
    if classification == "operator_confirmed" and not policy.get("allow_operator_confirmed"):
        blocking.append("operator_confirmed_not_allowed")
        return classification, blocking, warnings, False
    if classification == "legacy_unknown" and not policy.get("allow_legacy_unknown"):
        return classification, blocking, warnings, False

    qualifies = (
        classification in _QUALIFYING_CLASSIFICATIONS
        and classification in allowed
        and not blocking
        and status == "active"
    )
    return classification, blocking, warnings, qualifies


def _inspect_badge(
    sqlite: sqlite3.Connection,
    *,
    agent_id: str,
    award: dict[str, Any] | None,
    kuzu_matches: list[dict[str, Any]],
    policy: dict[str, Any],
    target_stage: str | None,
    kuzu_only: bool = False,
) -> dict[str, Any]:
    if kuzu_only:
        kuzu_item = kuzu_matches[0] if kuzu_matches else {}
        return {
            "badge_id": kuzu_item.get("badge_id"),
            "badge_version": None,
            "domain": kuzu_item.get("domain"),
            "current_status": "active",
            "classification": "unsupported",
            "qualification_policy_version": None,
            "award_event_id": None,
            "governance_actor": None,
            "operator_action_present": False,
            "operator_action_effect": "none",
            "golden_eval": {"required": False},
            "task_evidence": {
                "required": False,
                "trusted_task_count": 0,
                "distinct_task_count": 0,
                "last_success_at": None,
            },
            "sqlite_present": False,
            "kuzu_present": True,
            "kuzu_relationship_type": "AGENT_EARNED_BADGE",
            "kuzu_consistent": False,
            "fresh": None,
            "qualifies_for_evolution": False,
            "blocking_reasons": ["kuzu_only_badge"],
            "warnings": [],
            "source_fingerprint": _stable_digest(
                {"badge_id": kuzu_item.get("badge_id"), "kuzu_only": True}
            ),
        }

    assert award is not None
    badge_id = str(award["badge_id"])
    badge_version = str(award["badge_version"])
    defn = _load_sqlite_definition(sqlite, badge_id, badge_version)
    code_defn = get_badge_definition(badge_id, badge_version)
    expected_fp = None
    if code_defn:
        expected_fp = code_defn.get("content_fingerprint")
    stored_fp = (defn or {}).get("content_fingerprint") if defn else None
    award_fp = award.get("definition_fingerprint") or ""
    fp_match = True
    if expected_fp and award_fp and award_fp != expected_fp:
        fp_match = False
    if expected_fp and stored_fp and stored_fp != expected_fp:
        fp_match = False

    domain = str((defn or {}).get("domain") or award.get("domain") or "")
    ge_payload, ge_blocking, ge_warnings = _validate_golden_for_badge(
        sqlite,
        defn=defn or {},
        run_id=award.get("golden_eval_run_id"),
        stored_pece_id=award.get("confidence_evidence_id"),
        target_stage=target_stage,
    )
    task_evidence = _task_evidence(sqlite, agent_id, domain) if domain else {
        "required": False,
        "trusted_task_count": 0,
        "distinct_task_count": 0,
        "last_success_at": None,
    }
    if defn and not defn.get("required_task_evidence"):
        task_evidence["required"] = False

    kuzu_present = len(kuzu_matches) > 0
    classification, blocking, warnings, qualifies = _classify_award(
        award=award,
        defn=defn,
        sqlite_present=True,
        kuzu_present=kuzu_present,
        kuzu_count=len(kuzu_matches),
        ge_blocking=ge_blocking,
        task_evidence=task_evidence,
        policy=policy,
        definition_fp_match=fp_match,
    )
    warnings.extend(ge_warnings)
    if classification in _OPERATOR_GRANT_SOURCES:
        qualifies = False

    operator_action = str(award.get("operator_action") or "none")
    operator_present = operator_action not in {"", "none"}
    effect = "none"
    if classification == "operator_granted":
        effect = "forced_award"
    elif classification == "operator_confirmed":
        effect = "confirmation_only"

    fresh = True
    if "badge_stale" in blocking or any("stale" in b for b in blocking):
        fresh = False

    kuzu_consistent = True
    if kuzu_present and len(kuzu_matches) > 1:
        kuzu_consistent = False
    if kuzu_present and domain:
        kuzu_domains = {str(m.get("domain") or "") for m in kuzu_matches}
        if domain not in kuzu_domains and any(kuzu_domains):
            kuzu_consistent = False
            if "inconsistent" not in classification:
                classification = "inconsistent"
                blocking.append("sqlite_kuzu_domain_mismatch")
                qualifies = False
    if str(award.get("status")) == "revoked" and kuzu_present:
        classification = "inconsistent"
        blocking.append("revoked_sqlite_active_kuzu")
        qualifies = False
        kuzu_consistent = False
    if not kuzu_present and policy.get("require_sqlite_kuzu_consistency"):
        qualifies = False
        blocking.append("kuzu_projection_required")
        kuzu_consistent = False
    elif not kuzu_present:
        warnings.append("kuzu_projection_missing")

    return {
        "badge_id": badge_id,
        "badge_version": badge_version,
        "domain": domain,
        "current_status": str(award.get("status") or "active"),
        "classification": classification,
        "qualification_policy_version": (defn or {}).get("qualification_policy_version"),
        "award_event_id": award.get("award_event_id"),
        "governance_actor": award.get("governance_actor"),
        "operator_action_present": operator_present,
        "operator_action_effect": effect,
        "golden_eval": ge_payload,
        "task_evidence": task_evidence,
        "sqlite_present": True,
        "kuzu_present": kuzu_present,
        "kuzu_relationship_type": "AGENT_EARNED_BADGE" if kuzu_present else None,
        "kuzu_consistent": kuzu_consistent,
        "fresh": fresh,
        "qualifies_for_evolution": qualifies,
        "blocking_reasons": blocking,
        "warnings": warnings,
        "source_fingerprint": _stable_digest(
            {
                "award_event_id": award.get("award_event_id"),
                "badge_id": badge_id,
                "badge_version": badge_version,
                "classification": classification,
                "ge": ge_payload.get("run_id"),
                "qualifies": qualifies,
            }
        ),
    }


def _aggregate_decision(
    *,
    required: bool,
    required_count: int,
    qualifying: list[dict[str, Any]],
    selected: list[dict[str, Any]],
    required_domains: list[str],
    policy: dict[str, Any],
) -> tuple[str, bool, list[str]]:
    blocking: list[str] = []
    if not required:
        return "not_required", True, blocking

    qualifying_domains = sorted(
        {str(b.get("domain")) for b in qualifying if b.get("domain")}
    )
    missing_domains = [d for d in required_domains if d not in qualifying_domains]

    if any(b.get("classification") == "inconsistent" for b in selected):
        return "blocked_inconsistent", False, ["inconsistent_badge_evidence"]
    if any(b.get("classification") == "operator_granted" for b in selected) and not qualifying:
        if required_count > 0:
            return "blocked_operator_granted", False, ["operator_granted_badge"]
    if any(b.get("classification") == "stale" for b in selected) and len(qualifying) < required_count:
        return "blocked_stale_evidence", False, ["stale_badge_evidence"]

    failed_ge = [
        b
        for b in selected
        if any("benchmark_failed" in r or "domain_score" in r for r in (b.get("blocking_reasons") or []))
    ]
    if failed_ge and len(qualifying) < required_count:
        return "blocked_failed_domain_eval", False, ["failed_domain_eval"]

    missing_ge = [
        b
        for b in selected
        if any("missing_domain" in r or "missing_domain_golden" in r for r in (b.get("blocking_reasons") or []))
    ]
    if missing_ge and len(qualifying) < required_count:
        return "blocked_missing_domain_evidence", False, ["missing_domain_evidence"]

    untrusted = [
        b
        for b in selected
        if any("pece" in r for r in (b.get("blocking_reasons") or []))
    ]
    if untrusted and len(qualifying) < required_count:
        return "blocked_untrusted_badge", False, ["untrusted_badge_pece"]

    if len(qualifying) < required_count or missing_domains:
        blocking.append(
            f"qualifying_badges:{len(qualifying)}<{required_count}"
            + (f"; missing_domains:{','.join(missing_domains)}" if missing_domains else "")
        )
        return "blocked_missing_badge", False, blocking

    if selected and all(
        b.get("classification") in {"legacy_unknown", "unsupported"} for b in selected
    ) and not qualifying:
        return "blocked_untrusted_badge", False, ["no_qualifying_provenance"]

    warnings_only = any(b.get("warnings") for b in qualifying) and all(
        b.get("qualifies_for_evolution") for b in qualifying
    )
    if warnings_only and not policy.get("require_sqlite_kuzu_consistency"):
        return "watch", True, blocking
    return "satisfied", True, blocking


def build_domain_badge_evidence(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection | None,
    *,
    agent_id: str,
    current_stage: str | None,
    target_stage: str | None = None,
) -> dict[str, Any]:
    """Project domain-badge readiness evidence. Read-only."""
    policy = stage_domain_badge_policy(current_stage)
    required_count = int(policy.get("required_badge_count") or 0)
    required_domains = list(policy.get("required_domains") or [])
    required = required_count > 0 or bool(required_domains)

    awards = _load_sqlite_awards(sqlite, agent_id)
    kuzu_items = _kuzu_badges(kuzu_conn, agent_id)
    kuzu_by_id: dict[str, list[dict[str, Any]]] = {}
    for item in kuzu_items:
        kuzu_by_id.setdefault(str(item["badge_id"]), []).append(item)

    badges: list[dict[str, Any]] = []
    covered_kuzu: set[str] = set()
    for award in awards:
        bid = str(award["badge_id"])
        matches = kuzu_by_id.get(bid, [])
        covered_kuzu.add(bid)
        badges.append(
            _inspect_badge(
                sqlite,
                agent_id=agent_id,
                award=award,
                kuzu_matches=matches,
                policy=policy,
                target_stage=target_stage or policy.get("current_stage"),
            )
        )

    for bid, matches in kuzu_by_id.items():
        if bid in covered_kuzu:
            continue
        badges.append(
            _inspect_badge(
                sqlite,
                agent_id=agent_id,
                award=None,
                kuzu_matches=matches,
                policy=policy,
                target_stage=target_stage,
                kuzu_only=True,
            )
        )

    # Deterministic order
    badges.sort(
        key=lambda b: (
            str(b.get("badge_id") or ""),
            str(b.get("badge_version") or ""),
            str(b.get("award_event_id") or ""),
        )
    )

    qualifying = [b for b in badges if b.get("qualifies_for_evolution")]
    decision, satisfied, agg_blocking = _aggregate_decision(
        required=required,
        required_count=required_count,
        qualifying=qualifying,
        selected=badges,
        required_domains=required_domains,
        policy=policy,
    )

    blocking_reasons = list(agg_blocking)
    if required and not satisfied:
        for badge in badges:
            for reason in badge.get("blocking_reasons") or []:
                line = f"badge:{badge.get('badge_id')}:{reason}"
                if line not in blocking_reasons:
                    blocking_reasons.append(line)

    warnings: list[str] = []
    for badge in badges:
        for warning in badge.get("warnings") or []:
            if warning not in warnings:
                warnings.append(warning)

    fingerprint = _stable_digest(
        {
            "agent_id": agent_id,
            "stage": current_stage,
            "decision": decision,
            "badges": [b.get("source_fingerprint") for b in badges],
            "required_count": required_count,
            "qualifying": len(qualifying),
        }
    )

    return {
        "classification": "integrated",
        "decision": decision,
        "required": required,
        "satisfied": satisfied,
        "selected_badge_count": len(badges),
        "qualifying_badge_count": len(qualifying),
        "operator_granted_count": sum(
            1 for b in badges if b.get("classification") == "operator_granted"
        ),
        "legacy_unknown_count": sum(
            1 for b in badges if b.get("classification") == "legacy_unknown"
        ),
        "stale_count": sum(1 for b in badges if b.get("classification") == "stale"),
        "inconsistent_count": sum(
            1 for b in badges if b.get("classification") == "inconsistent"
        ),
        "active_domain_badge_count": sum(
            1 for b in badges if b.get("current_status") == "active" and b.get("sqlite_present")
        ),
        "badges_missing_domain_eval_count": sum(
            1
            for b in badges
            if any("missing_domain" in r for r in (b.get("blocking_reasons") or []))
        ),
        "badges_with_failed_domain_eval_count": sum(
            1
            for b in badges
            if any("benchmark_failed" in r or "domain_score" in r for r in (b.get("blocking_reasons") or []))
        ),
        "badges_missing_pece_count": sum(
            1
            for b in badges
            if any("pece" in r for r in (b.get("blocking_reasons") or []))
        ),
        "badge_projection_drift_count": sum(
            1 for b in badges if "kuzu_projection_missing" in (b.get("warnings") or [])
        ),
        "required_badge_count": required_count,
        "required_domains": required_domains,
        "qualifying_domains": sorted(
            {str(b.get("domain")) for b in qualifying if b.get("domain")}
        ),
        "blocking_reasons": blocking_reasons,
        "warnings": warnings,
        "source_fingerprint": fingerprint,
        "policy": policy,
        "active_definitions": [
            {
                "badge_id": d["badge_id"],
                "badge_version": d["badge_version"],
                "domain": d["domain"],
                "status": d["status"],
                "content_fingerprint": d["content_fingerprint"],
            }
            for d in list_active_badge_definitions()
        ],
        "badges": badges,
    }


def readiness_domain_badge_block(
    evidence: dict[str, Any],
    *,
    current_stage: str,
) -> tuple[bool, bool, list[str], list[str]]:
    """Return required, satisfied, blocking_lines, warning_lines for readiness."""
    policy = stage_domain_badge_policy(current_stage)
    required = bool(evidence.get("required"))
    if not required:
        return False, True, [], list(evidence.get("warnings") or [])

    decision = str(evidence.get("decision") or "limited")
    satisfied = bool(evidence.get("satisfied"))
    blocking: list[str] = []
    if not satisfied:
        reasons = list(evidence.get("blocking_reasons") or [])
        if decision == "blocked_missing_badge":
            blocking.append(
                f"Evolution blocked: domain badge evidence missing "
                f"({evidence.get('qualifying_badge_count', 0)}/"
                f"{evidence.get('required_badge_count', 0)} qualifying)."
            )
        elif decision == "blocked_operator_granted":
            blocking.append(
                "Evolution blocked: required domain badge is operator-granted."
            )
        elif decision == "blocked_failed_domain_eval":
            blocking.append(
                "Evolution blocked: domain badge linked Golden Eval failed policy."
            )
        elif decision == "blocked_untrusted_badge":
            blocking.append(
                "Evolution blocked: domain badge evaluation evidence is untrusted."
            )
        elif decision == "blocked_stale_evidence":
            blocking.append("Evolution blocked: domain badge evidence is stale.")
        elif decision == "blocked_inconsistent":
            blocking.append("Evolution blocked: domain badge stores are inconsistent.")
        elif decision == "blocked_missing_domain_evidence":
            blocking.append(
                "Evolution blocked: domain badge lacks authoritative domain evaluation."
            )
        else:
            blocking.append(
                reasons[0]
                if reasons
                else f"Evolution blocked: domain badge decision={decision}."
            )
        for line in reasons[:5]:
            if line not in blocking:
                blocking.append(line)
    warnings = list(evidence.get("warnings") or [])
    _ = policy  # reserved for future stage-specific watch rules
    return required, satisfied, blocking, warnings
