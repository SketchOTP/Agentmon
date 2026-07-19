"""Read-only dedupe link influence on Brain Health and proposals (D-079).

Uses D-078 readiness results to adjust visibility/severity only. Never mutates
skills, unknowns, Kuzu graph, move selection, XP, evolution, or avatar state.
"""

from __future__ import annotations

from typing import Any

# Readiness builder imported lazily to avoid circular import with brain_deduper_proposal_service.

PROPOSAL_TYPE_TO_LINK_TYPE: dict[str, str] = {
    "duplicate_skills": "SKILL_DUPLICATES_SKILL",
    "duplicate_unknowns": "UNKNOWN_DUPLICATES_UNKNOWN",
    "duplicate_tombstone_resurrection_risk": "SKILL_HAS_TOMBSTONE",
}

READINESS_INFLUENCE_NOTE = (
    "Readiness influence: visible only. "
    "Allowed future influence: Brain Health scoring / proposal severity. "
    "Forbidden current influence: move selection / archive / merge / lifecycle mutation."
)

BEHAVIOR_MUTATION_FORBIDDEN = (
    "Behavior mutation is forbidden: move selection, skill/unknown lifecycle, "
    "merge, archive, and graph writes are not affected."
)

_SEVERITY_LADDER = ("low", "medium", "high", "blocked")
_READY_HEALTH_LABELS = frozenset({"ready_for_health_influence", "ready_for_proposal_influence"})
_DEFAULT_FORBIDDEN = (
    "move_selection",
    "skill_status_mutation",
    "automatic_archive",
    "unknown_status_mutation",
)
_INFLUENCE_BRAIN_HEALTH = "brain_health_scoring"


def _metric(
    value: int | float | bool | str | None,
    *,
    status: str = "healthy",
    reason: str | None = None,
) -> dict[str, Any]:
    return {"value": value, "status": status, "reason": reason}


def _candidate_pair_key(candidate_refs: list[dict[str, Any]]) -> tuple[str, str]:
    ids = sorted(str(ref["id"]) for ref in candidate_refs)
    if len(ids) < 2:
        return ("", "")
    return (ids[0], ids[1])


def _readiness_index(items: list[dict[str, Any]]) -> dict[tuple[str, tuple[str, str]], dict[str, Any]]:
    index: dict[tuple[str, tuple[str, str]], dict[str, Any]] = {}
    for item in items:
        refs = item.get("candidate_refs") or []
        key = (str(item["link_type"]), _candidate_pair_key(refs))
        index[key] = item
    return index


def _proposal_pair_key(proposal: dict[str, Any]) -> tuple[str, str]:
    return tuple(
        sorted(
            [
                str(proposal["candidate_a"]["id"]),
                str(proposal["candidate_b"]["id"]),
            ]
        )
    )  # type: ignore[return-value]


def _bump_severity(current: str, steps: int = 1) -> str:
    if current not in _SEVERITY_LADDER:
        current = "low"
    idx = _SEVERITY_LADDER.index(current)
    return _SEVERITY_LADDER[min(idx + steps, len(_SEVERITY_LADDER) - 1)]


def _health_status_from_readiness(
    items: list[dict[str, Any]],
    missing_signals: list[str],
) -> str:
    if "dedupe_links_scan" in missing_signals:
        return "missing_signal"
    if not items:
        return "healthy"
    labels = {str(item["readiness_label"]) for item in items}
    if "blocked" in labels:
        return "blocked"
    if labels & {"not_ready", "watch"}:
        return "watch"
    if labels <= _READY_HEALTH_LABELS:
        return "healthy"
    return "watch"


def _risk_summary_for_item(item: dict[str, Any]) -> dict[str, Any]:
    label = str(item["readiness_label"])
    link_type = str(item["link_type"])
    refs = item.get("candidate_refs") or []
    pair = " ↔ ".join(str(ref.get("label") or ref["id"]) for ref in refs)
    if label == "ready_for_proposal_influence":
        detail = (
            f"Governed {link_type} link for {pair} is ready for proposal influence; "
            "candidate duplicate review recommended."
        )
    elif label == "blocked":
        detail = f"Governed {link_type} link for {pair} is blocked from influence."
    elif label == "watch":
        detail = f"Governed {link_type} link for {pair} warrants watch-level duplicate evidence review."
    elif label in _READY_HEALTH_LABELS:
        detail = f"Governed {link_type} link for {pair} may inform Brain Health scoring."
    else:
        detail = f"Governed {link_type} link for {pair} is not ready for influence."

    blocking = item.get("blocking_reasons") or []
    if blocking:
        detail = f"{detail} Blockers: {'; '.join(blocking[:2])}."

    return {
        "readiness_id": item["readiness_id"],
        "link_type": link_type,
        "readiness_label": label,
        "confidence": item.get("confidence"),
        "summary": detail,
        "allowed_influence": ["brain_health_scoring", "proposal_severity"],
        "forbidden_influence": list(item.get("forbidden_current_influences") or _DEFAULT_FORBIDDEN),
        "explanation": (
            f"Influenced by readiness item {item['readiness_id']} ({label}). "
            f"Allowed: Brain Health scoring and proposal severity only. {BEHAVIOR_MUTATION_FORBIDDEN}"
        ),
    }


