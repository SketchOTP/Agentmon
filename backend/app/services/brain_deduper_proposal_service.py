"""Read-only Brain Dedupe Proposals — duplicate candidate detection only (D-076)."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from typing import Any

import kuzu

from app.services.skillsmith_proposal_service import _normalize_name, _token_overlap_ratio

MAX_PROPOSALS = 20
MAX_SKILL_RECORDS = 80
MAX_UNKNOWN_RECORDS = 50
MAX_KUZU_NODE_RECORDS = 50
MIN_WATCH_OVERLAP = 0.5
HIGH_SIMILARITY = 0.93
MEDIUM_SIMILARITY = 0.86
PROCEDURE_OVERLAP_LIKELY = 0.6

COMPARE_SKILL_STATUSES = ("active", "probation", "mastered", "candidate", "proposed")
RECOMMENDED_ACTION = "Review for future governed merge or tombstone-safe archive."

ProposalDict = dict[str, Any]


def _kuzu_query_rows(
    kuzu_conn: kuzu.Connection,
    query: str,
    params: dict[str, Any] | None = None,
) -> list[list[Any]] | None:
    try:
        result = kuzu_conn.execute(query, params or {})
        rows: list[list[Any]] = []
        while result.has_next():
            rows.append(list(result.get_next()))
        return rows
    except Exception:
        return None


def _schema_similarity(left_json: str, right_json: str) -> float:
    left = str(left_json or "{}").strip()
    right = str(right_json or "{}").strip()
    if left == right and left != "{}":
        return 1.0
    return _token_overlap_ratio(left, right)


def _usage_context_similarity(
    *,
    domain_a: str,
    domain_b: str,
    purpose_a: str,
    purpose_b: str,
) -> float:
    domain_match = 1.0 if domain_a.strip().lower() == domain_b.strip().lower() else 0.0
    purpose_overlap = _token_overlap_ratio(purpose_a, purpose_b)
    if domain_match >= 1.0 and purpose_overlap >= 0.75:
        return round(max(domain_match, purpose_overlap), 2)
    return round((domain_match + purpose_overlap) / 2, 2)


def _strongest_similarity_signal(similarity: dict[str, Any]) -> str:
    if similarity.get("exact_name"):
        return "exact_name"
    if similarity.get("normalized_name"):
        return "normalized_name"
    best_key = "none"
    best_value = -1.0
    for key, value in similarity.items():
        if not key.endswith("_similarity") or value is None:
            continue
        try:
            numeric = float(value)
        except (TypeError, ValueError):
            continue
        if numeric > best_value:
            best_value = numeric
            best_key = key.replace("_similarity", "")
    if best_value < 0:
        return "none"
    return f"{best_key}:{best_value:.2f}"


def _proposal_id(
    proposal_type: str,
    candidate_a_id: str,
    candidate_b_id: str,
    strongest_signal: str,
) -> str:
    ordered_ids = sorted([candidate_a_id, candidate_b_id])
    payload = {
        "proposal_type": proposal_type,
        "candidate_ids": ordered_ids,
        "strongest_signal": strongest_signal,
    }
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:16]
    return f"bdp_{digest}"


def _severity_from_similarity(similarity: dict[str, Any]) -> str:
    if similarity.get("exact_name") or similarity.get("normalized_name"):
        return "high"
    scores = [
        float(value)
        for key, value in similarity.items()
        if key.endswith("_similarity") and value is not None
    ]
    if not scores:
        return "low"
    peak = max(scores)
    if peak >= HIGH_SIMILARITY:
        return "high"
    if peak >= MEDIUM_SIMILARITY:
        return "medium"
    return "low"


def _pair_key(id_a: str, id_b: str) -> tuple[str, str]:
    return tuple(sorted((id_a, id_b)))


def _make_pair_proposal(
    *,
    proposal_type: str,
    candidate_a: dict[str, str],
    candidate_b: dict[str, str],
    similarity: dict[str, Any],
    reasons: list[str],
) -> ProposalDict | None:
    peak_scores = [
        float(value)
        for key, value in similarity.items()
        if key.endswith("_similarity") and value is not None
    ]
    if not (
        similarity.get("exact_name")
        or similarity.get("normalized_name")
        or (peak_scores and max(peak_scores) >= MIN_WATCH_OVERLAP)
    ):
        return None

    strongest = _strongest_similarity_signal(similarity)
    return {
        "proposal_id": _proposal_id(
            proposal_type,
            candidate_a["id"],
            candidate_b["id"],
            strongest,
        ),
        "proposal_type": proposal_type,
        "severity": _severity_from_similarity(similarity),
        "status": "proposed",
        "candidate_a": candidate_a,
        "candidate_b": candidate_b,
        "similarity": similarity,
        "reasons": reasons,
        "recommended_action": RECOMMENDED_ACTION,
        "execution_supported": proposal_type
        in {
            "duplicate_skills",
            "duplicate_unknowns",
            "duplicate_tombstone_resurrection_risk",
        },
    }


def _skill_similarity(left: sqlite3.Row, right: sqlite3.Row) -> tuple[dict[str, Any], list[str]]:
    left_name = str(left["name"])
    right_name = str(right["name"])
    left_norm = _normalize_name(left_name)
    right_norm = _normalize_name(right_name)
    exact_name = left_name == right_name
    normalized_name = left_norm == right_norm and left_norm != ""

    procedure_sim = round(_token_overlap_ratio(str(left["procedure"]), str(right["procedure"])), 2)
    schema_sim = round(
        (
            _schema_similarity(str(left["inputs_schema_json"]), str(right["inputs_schema_json"]))
            + _schema_similarity(str(left["outputs_schema_json"]), str(right["outputs_schema_json"]))
        )
        / 2,
        2,
    )
    usage_sim = _usage_context_similarity(
        domain_a=str(left["domain"]),
        domain_b=str(right["domain"]),
        purpose_a=str(left["purpose"]),
        purpose_b=str(right["purpose"]),
    )

    similarity: dict[str, Any] = {
        "exact_name": exact_name,
        "normalized_name": normalized_name,
        "embedding_similarity": None,
        "procedure_similarity": procedure_sim if procedure_sim > 0 else None,
        "schema_similarity": schema_sim if schema_sim > 0 else None,
        "usage_context_similarity": usage_sim if usage_sim > 0 else None,
        "tombstone_similarity": None,
    }

    reasons: list[str] = []
    if exact_name:
        reasons.append("Exact names match")
    elif normalized_name:
        reasons.append("Normalized names match")
    if procedure_sim >= PROCEDURE_OVERLAP_LIKELY:
        reasons.append("Procedure text is highly similar")
    elif procedure_sim >= MIN_WATCH_OVERLAP:
        reasons.append("Procedure text shows partial overlap")
    if schema_sim >= MEDIUM_SIMILARITY:
        reasons.append("Input/output schemas are highly similar")
    if usage_sim >= MEDIUM_SIMILARITY:
        reasons.append("Same domain with highly similar purpose")

    return similarity, reasons


def _detect_duplicate_skills(sqlite: sqlite3.Connection) -> list[ProposalDict]:
    placeholders = ",".join("?" for _ in COMPARE_SKILL_STATUSES)
    rows = sqlite.execute(
        f"""
        SELECT id, name, purpose, domain, procedure, inputs_schema_json, outputs_schema_json
        FROM skills
        WHERE status IN ({placeholders})
        ORDER BY COALESCE(updated_at, created_at) DESC, id ASC
        LIMIT ?
        """,
        (*COMPARE_SKILL_STATUSES, MAX_SKILL_RECORDS),
    ).fetchall()
    if len(rows) < 2:
        return []

    proposals: list[ProposalDict] = []
    seen_pairs: set[tuple[str, str]] = set()

    by_normalized: dict[str, list[sqlite3.Row]] = {}
    for row in rows:
        key = _normalize_name(str(row["name"]))
        if not key:
            continue
        by_normalized.setdefault(key, []).append(row)

    for bucket in by_normalized.values():
        if len(bucket) < 2:
            continue
        for index, left in enumerate(bucket):
            for right in bucket[index + 1 :]:
                pair = _pair_key(str(left["id"]), str(right["id"]))
                if pair in seen_pairs:
                    continue
                seen_pairs.add(pair)
                similarity, reasons = _skill_similarity(left, right)
                proposal = _make_pair_proposal(
                    proposal_type="duplicate_skills",
                    candidate_a={"type": "skill", "id": str(left["id"]), "label": str(left["name"])},
                    candidate_b={"type": "skill", "id": str(right["id"]), "label": str(right["name"])},
                    similarity=similarity,
                    reasons=reasons,
                )
                if proposal:
                    proposals.append(proposal)

    for index, left in enumerate(rows):
        for right in rows[index + 1 :]:
            pair = _pair_key(str(left["id"]), str(right["id"]))
            if pair in seen_pairs:
                continue
            similarity, reasons = _skill_similarity(left, right)
            if similarity.get("exact_name") or similarity.get("normalized_name"):
                continue
            peak = max(
                [
                    float(value)
                    for key, value in similarity.items()
                    if key.endswith("_similarity") and value is not None
                ]
                or [0.0],
            )
            if peak < MIN_WATCH_OVERLAP:
                continue
            seen_pairs.add(pair)
            proposal = _make_pair_proposal(
                proposal_type="duplicate_skills",
                candidate_a={"type": "skill", "id": str(left["id"]), "label": str(left["name"])},
                candidate_b={"type": "skill", "id": str(right["id"]), "label": str(right["name"])},
                similarity=similarity,
                reasons=reasons,
            )
            if proposal:
                proposals.append(proposal)

    return proposals


def _detect_duplicate_unknowns(sqlite: sqlite3.Connection) -> list[ProposalDict]:
    rows = sqlite.execute(
        """
        SELECT id, description
        FROM unknowns
        ORDER BY updated_at DESC, id ASC
        LIMIT ?
        """,
        (MAX_UNKNOWN_RECORDS,),
    ).fetchall()
    if len(rows) < 2:
        return []

    proposals: list[ProposalDict] = []
    seen_pairs: set[tuple[str, str]] = set()
    by_normalized: dict[str, list[sqlite3.Row]] = {}
    for row in rows:
        key = _normalize_name(str(row["description"]))
        if not key:
            continue
        by_normalized.setdefault(key, []).append(row)

    for bucket in by_normalized.values():
        if len(bucket) < 2:
            continue
        for index, left in enumerate(bucket):
            for right in bucket[index + 1 :]:
                pair = _pair_key(str(left["id"]), str(right["id"]))
                if pair in seen_pairs:
                    continue
                seen_pairs.add(pair)
                left_desc = str(left["description"])
                right_desc = str(right["description"])
                exact = left_desc == right_desc
                normalized = _normalize_name(left_desc) == _normalize_name(right_desc)
                overlap = round(_token_overlap_ratio(left_desc, right_desc), 2)
                similarity = {
                    "exact_name": exact,
                    "normalized_name": normalized and not exact,
                    "embedding_similarity": None,
                    "procedure_similarity": None,
                    "schema_similarity": None,
                    "usage_context_similarity": overlap if overlap > 0 else None,
                    "tombstone_similarity": None,
                }
                reasons: list[str] = []
                if exact:
                    reasons.append("Exact unknown descriptions match")
                elif normalized:
                    reasons.append("Normalized unknown descriptions match")
                elif overlap >= MIN_WATCH_OVERLAP:
                    reasons.append("Unknown descriptions show partial overlap")
                proposal = _make_pair_proposal(
                    proposal_type="duplicate_unknowns",
                    candidate_a={"type": "unknown", "id": str(left["id"]), "label": left_desc[:80]},
                    candidate_b={"type": "unknown", "id": str(right["id"]), "label": right_desc[:80]},
                    similarity=similarity,
                    reasons=reasons,
                )
                if proposal:
                    proposals.append(proposal)
    return proposals


def _detect_knowledge_claim_duplicates(
    kuzu_conn: kuzu.Connection,
) -> tuple[list[ProposalDict], dict[str, Any] | None]:
    rows = _kuzu_query_rows(
        kuzu_conn,
        f"""
        MATCH (k:KnowledgeClaim)
        RETURN k.id, k.claim_text
        LIMIT {MAX_KUZU_NODE_RECORDS}
        """,
    )
    if rows is None:
        return [], {
            "metric": "duplicate_knowledge_claims",
            "status": "limited",
            "reason": "KnowledgeClaim query unavailable",
        }

    if len(rows) < 2:
        return [], None

    proposals: list[ProposalDict] = []
    seen_pairs: set[tuple[str, str]] = set()
    by_normalized: dict[str, list[tuple[str, str]]] = {}
    for row in rows:
        claim_id = str(row[0])
        claim_text = str(row[1] or "")
        key = _normalize_name(claim_text)
        if not key:
            continue
        by_normalized.setdefault(key, []).append((claim_id, claim_text))

    for bucket in by_normalized.values():
        if len(bucket) < 2:
            continue
        for index, left in enumerate(bucket):
            for right in bucket[index + 1 :]:
                pair = _pair_key(left[0], right[0])
                if pair in seen_pairs:
                    continue
                seen_pairs.add(pair)
                exact = left[1] == right[1]
                normalized = _normalize_name(left[1]) == _normalize_name(right[1])
                overlap = round(_token_overlap_ratio(left[1], right[1]), 2)
                similarity = {
                    "exact_name": exact,
                    "normalized_name": normalized and not exact,
                    "embedding_similarity": None,
                    "procedure_similarity": None,
                    "schema_similarity": None,
                    "usage_context_similarity": overlap if overlap > 0 else None,
                    "tombstone_similarity": None,
                }
                reasons: list[str] = []
                if exact:
                    reasons.append("Exact knowledge claim text matches")
                elif normalized:
                    reasons.append("Normalized knowledge claim text matches")
                elif overlap >= MIN_WATCH_OVERLAP:
                    reasons.append("Knowledge claim text shows partial overlap")
                proposal = _make_pair_proposal(
                    proposal_type="duplicate_knowledge_claims",
                    candidate_a={"type": "knowledge_claim", "id": left[0], "label": left[1][:80]},
                    candidate_b={"type": "knowledge_claim", "id": right[0], "label": right[1][:80]},
                    similarity=similarity,
                    reasons=reasons,
                )
                if proposal:
                    proposals.append(proposal)
    return proposals, None


def _detect_kuzu_skill_node_duplicates(
    kuzu_conn: kuzu.Connection,
) -> tuple[list[ProposalDict], dict[str, Any] | None]:
    rows = _kuzu_query_rows(
        kuzu_conn,
        f"""
        MATCH (s:Skill)
        RETURN s.id, s.name
        LIMIT {MAX_KUZU_NODE_RECORDS}
        """,
    )
    if rows is None:
        return [], {
            "metric": "duplicate_kuzu_nodes",
            "status": "unsupported_metric",
            "reason": "Kuzu Skill node duplicate scan not available",
        }
    if len(rows) < 2:
        return [], None

    proposals: list[ProposalDict] = []
    seen_pairs: set[tuple[str, str]] = set()
    by_normalized: dict[str, list[tuple[str, str]]] = {}
    for row in rows:
        node_id = str(row[0])
        node_name = str(row[1] or "")
        key = _normalize_name(node_name)
        if not key:
            continue
        by_normalized.setdefault(key, []).append((node_id, node_name))

    for bucket in by_normalized.values():
        if len(bucket) < 2:
            continue
        for index, left in enumerate(bucket):
            for right in bucket[index + 1 :]:
                pair = _pair_key(left[0], right[0])
                if pair in seen_pairs:
                    continue
                seen_pairs.add(pair)
                exact = left[1] == right[1]
                normalized = _normalize_name(left[1]) == _normalize_name(right[1])
                similarity = {
                    "exact_name": exact,
                    "normalized_name": normalized and not exact,
                    "embedding_similarity": None,
                    "procedure_similarity": None,
                    "schema_similarity": None,
                    "usage_context_similarity": None,
                    "tombstone_similarity": None,
                }
                reasons = ["Normalized Kuzu Skill node names match"] if normalized or exact else []
                if exact:
                    reasons = ["Exact Kuzu Skill node names match"]
                proposal = _make_pair_proposal(
                    proposal_type="duplicate_kuzu_nodes",
                    candidate_a={"type": "kuzu_skill", "id": left[0], "label": left[1][:80]},
                    candidate_b={"type": "kuzu_skill", "id": right[0], "label": right[1][:80]},
                    similarity=similarity,
                    reasons=reasons,
                )
                if proposal:
                    proposals.append(proposal)
    return proposals, None


def _detect_tombstone_resurrection_risk(sqlite: sqlite3.Connection) -> list[ProposalDict]:
    skills = sqlite.execute(
        f"""
        SELECT id, name, purpose, domain, procedure
        FROM skills
        WHERE status IN ({",".join("?" for _ in COMPARE_SKILL_STATUSES)})
        ORDER BY updated_at DESC
        LIMIT ?
        """,
        (*COMPARE_SKILL_STATUSES, MAX_SKILL_RECORDS),
    ).fetchall()
    tombstones = sqlite.execute(
        """
        SELECT id, old_skill_name, old_skill_purpose
        FROM skill_tombstones
        ORDER BY archived_at DESC
        LIMIT ?
        """,
        (MAX_SKILL_RECORDS,),
    ).fetchall()
    if not skills or not tombstones:
        return []

    proposals: list[ProposalDict] = []
    seen_pairs: set[tuple[str, str]] = set()
    for skill in skills:
        skill_id = str(skill["id"])
        skill_name = str(skill["name"])
        skill_norm = _normalize_name(skill_name)
        for tomb in tombstones:
            tomb_id = str(tomb["id"])
            tomb_name = str(tomb["old_skill_name"])
            tomb_purpose = str(tomb["old_skill_purpose"])
            tomb_norm = _normalize_name(tomb_name)
            pair = _pair_key(skill_id, tomb_id)
            if pair in seen_pairs:
                continue

            name_exact = skill_name == tomb_name
            name_normalized = skill_norm == tomb_norm and skill_norm != ""
            purpose_overlap = round(_token_overlap_ratio(str(skill["purpose"]), tomb_purpose), 2)
            name_overlap = round(_token_overlap_ratio(skill_name, tomb_name), 2)
            tombstone_sim = max(purpose_overlap, name_overlap)

            if not (name_exact or name_normalized or tombstone_sim >= MIN_WATCH_OVERLAP):
                continue

            seen_pairs.add(pair)
            reasons: list[str] = []
            if name_exact:
                reasons.append("Active skill name matches archived tombstone")
            elif name_normalized:
                reasons.append("Normalized active skill name matches tombstone")
            if purpose_overlap >= PROCEDURE_OVERLAP_LIKELY:
                reasons.append("Purpose overlaps archived tombstone purpose")
            elif name_overlap >= MIN_WATCH_OVERLAP:
                reasons.append("Name similarity to archived tombstone")

            similarity = {
                "exact_name": name_exact,
                "normalized_name": name_normalized and not name_exact,
                "embedding_similarity": None,
                "procedure_similarity": purpose_overlap if purpose_overlap > 0 else None,
                "schema_similarity": None,
                "usage_context_similarity": None,
                "tombstone_similarity": round(tombstone_sim, 2) if tombstone_sim > 0 else None,
            }
            proposal = _make_pair_proposal(
                proposal_type="duplicate_tombstone_resurrection_risk",
                candidate_a={"type": "skill", "id": skill_id, "label": skill_name},
                candidate_b={"type": "skill_tombstone", "id": tomb_id, "label": tomb_name},
                similarity=similarity,
                reasons=reasons,
            )
            if proposal:
                proposals.append(proposal)
    return proposals


def _dedupe_and_rank(proposals: list[ProposalDict]) -> list[ProposalDict]:
    seen_ids: set[str] = set()
    unique: list[ProposalDict] = []
    for proposal in proposals:
        proposal_id = str(proposal["proposal_id"])
        if proposal_id in seen_ids:
            continue
        seen_ids.add(proposal_id)
        unique.append(proposal)

    severity_order = {"blocked": 0, "high": 1, "medium": 2, "low": 3}

    def _confidence(proposal: ProposalDict) -> float:
        similarity = proposal.get("similarity") or {}
        if similarity.get("exact_name") or similarity.get("normalized_name"):
            return 1.0
        scores = [
            float(value)
            for key, value in similarity.items()
            if key.endswith("_similarity") and value is not None
        ]
        return max(scores) if scores else 0.0

    unique.sort(
        key=lambda proposal: (
            severity_order.get(str(proposal.get("severity")), 9),
            -_confidence(proposal),
            str(proposal.get("proposal_type")),
            str(proposal.get("proposal_id")),
        )
    )
    return unique[:MAX_PROPOSALS]


def _overall_status(proposals: list[ProposalDict]) -> str:
    if not proposals:
        return "healthy"
    severities = {str(proposal.get("severity")) for proposal in proposals}
    if "high" in severities:
        return "watch"
    if "medium" in severities:
        return "watch"
    return "healthy"


def build_brain_dedupe_proposals(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    agent_id: str,
) -> dict[str, Any]:
    """Derive bounded duplicate candidate proposals — read-only, no mutations."""
    scoped_agent_id = agent_id
    del agent_id  # reserved for future agent-scoped filters

    unsupported_metrics: list[dict[str, str]] = []
    missing_signals: list[str] = ["embedding_similarity"]

    unsupported_metrics.append(
        {
            "metric": "embedding_similarity",
            "status": "missing_signal",
            "reason": "Embedding similarity helpers and comparable metadata are not available",
        }
    )

    proposals: list[ProposalDict] = []
    proposals.extend(_detect_duplicate_skills(sqlite))
    proposals.extend(_detect_duplicate_unknowns(sqlite))
    proposals.extend(_detect_tombstone_resurrection_risk(sqlite))

    kuzu_available = _kuzu_query_rows(kuzu_conn, "RETURN 1") is not None
    if kuzu_available:
        claim_proposals, claim_unsupported = _detect_knowledge_claim_duplicates(kuzu_conn)
        proposals.extend(claim_proposals)
        if claim_unsupported:
            unsupported_metrics.append(claim_unsupported)

        kuzu_proposals, kuzu_unsupported = _detect_kuzu_skill_node_duplicates(kuzu_conn)
        proposals.extend(kuzu_proposals)
        if kuzu_unsupported:
            unsupported_metrics.append(kuzu_unsupported)
    else:
        unsupported_metrics.extend(
            [
                {
                    "metric": "duplicate_knowledge_claims",
                    "status": "unsupported_metric",
                    "reason": "Kuzu unavailable; knowledge claim duplicate scan skipped",
                },
                {
                    "metric": "duplicate_kuzu_nodes",
                    "status": "unsupported_metric",
                    "reason": "Kuzu unavailable; graph node duplicate scan skipped",
                },
            ]
        )
        missing_signals.append("kuzu_duplicate_scan")

    ranked = _dedupe_and_rank(proposals)
    from app.services.dedupe_link_influence_service import (
        apply_readiness_influence_to_proposals,
        load_readiness_for_influence,
    )

    readiness = load_readiness_for_influence(sqlite, kuzu_conn, scoped_agent_id)
    influenced = apply_readiness_influence_to_proposals(ranked, readiness.get("items") or [])
    return {
        "overall_status": _overall_status(influenced),
        "proposals": influenced,
        "unsupported_metrics": unsupported_metrics,
        "missing_signals": sorted(set(missing_signals)),
        "bounds": {
            "max_proposals": MAX_PROPOSALS,
            "max_skill_records": MAX_SKILL_RECORDS,
            "max_unknown_records": MAX_UNKNOWN_RECORDS,
            "max_kuzu_node_records": MAX_KUZU_NODE_RECORDS,
        },
        "inspection_note": (
            "Read-only Brain Dedupe Proposals. Dedupe link readiness may adjust "
            "severity and explanation only; no merge or mutation triggered."
        ),
    }
