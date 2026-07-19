"""Evolution-safe Brain Health gate projection (D-084).

Read-only adapter: consumes Brain Health once per readiness request and returns a
deterministic gate decision without mutating Brain Health or evolution state.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import UTC, datetime
from typing import Any

import kuzu

from app.services.brain_health_service import build_brain_health

GateStatus = str
BrainHealthSourceStatus = str

# Canonical Brain Health categories safe for evolution gating (non-circular).
GATING_CATEGORY_KEYS: tuple[str, ...] = (
    "sqlite_health",
    "kuzu_health",
    "sync_health",
    "skill_health",
    "knowledge_health",
    "embedding_health",
    "audit_health",
    "learning_health",
    "dedupe_link_health",
    "archive_outcome_health",
)

# Categories excluded from evolution gating — would create self-referential loops.
EXCLUDED_CATEGORY_SPECS: dict[str, str] = {
    "evolution_readiness": (
        "Category depends on evolution readiness and would create a "
        "self-referential evolution readiness gate."
    ),
    "evolution_pipeline": (
        "Category depends on evolution state and would create a "
        "self-referential evolution readiness gate."
    ),
    "evolution_signal_audit": (
        "Evolution signal integration audit is inspection-only and must not "
        "feed back into readiness gating."
    ),
}

# Provenance tokens that indicate evolution-derived evidence inside a category payload.
_EVOLUTION_PROVENANCE_TOKENS: frozenset[str] = frozenset(
    {
        "evolution_readiness",
        "evolution_readiness_service",
        "evolution_governance",
        "evolution_event",
        "evolution_stage",
        "avatar_evolution",
        "evolution_signal_integration",
    }
)

_CRITICAL_STATUSES: frozenset[str] = frozenset({"blocked", "degraded"})
_BLOCKING_METRIC_STATUSES: frozenset[str] = frozenset(
    {"blocked", "degraded", "missing_signal"}
)
_OPTIONAL_MISSING_METRICS: frozenset[str] = frozenset(
    {
        "conflict_count",
        "stale_embedding_count",
        "failed_embedding_count",
        "dedupe_link_missing_signal_count",
    }
)

# Stage policy: whether watch-level Brain Health may satisfy the gate.
# Keys are current evolution stage (transition source), not target.
_STAGE_WATCH_POLICY: dict[str, bool] = {
    "Hatchling": True,  # first governed evolution — watch passes with warning
    "Trained": False,
    "Specialist": False,
    "Veteran": False,
    "Elite": False,
}


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _stable_digest(payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()[:16]


def _category_label(key: str) -> str:
    return key.replace("_health", "").replace("_", " ")


def _iter_category_metrics(category: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    metrics: list[tuple[str, dict[str, Any]]] = []
    for name, value in category.items():
        if name == "status":
            continue
        if isinstance(value, dict) and "status" in value:
            metrics.append((name, value))
    return metrics


def _category_has_evolution_provenance(category: dict[str, Any]) -> bool:
    blob = json.dumps(category, default=str).lower()
    return any(token in blob for token in _EVOLUTION_PROVENANCE_TOKENS)


def _resolve_excluded_categories(
    brain_health: dict[str, Any],
) -> list[dict[str, str]]:
    excluded: list[dict[str, str]] = []
    for key, reason in EXCLUDED_CATEGORY_SPECS.items():
        if key in brain_health:
            excluded.append({"category": key, "reason": reason})
    for key in brain_health:
        if not key.endswith("_health") and key not in EXCLUDED_CATEGORY_SPECS:
            continue
        if key in GATING_CATEGORY_KEYS:
            continue
        category = brain_health.get(key)
        if isinstance(category, dict) and _category_has_evolution_provenance(category):
            excluded.append(
                {
                    "category": key,
                    "reason": (
                        f"Excluded category: {key}. Category payload references "
                        "evolution-derived provenance."
                    ),
                }
            )
    return excluded


def _source_fingerprint(
    brain_health: dict[str, Any],
    *,
    gating_categories: list[str],
    excluded_categories: list[dict[str, str]],
) -> str:
    parts: list[dict[str, Any]] = []
    for key in gating_categories:
        category = brain_health.get(key) or {}
        parts.append(
            {
                "category": key,
                "status": category.get("status"),
                "metrics": {
                    name: metric.get("status")
                    for name, metric in _iter_category_metrics(category)
                },
            }
        )
    parts.append({"excluded": [item["category"] for item in excluded_categories]})
    parts.append({"overall": brain_health.get("overall_status")})
    parts.append({"missing": sorted(brain_health.get("missing_signals") or [])})
    return _stable_digest(parts)


def _map_aggregate_gate_status(
    *,
    brain_health: dict[str, Any],
    gating_categories: list[str],
    excluded_categories: list[dict[str, str]],
    cycle_detected: bool,
) -> tuple[GateStatus, BrainHealthSourceStatus, list[str], list[str], list[dict[str, str]]]:
    if cycle_detected:
        return (
            "block",
            str(brain_health.get("overall_status") or "blocked"),
            ["Brain Health dependency cycle detected for evolution gating."],
            [],
            [],
        )

    overall = str(brain_health.get("overall_status") or "missing_signal")
    blocking_reasons: list[str] = []
    warning_reasons: list[str] = []
    provenance: list[dict[str, str]] = []

    for key in gating_categories:
        category = brain_health.get(key) or {}
        label = _category_label(key)
        status = str(category.get("status") or "missing_signal")
        provenance.append({"category": key, "status": status})

        if status in _CRITICAL_STATUSES:
            blocking_reasons.append(
                f"Brain Health reports {status} {label} integrity."
            )
        elif status == "missing_signal":
            blocking_reasons.append(
                f"Brain Health missing required integrity evidence for {label}."
            )
        elif status == "limited":
            warning_reasons.append(f"Brain Health {label} evidence is limited.")
        elif status == "watch":
            warning_reasons.append(f"Brain Health {label} has non-critical warnings.")

        for metric_name, metric in _iter_category_metrics(category):
            metric_status = str(metric.get("status") or "healthy")
            if metric_status in _BLOCKING_METRIC_STATUSES:
                reason = metric.get("reason") or metric_name.replace("_", " ")
                if metric_status == "missing_signal" and metric_name in _OPTIONAL_MISSING_METRICS:
                    warning_reasons.append(
                        f"Brain Health optional metric unavailable: {reason}."
                    )
                    continue
                if metric_status == "blocked":
                    blocking_reasons.append(f"Brain Health blocked metric: {reason}.")
                elif metric_status == "degraded":
                    blocking_reasons.append(f"Brain Health degraded metric: {reason}.")
                elif metric_status == "missing_signal":
                    blocking_reasons.append(
                        f"Brain Health missing critical metric: {reason}."
                    )

    if overall == "blocked" or blocking_reasons:
        gate_status: GateStatus = "block"
    elif overall == "degraded":
        gate_status = "block"
        if not blocking_reasons:
            blocking_reasons.append("Brain Health aggregate status is degraded.")
    elif overall == "missing_signal":
        gate_status = "missing_signal"
        if not blocking_reasons:
            blocking_reasons.append(
                "Authoritative Brain Health evidence is unavailable."
            )
    elif overall == "limited":
        gate_status = "limited"
        if not warning_reasons:
            warning_reasons.append("Brain Health is partially available.")
    elif overall == "watch":
        gate_status = "watch"
    elif overall == "healthy":
        gate_status = "pass"
    else:
        gate_status = "missing_signal"
        blocking_reasons.append("Brain Health returned an unrecognized aggregate status.")

    for item in excluded_categories:
        provenance.append(
            {
                "category": item["category"],
                "status": "excluded",
                "reason": item["reason"],
            }
        )

    return gate_status, overall, blocking_reasons, warning_reasons, provenance


def gate_satisfied_for_stage(
    gate_status: GateStatus,
    *,
    current_stage: str,
) -> bool:
    if gate_status == "pass":
        return True
    if gate_status == "watch":
        return _STAGE_WATCH_POLICY.get(current_stage, False)
    return False


def build_evolution_brain_health_gate(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    agent_id: str,
    *,
    current_stage: str,
    brain_health_snapshot: dict[str, Any] | None = None,
    allow_rebuild: bool = True,
) -> dict[str, Any]:
    """Project Brain Health into an evolution-safe gate snapshot (read-only)."""
    generated_at = _utc_now_iso()
    if brain_health_snapshot is None:
        if not allow_rebuild:
            return {
                "status": "missing_signal",
                "brain_health_status": "missing_signal",
                "gating_categories": [],
                "excluded_categories": [],
                "blocking_reasons": [
                    "Authoritative Brain Health evidence is unavailable."
                ],
                "warning_reasons": [],
                "source_generated_at": generated_at,
                "source_fingerprint": _stable_digest({"unavailable": True}),
                "provenance": [],
                "cycle_detected": False,
                "current_stage": current_stage,
                "watch_allowed": _STAGE_WATCH_POLICY.get(current_stage, False),
            }
        try:
            brain_health_snapshot = build_brain_health(sqlite, kuzu_conn, agent_id)
        except Exception as exc:
            return {
                "status": "missing_signal",
                "brain_health_status": "missing_signal",
                "gating_categories": [],
                "excluded_categories": [],
                "blocking_reasons": [
                    f"Brain Health could not be generated: {exc.__class__.__name__}."
                ],
                "warning_reasons": [],
                "source_generated_at": generated_at,
                "source_fingerprint": _stable_digest({"unavailable": True}),
                "provenance": [],
                "cycle_detected": False,
                "current_stage": current_stage,
                "watch_allowed": _STAGE_WATCH_POLICY.get(current_stage, False),
            }

    excluded_categories = _resolve_excluded_categories(brain_health_snapshot)
    gating_categories = [
        key
        for key in GATING_CATEGORY_KEYS
        if key in brain_health_snapshot and key not in {e["category"] for e in excluded_categories}
    ]

    cycle_detected = any(
        item["category"] in brain_health_snapshot for item in excluded_categories
    )

    (
        gate_status,
        source_status,
        blocking_reasons,
        warning_reasons,
        provenance,
    ) = _map_aggregate_gate_status(
        brain_health=brain_health_snapshot,
        gating_categories=gating_categories,
        excluded_categories=excluded_categories,
        cycle_detected=cycle_detected,
    )

    fingerprint = _source_fingerprint(
        brain_health_snapshot,
        gating_categories=gating_categories,
        excluded_categories=excluded_categories,
    )

    # Deduplicate reason lists while preserving order.
    blocking_reasons = list(dict.fromkeys(blocking_reasons))
    warning_reasons = list(dict.fromkeys(warning_reasons))

    return {
        "status": gate_status,
        "brain_health_status": source_status,
        "gating_categories": gating_categories,
        "excluded_categories": excluded_categories,
        "blocking_reasons": blocking_reasons,
        "warning_reasons": warning_reasons,
        "source_generated_at": generated_at,
        "source_fingerprint": fingerprint,
        "provenance": provenance,
        "cycle_detected": cycle_detected,
        "current_stage": current_stage,
        "watch_allowed": _STAGE_WATCH_POLICY.get(current_stage, False),
    }


def readiness_brain_health_block(
    gate: dict[str, Any],
    *,
    current_stage: str,
) -> tuple[bool, bool, list[str], list[str]]:
    """Return required, satisfied, blocking lines, warning lines for readiness."""
    gate_status = str(gate.get("status") or "missing_signal")
    satisfied = gate_satisfied_for_stage(gate_status, current_stage=current_stage)
    blocking_lines: list[str] = []
    warning_lines: list[str] = list(gate.get("warning_reasons") or [])

    if gate.get("cycle_detected"):
        blocking_lines.append(
            "Evolution blocked: Brain Health dependency cycle detected."
        )
    elif gate_status == "pass":
        blocking_lines = []
        warning_lines = list(gate.get("warning_reasons") or [])
    elif gate_status == "watch" and satisfied:
        warning_lines.append(
            "Brain Health gate passed with warnings: target stage allows watch-level health."
        )
    elif gate_status == "watch" and not satisfied:
        blocking_lines.append(
            "Evolution blocked: Brain Health watch status is not permitted at this stage."
        )
    elif gate_status == "block":
        for reason in gate.get("blocking_reasons") or []:
            if reason.startswith("Evolution blocked:"):
                blocking_lines.append(reason)
            else:
                blocking_lines.append(f"Evolution blocked: {reason}")
        if not blocking_lines:
            blocking_lines.append(
                "Evolution blocked: Brain Health reports critical integrity failures."
            )
    elif gate_status == "missing_signal":
        blocking_lines.append(
            "Evolution blocked: authoritative Brain Health evidence is unavailable."
        )
    elif gate_status == "limited":
        blocking_lines.append(
            "Evolution blocked: Brain Health evidence is limited for evolution gating."
        )
    else:
        blocking_lines.append(
            "Evolution blocked: Brain Health gate returned an unknown status."
        )

    if gate_status == "pass" and not blocking_lines:
        met_line = "Brain Health gate passed: all required integrity categories are healthy."
        return True, True, [], [met_line] if not warning_lines else warning_lines

    return True, satisfied and not blocking_lines, blocking_lines, warning_lines