def build_dedupe_link_health_from_readiness(readiness: dict[str, Any]) -> dict[str, Any]:
    """Derive read-only dedupe-link health metrics from readiness payload."""
    items: list[dict[str, Any]] = list(readiness.get("items") or [])
    missing_signals: list[str] = list(readiness.get("missing_signals") or [])

    total = len(items)
    ready_count = sum(
        1 for item in items if str(item["readiness_label"]) in _READY_HEALTH_LABELS
    )
    blocked_count = sum(1 for item in items if str(item["readiness_label"]) == "blocked")
    missing_signal_count = sum(
        1
        for signal in missing_signals
        if signal in {"dedupe_links_scan", "embedding_similarity"}
    )

    category_status = _health_status_from_readiness(items, missing_signals)
    risk_summaries = [_risk_summary_for_item(item) for item in items[:15]]

    dup_status_metric = _metric(
        category_status,
        status=category_status,
        reason=None if category_status != "missing_signal" else "dedupe link scan unavailable",
    )

    statuses = [category_status]
    if blocked_count > 0:
        statuses.append("blocked")
    if ready_count > 0 and category_status == "watch":
        statuses.append("watch")

    from app.services.brain_health_service import _category_status

    return {
        "status": _category_status(*statuses),
        "duplicate_link_count": _metric(total),
        "ready_duplicate_link_count": _metric(ready_count),
        "blocked_duplicate_link_count": _metric(
            blocked_count,
            status="blocked" if blocked_count > 0 else "healthy",
        ),
        "duplicate_link_health_status": dup_status_metric,
        "dedupe_link_missing_signal_count": _metric(
            missing_signal_count,
            status="missing_signal" if missing_signal_count > 0 else "healthy",
        ),
        "duplicate_evidence_risk_summary": risk_summaries,
        "readiness_influence_note": READINESS_INFLUENCE_NOTE,
    }


def _find_readiness_for_proposal(
    proposal: dict[str, Any],
    index: dict[tuple[str, tuple[str, str]], dict[str, Any]],
) -> dict[str, Any] | None:
    link_type = PROPOSAL_TYPE_TO_LINK_TYPE.get(str(proposal.get("proposal_type") or ""))
    if not link_type:
        return None
    key = (link_type, _proposal_pair_key(proposal))
    return index.get(key)


def _severity_from_readiness_label(label: str, base_severity: str) -> str:
    if label == "ready_for_proposal_influence":
        return _bump_severity(base_severity, 1)
    if label == "blocked":
        return "blocked"
    if label == "watch":
        if base_severity == "low":
            return "medium"
        return base_severity
    if label in _READY_HEALTH_LABELS:
        if base_severity == "low":
            return "medium"
        return base_severity
    if label == "not_ready" and base_severity == "high":
        return "medium"
    return base_severity


def _influence_explanation(
    *,
    readiness_id: str,
    label: str,
    base_severity: str,
    adjusted_severity: str,
    blocking: list[str],
) -> str:
    parts = [
        f"This proposal severity is {adjusted_severity} (base {base_severity}) because "
        f"readiness item {readiness_id} has label {label}.",
    ]
    if label == "ready_for_proposal_influence":
        parts.append(
            "A governed duplicate link is ready for proposal influence; "
            "this is a recommended review, not a merge or archive action."
        )
    elif label == "watch":
        parts.append("Conflicting or partial duplicate evidence warrants watch-level review.")
    elif label == "blocked":
        parts.append("Duplicate link evidence is blocked from lifecycle or archive influence.")
    if blocking:
        parts.append(f"Blockers: {'; '.join(blocking[:2])}.")
    parts.append(BEHAVIOR_MUTATION_FORBIDDEN)
    return " ".join(parts)


def apply_readiness_influence_to_proposal(
    proposal: dict[str, Any],
    readiness_item: dict[str, Any] | None,
) -> dict[str, Any]:
    """Adjust proposal severity/explanation from readiness — does not change proposal_id."""
    if readiness_item is None:
        return proposal

    base_severity = str(proposal.get("severity") or "low")
    label = str(readiness_item["readiness_label"])
    adjusted = _severity_from_readiness_label(label, base_severity)
    blocking = list(readiness_item.get("blocking_reasons") or [])

    influence = {
        "readiness_id": readiness_item["readiness_id"],
        "readiness_label": label,
        "link_type": readiness_item["link_type"],
        "base_severity": base_severity,
        "adjusted_severity": adjusted,
        "allowed_influence": ["proposal_severity", "explanation"],
        "forbidden_influence": list(
            readiness_item.get("forbidden_current_influences") or _DEFAULT_FORBIDDEN
        ),
        "explanation": _influence_explanation(
            readiness_id=str(readiness_item["readiness_id"]),
            label=label,
            base_severity=base_severity,
            adjusted_severity=adjusted,
            blocking=blocking,
        ),
    }

    proposal = dict(proposal)
    proposal["severity"] = adjusted
    reasons = list(proposal.get("reasons") or [])
    reason_line = (
        f"Readiness influence ({label}): governed duplicate link informs severity only; "
        "not merge/archive/lifecycle."
    )
    if reason_line not in reasons:
        reasons.append(reason_line)
    proposal["reasons"] = reasons
    proposal["readiness_influence"] = influence
    return proposal


def apply_readiness_influence_to_proposals(
    proposals: list[dict[str, Any]],
    readiness_items: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    index = _readiness_index(readiness_items)
    adjusted: list[dict[str, Any]] = []
    for proposal in proposals:
        item = _find_readiness_for_proposal(proposal, index)
        adjusted.append(apply_readiness_influence_to_proposal(proposal, item))
    return adjusted


def load_readiness_for_influence(
    sqlite: Any,
    kuzu_conn: Any,
    agent_id: str,
) -> dict[str, Any]:
    """Load readiness payload for influence layers (read-only)."""
    from app.services.dedupe_link_influence_readiness_service import (
        build_dedupe_link_influence_readiness,
    )

    return build_dedupe_link_influence_readiness(sqlite, kuzu_conn, agent_id)


def readiness_allows_brain_health(items: list[dict[str, Any]]) -> bool:
    return any(_INFLUENCE_BRAIN_HEALTH in (item.get("allowed_future_influences") or []) for item in items)
