"""Read-only AgentMon living state aggregation (D-072)."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

import kuzu

from app.services.avatar_image_regeneration_service import is_pending_manual_image_path
from app.services.evolution_readiness_service import evaluate_evolution_readiness
from app.services.post_battle_learning_service import (
    _CYCLE_ACTION,
    format_learning_summary_lines,
)
from app.services.xp_service import xp_required_for_next_level

RECENT_BATTLES_LIMIT = 10
RECENT_XP_LIMIT = 15
RECENT_MOVES_LIMIT = 5
RECENT_EVOLUTION_LIMIT = 5
RECENT_LEARNING_LIMIT = 10
TIMELINE_LIMIT = 25
IRRELEVANT_MIN_USAGE = 3
IRRELEVANT_RATIO_THRESHOLD = 0.5


def _count_skill_statuses(sqlite: sqlite3.Connection) -> dict[str, int]:
    rows = sqlite.execute(
        """
        SELECT status, COUNT(*) AS n
        FROM skills
        GROUP BY status
        """
    ).fetchall()
    counts = {
        "proposed": 0,
        "probation": 0,
        "active": 0,
        "mastered": 0,
        "rejected": 0,
        "candidate": 0,
    }
    for row in rows:
        status = str(row["status"])
        if status in counts:
            counts[status] = int(row["n"])
    return counts


def _recent_moves_by_status(
    sqlite: sqlite3.Connection,
    status: str,
    *,
    limit: int,
) -> list[dict[str, Any]]:
    rows = sqlite.execute(
        """
        SELECT id, name, status, updated_at
        FROM skills
        WHERE status = ?
        ORDER BY updated_at DESC
        LIMIT ?
        """,
        (status, limit),
    ).fetchall()
    return [
        {
            "skill_id": str(row["id"]),
            "name": str(row["name"]),
            "status": str(row["status"]),
            "updated_at": row["updated_at"],
        }
        for row in rows
    ]


def _recent_battles(
    sqlite: sqlite3.Connection,
    agent_id: str,
    *,
    limit: int,
) -> list[dict[str, Any]]:
    rows = sqlite.execute(
        """
        SELECT
            t.id AS task_id,
            t.user_prompt,
            t.status,
            t.completed_at,
            e.verdict,
            xl.xp_delta
        FROM tasks t
        JOIN task_attempts ta ON ta.task_id = t.id AND ta.agent_id = ?
        LEFT JOIN evaluations e ON e.task_attempt_id = ta.id
        LEFT JOIN xp_ledger xl ON xl.task_id = t.id AND xl.event_type = 'task_reward'
        ORDER BY COALESCE(t.completed_at, t.started_at, '') DESC
        LIMIT ?
        """,
        (agent_id, limit),
    ).fetchall()
    battles: list[dict[str, Any]] = []
    for row in rows:
        completed_at = row["completed_at"]
        battles.append(
            {
                "task_id": str(row["task_id"]),
                "user_prompt": str(row["user_prompt"]),
                "status": str(row["status"]),
                "verdict": row["verdict"],
                "xp_delta": int(row["xp_delta"]) if row["xp_delta"] is not None else None,
                "completed_at": completed_at,
                "timestamp_source": "completed_at" if completed_at else "inferred_order",
            }
        )
    return battles


def _recent_xp_events(
    sqlite: sqlite3.Connection,
    agent_id: str,
    *,
    limit: int,
) -> list[dict[str, Any]]:
    rows = sqlite.execute(
        """
        SELECT id, event_type, xp_delta, reason, task_id, created_at
        FROM xp_ledger
        WHERE agent_id = ?
        ORDER BY created_at DESC
        LIMIT ?
        """,
        (agent_id, limit),
    ).fetchall()
    return [
        {
            "xp_id": str(row["id"]),
            "event_type": str(row["event_type"]),
            "xp_delta": int(row["xp_delta"]),
            "reason": str(row["reason"]),
            "task_id": row["task_id"],
            "created_at": str(row["created_at"]),
        }
        for row in rows
    ]


def _recent_learning_cycles(
    sqlite: sqlite3.Connection,
    *,
    limit: int,
) -> list[dict[str, Any]]:
    rows = sqlite.execute(
        """
        SELECT resource, details_json, outcome, created_at
        FROM audit_log
        WHERE action = ?
        ORDER BY created_at DESC
        LIMIT ?
        """,
        (_CYCLE_ACTION, limit),
    ).fetchall()
    cycles: list[dict[str, Any]] = []
    for row in rows:
        resource = str(row["resource"])
        task_id = resource.removeprefix("task:")
        try:
            details = json.loads(str(row["details_json"] or "{}"))
        except json.JSONDecodeError:
            details = {}
        if not isinstance(details, dict):
            details = {}
        summary_lines = format_learning_summary_lines(details)
        cycles.append(
            {
                "task_id": task_id,
                "ran": bool(details.get("cycle_ran")),
                "reason": str(details.get("skipped_reason") or details.get("reason") or ""),
                "summary_lines": summary_lines,
                "errors": list(details.get("errors") or []),
                "created_at": str(row["created_at"]),
                "outcome": str(row["outcome"]),
            }
        )
    return cycles


def _evolution_trail(
    kuzu_conn: kuzu.Connection,
    agent_id: str,
    *,
    limit: int,
) -> list[dict[str, Any]]:
    result = kuzu_conn.execute(
        """
        MATCH (e:EvolutionEvent {agent_id: $agent_id})
        RETURN e.id AS id, e.from_stage AS from_stage, e.to_stage AS to_stage, e.created_at AS created_at
        ORDER BY e.created_at DESC
        LIMIT $limit
        """,
        {"agent_id": agent_id, "limit": limit},
    )
    events: list[dict[str, Any]] = []
    while result.has_next():
        row = result.get_next()
        event_id, from_stage, to_stage, created_at = row
        events.append(
            {
                "evolution_event_id": str(event_id),
                "from_stage": str(from_stage),
                "to_stage": str(to_stage),
                "created_at": str(created_at) if created_at else None,
                "timestamp_source": "kuzu_evolution_event",
            }
        )
    return events


def _avatar_events(
    sqlite: sqlite3.Connection,
    agent_id: str,
    *,
    limit: int,
) -> list[dict[str, Any]]:
    genome_rows = sqlite.execute(
        """
        SELECT id, version, created_at
        FROM avatar_genomes
        WHERE agent_id = ?
        ORDER BY created_at DESC
        LIMIT ?
        """,
        (agent_id, limit),
    ).fetchall()
    events: list[dict[str, Any]] = []
    for row in genome_rows:
        events.append(
            {
                "genome_id": str(row["id"]),
                "event_kind": "avatar_genome_created",
                "created_at": str(row["created_at"]),
                "image_path": None,
                "status": None,
            }
        )
    image_rows = sqlite.execute(
        """
        SELECT genome_id, image_path, created_at
        FROM avatar_images
        WHERE agent_id = ?
        ORDER BY created_at DESC
        LIMIT ?
        """,
        (agent_id, limit),
    ).fetchall()
    for row in image_rows:
        image_path = str(row["image_path"])
        status = (
            "pending_manual_image"
            if is_pending_manual_image_path(image_path)
            else "generated"
        )
        events.append(
            {
                "genome_id": str(row["genome_id"]),
                "event_kind": "avatar_image_recorded",
                "created_at": str(row["created_at"]),
                "image_path": image_path,
                "status": status,
            }
        )
    events.sort(key=lambda item: item.get("created_at") or "", reverse=True)
    return events[:limit]


def _current_form(
    sqlite: sqlite3.Connection,
    agent_row: sqlite3.Row,
) -> dict[str, Any]:
    genome_id = agent_row["current_avatar_genome_id"]
    form: dict[str, Any] = {
        "evolution_stage": str(agent_row["evolution_stage"]),
        "avatar_genome_id": genome_id,
        "avatar_genome_version": None,
        "avatar_prompt_ready": False,
        "avatar_image_status": "missing",
        "avatar_image_path": None,
    }
    if not genome_id:
        return form

    genome_row = sqlite.execute(
        "SELECT version, avatar_prompt FROM avatar_genomes WHERE id = ?",
        (genome_id,),
    ).fetchone()
    if genome_row:
        form["avatar_genome_version"] = int(genome_row["version"])
        form["avatar_prompt_ready"] = bool(str(genome_row["avatar_prompt"] or "").strip())

    image_row = sqlite.execute(
        """
        SELECT image_path FROM avatar_images
        WHERE genome_id = ?
        ORDER BY created_at DESC
        LIMIT 1
        """,
        (genome_id,),
    ).fetchone()
    if image_row is None:
        if form["avatar_prompt_ready"]:
            form["avatar_image_status"] = "missing"
        return form

    image_path = str(image_row["image_path"])
    form["avatar_image_path"] = image_path
    if is_pending_manual_image_path(image_path):
        form["avatar_image_status"] = "pending_manual_image"
        form["avatar_prompt_ready"] = True
    else:
        form["avatar_image_status"] = "generated"
    return form


def _high_irrelevant_moves(sqlite: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = sqlite.execute(
        """
        SELECT
            s.id AS skill_id,
            s.name,
            s.status,
            COUNT(*) AS usage_count,
            COALESCE(SUM(su.irrelevant), 0) AS irrelevant_count
        FROM skills s
        JOIN skill_usage su ON su.skill_id = s.id
        WHERE s.status IN ('active', 'probation', 'mastered')
        GROUP BY s.id, s.name, s.status
        HAVING usage_count >= ?
        """,
        (IRRELEVANT_MIN_USAGE,),
    ).fetchall()
    flagged: list[dict[str, Any]] = []
    for row in rows:
        usage_count = int(row["usage_count"])
        irrelevant_count = int(row["irrelevant_count"])
        if usage_count <= 0:
            continue
        ratio = irrelevant_count / usage_count
        if ratio >= IRRELEVANT_RATIO_THRESHOLD:
            flagged.append(
                {
                    "skill_id": str(row["skill_id"]),
                    "name": str(row["name"]),
                    "status": str(row["status"]),
                    "usage_count": usage_count,
                    "irrelevant_count": irrelevant_count,
                    "irrelevant_ratio": round(ratio, 3),
                }
            )
    return flagged


def _build_risk_signals(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    agent_id: str,
    *,
    readiness: dict[str, Any],
    learning_cycles: list[dict[str, Any]],
    current_form: dict[str, Any],
) -> list[dict[str, Any]]:
    signals: list[dict[str, Any]] = []

    if readiness.get("readiness_label") == "blocked":
        for reason in readiness.get("blocking_reasons") or []:
            signals.append(
                {
                    "kind": "blocked_evolution_readiness",
                    "label": "Evolution readiness blocked",
                    "detail": str(reason),
                    "resource_id": None,
                }
            )

    evidence = readiness.get("evidence_summary") or {}
    hallucination_rate = float(evidence.get("hallucination_rate") or 0.0)
    if hallucination_rate >= 0.10:
        signals.append(
            {
                "kind": "hallucination_blocker",
                "label": "High hallucination rate",
                "detail": f"Hallucination rate {hallucination_rate:.1%} exceeds block threshold.",
                "resource_id": None,
            }
        )
    unsupported = int(evidence.get("unsupported_claim_count") or 0)
    if unsupported > 0 and readiness.get("readiness_label") == "blocked":
        signals.append(
            {
                "kind": "truth_audit_blocker",
                "label": "Truth audit concerns",
                "detail": f"{unsupported} unsupported claim(s) in audited battles.",
                "resource_id": None,
            }
        )

    golden_gate = readiness.get("golden_eval") or {}
    ge_status = str(golden_gate.get("gate_status") or "")
    if ge_status == "missing_signal":
        signals.append(
            {
                "kind": "missing_signal",
                "label": "Missing signal: golden eval",
                "detail": "No authoritative Golden Eval run on record.",
                "resource_id": None,
            }
        )
    elif golden_gate.get("required") and not golden_gate.get("satisfied"):
        for reason in golden_gate.get("blocking_reasons") or []:
            signals.append(
                {
                    "kind": "golden_eval_gate",
                    "label": "Golden eval gate",
                    "detail": str(reason),
                    "resource_id": golden_gate.get("selected_run_id"),
                }
            )

    golden_confidence = golden_gate.get("confidence") or {}
    conf_decision = str(golden_confidence.get("decision") or "")
    conf_run = golden_gate.get("selected_run_id")
    conf_risk_map = {
        "missing_evidence": "selected_golden_eval_missing_confidence",
        "legacy_missing": "legacy_golden_eval_missing_confidence",
        "untrusted": "selected_golden_eval_untrusted",
        "invalid_structured_output": "selected_golden_eval_invalid_output",
        "failed_calibration": "selected_golden_eval_failed_calibration",
        "inconsistent_linkage": "selected_golden_eval_inconsistent_linkage",
    }
    if conf_decision in conf_risk_map:
        signals.append(
            {
                "kind": conf_risk_map[conf_decision],
                "label": f"Golden eval confidence: {conf_decision.replace('_', ' ')}",
                "detail": "; ".join(golden_confidence.get("blocking_reasons") or [])
                or f"Selected run {conf_run} confidence is {conf_decision}.",
                "resource_id": conf_run,
            }
        )

    for missing in readiness.get("missing_signals") or []:
        label = str(missing)
        if label in {"brain_health", "golden_eval_status"}:
            signals.append(
                {
                    "kind": "missing_signal",
                    "label": f"Missing signal: {label.replace('_', ' ')}",
                    "detail": "Signal not implemented; not synthesized.",
                    "resource_id": None,
                }
            )

    from app.services.provider_evaluator_confidence_evidence_service import (
        ProviderEvaluatorConfidenceEvidenceService,
    )

    confidence_summary = ProviderEvaluatorConfidenceEvidenceService(sqlite).build_summary()
    legacy_missing = int(confidence_summary.get("legacy_evaluation_missing_evidence_count") or 0)
    if legacy_missing > 0:
        signals.append(
            {
                "kind": "missing_signal",
                "label": "Legacy evaluations missing trust evidence",
                "detail": f"{legacy_missing} historical evaluation(s) lack confidence provenance.",
                "resource_id": None,
            }
        )
    golden_missing = int(
        confidence_summary.get("golden_eval_runs_missing_confidence_count") or 0
    )
    if golden_missing > 0 and conf_decision not in {"missing_evidence", "legacy_missing"}:
        signals.append(
            {
                "kind": "missing_signal",
                "label": "Golden eval runs missing confidence evidence",
                "detail": f"{golden_missing} completed Golden Eval run(s) lack linked evidence.",
                "resource_id": None,
            }
        )

    harmful_rows = sqlite.execute(
        """
        SELECT id, name FROM skills
        WHERE status = 'rejected'
          AND failure_count > 0
        ORDER BY updated_at DESC
        LIMIT 5
        """
    ).fetchall()
    for row in harmful_rows:
        signals.append(
            {
                "kind": "harmful_move",
                "label": f"Harmful move rejected: {row['name']}",
                "detail": "Move rejected after harmful or failed battle evidence.",
                "resource_id": str(row["id"]),
            }
        )

    rejected_rows = sqlite.execute(
        """
        SELECT id, name FROM skills
        WHERE status = 'rejected'
        ORDER BY updated_at DESC
        LIMIT 5
        """
    ).fetchall()
    seen_rejected = {str(row["id"]) for row in harmful_rows}
    for row in rejected_rows:
        skill_id = str(row["id"])
        if skill_id in seen_rejected:
            continue
        signals.append(
            {
                "kind": "rejected_move",
                "label": f"Rejected move: {row['name']}",
                "detail": "Move lifecycle ended in rejected status.",
                "resource_id": skill_id,
            }
        )

    for move in _high_irrelevant_moves(sqlite):
        signals.append(
            {
                "kind": "high_irrelevant_move_usage",
                "label": f"High irrelevant usage: {move['name']}",
                "detail": (
                    f"{move['irrelevant_count']}/{move['usage_count']} battles marked irrelevant "
                    f"({move['irrelevant_ratio']:.0%})."
                ),
                "resource_id": move["skill_id"],
            }
        )

    for cycle in learning_cycles:
        if cycle.get("outcome") == "failure" or cycle.get("errors"):
            errors = cycle.get("errors") or []
            detail = "; ".join(str(error) for error in errors) or "Post-battle learning cycle failed."
            signals.append(
                {
                    "kind": "post_battle_learning_failure",
                    "label": f"Learning cycle failure (task {cycle['task_id'][:8]}…)",
                    "detail": detail,
                    "resource_id": cycle["task_id"],
                }
            )

    if current_form.get("avatar_image_status") == "pending_manual_image":
        signals.append(
            {
                "kind": "avatar_image_pending_manual",
                "label": "Avatar image pending manual generation",
                "detail": "Evolved genome has prompt-ready placeholder; image not yet generated.",
                "resource_id": current_form.get("avatar_genome_id"),
            }
        )

    return signals[:20]


def _timeline_from_sources(
    *,
    battles: list[dict[str, Any]],
    xp_events: list[dict[str, Any]],
    learning_cycles: list[dict[str, Any]],
    evolution_trail: list[dict[str, Any]],
    avatar_events: list[dict[str, Any]],
    sqlite: sqlite3.Connection,
    limit: int,
) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []

    for battle in battles:
        events.append(
            {
                "kind": "battle_completed",
                "label": "Battle completed",
                "detail": battle["user_prompt"][:120],
                "timestamp": battle.get("completed_at"),
                "timestamp_inferred": not bool(battle.get("completed_at")),
                "resource_id": battle["task_id"],
                "metadata": {"verdict": battle.get("verdict"), "xp_delta": battle.get("xp_delta")},
            }
        )

    for xp in xp_events:
        events.append(
            {
                "kind": "xp_gained",
                "label": "XP gained" if xp["xp_delta"] >= 0 else "XP adjusted",
                "detail": f"{xp['xp_delta']:+d} — {xp['reason']}",
                "timestamp": xp["created_at"],
                "timestamp_inferred": False,
                "resource_id": xp["xp_id"],
                "metadata": {"event_type": xp["event_type"], "task_id": xp.get("task_id")},
            }
        )

    proposed_rows = sqlite.execute(
        """
        SELECT id, name, created_at FROM skills
        WHERE status IN ('proposed', 'candidate')
        ORDER BY created_at DESC
        LIMIT ?
        """,
        (RECENT_MOVES_LIMIT * 2,),
    ).fetchall()
    for row in proposed_rows:
        events.append(
            {
                "kind": "move_proposed",
                "label": "Move proposed",
                "detail": str(row["name"]),
                "timestamp": row["created_at"],
                "timestamp_inferred": False,
                "resource_id": str(row["id"]),
                "metadata": {},
            }
        )

    audit_rows = sqlite.execute(
        """
        SELECT action, resource, details_json, created_at, outcome
        FROM audit_log
        WHERE action IN (
            'skillsmith_governance_evaluate',
            'probation_review_evaluate',
            'mastery_review_evaluate',
            'evolution_review_evaluate',
            'avatar_evolution_genome_review',
            'avatar_evolution_image_review',
            'post_battle_learning_cycle'
        )
        ORDER BY created_at DESC
        LIMIT ?
        """,
        (limit * 2,),
    ).fetchall()

    for row in audit_rows:
        action = str(row["action"])
        created_at = str(row["created_at"])
        try:
            details = json.loads(str(row["details_json"] or "{}"))
        except json.JSONDecodeError:
            details = {}
        if not isinstance(details, dict):
            details = {}
        resource = str(row["resource"])
        resource_id = resource.split(":", 1)[-1] if ":" in resource else resource

        if action == "skillsmith_governance_evaluate":
            new_status = str(details.get("new_status") or "")
            name = str(details.get("name") or resource_id)
            if new_status == "probation":
                kind = "move_entered_probation"
                label = "Move entered probation"
            elif new_status == "rejected":
                kind = "move_rejected"
                label = "Move rejected"
            else:
                kind = "move_proposed"
                label = "Move governance evaluated"
            events.append(
                {
                    "kind": kind,
                    "label": label,
                    "detail": name,
                    "timestamp": created_at,
                    "timestamp_inferred": False,
                    "resource_id": resource_id,
                    "metadata": {"new_status": new_status},
                }
            )
        elif action == "probation_review_evaluate":
            new_status = str(details.get("new_status") or "")
            if new_status == "active":
                kind = "move_became_active"
                label = "Move became active"
            elif new_status == "rejected":
                kind = "move_rejected"
                label = "Move rejected from probation"
            else:
                continue
            events.append(
                {
                    "kind": kind,
                    "label": label,
                    "detail": resource_id,
                    "timestamp": created_at,
                    "timestamp_inferred": False,
                    "resource_id": resource_id,
                    "metadata": details,
                }
            )
        elif action == "mastery_review_evaluate":
            if str(details.get("new_status") or "") != "mastered":
                continue
            events.append(
                {
                    "kind": "move_mastered",
                    "label": "Move mastered",
                    "detail": resource_id,
                    "timestamp": created_at,
                    "timestamp_inferred": False,
                    "resource_id": resource_id,
                    "metadata": details,
                }
            )
        elif action == "evolution_review_evaluate" and details.get("evolved"):
            events.append(
                {
                    "kind": "evolution_achieved",
                    "label": "Evolution achieved",
                    "detail": f"{details.get('previous_stage')} → {details.get('new_stage')}",
                    "timestamp": created_at,
                    "timestamp_inferred": False,
                    "resource_id": str(details.get("evolution_event_id") or resource_id),
                    "metadata": details,
                }
            )
        elif action == "avatar_evolution_genome_review" and details.get("decision") == "mutated":
            events.append(
                {
                    "kind": "avatar_genome_updated",
                    "label": "Avatar genome updated",
                    "detail": f"Genome {details.get('new_genome_id', '')[:8]}…",
                    "timestamp": created_at,
                    "timestamp_inferred": False,
                    "resource_id": str(details.get("new_genome_id") or resource_id),
                    "metadata": details,
                }
            )
        elif action == "avatar_evolution_image_review":
            status = str(details.get("status") or "")
            if status == "pending_manual_image" or details.get("decision") == "prompt_ready":
                kind = "avatar_image_prompt_generated"
                label = "Avatar prompt ready for manual image"
            elif details.get("decision") == "generated":
                kind = "avatar_image_generated"
                label = "Avatar image generated"
            else:
                continue
            events.append(
                {
                    "kind": kind,
                    "label": label,
                    "detail": str(details.get("avatar_genome_id") or resource_id),
                    "timestamp": created_at,
                    "timestamp_inferred": False,
                    "resource_id": str(details.get("avatar_genome_id") or resource_id),
                    "metadata": details,
                }
            )
        elif action == _CYCLE_ACTION:
            errors = details.get("errors") or []
            kind = "learning_cycle_failed" if errors or row["outcome"] == "failure" else "learning_cycle_completed"
            label = "Learning cycle failed" if kind == "learning_cycle_failed" else "Learning cycle completed"
            events.append(
                {
                    "kind": kind,
                    "label": label,
                    "detail": resource_id,
                    "timestamp": created_at,
                    "timestamp_inferred": False,
                    "resource_id": resource_id,
                    "metadata": {"summary_lines": format_learning_summary_lines(details)},
                }
            )

    for evo in evolution_trail:
        if not evo.get("created_at"):
            continue
        events.append(
            {
                "kind": "evolution_achieved",
                "label": "Evolution achieved",
                "detail": f"{evo['from_stage']} → {evo['to_stage']}",
                "timestamp": evo["created_at"],
                "timestamp_inferred": False,
                "resource_id": evo["evolution_event_id"],
                "metadata": evo,
            }
        )

    for avatar in avatar_events:
        ts = avatar.get("created_at")
        if not ts:
            continue
        if avatar["event_kind"] == "avatar_genome_created":
            kind = "avatar_genome_updated"
            label = "Avatar genome recorded"
        elif avatar.get("status") == "pending_manual_image":
            kind = "avatar_image_prompt_generated"
            label = "Avatar prompt placeholder recorded"
        else:
            kind = "avatar_image_generated"
            label = "Avatar image recorded"
        events.append(
            {
                "kind": kind,
                "label": label,
                "detail": avatar["genome_id"],
                "timestamp": ts,
                "timestamp_inferred": False,
                "resource_id": avatar["genome_id"],
                "metadata": avatar,
            }
        )

    for cycle in learning_cycles:
        if cycle.get("created_at"):
            continue
        events.append(
            {
                "kind": "learning_cycle_completed" if cycle.get("ran") else "learning_cycle_failed",
                "label": "Learning cycle (timestamp unavailable)",
                "detail": cycle["task_id"],
                "timestamp": None,
                "timestamp_inferred": True,
                "resource_id": cycle["task_id"],
                "metadata": {"summary_lines": cycle.get("summary_lines") or []},
            }
        )

    events.sort(key=lambda item: item.get("timestamp") or "", reverse=True)

    deduped: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str, str | None]] = set()
    for event in events:
        key = (event["kind"], str(event.get("resource_id")), event.get("timestamp"))
        if key in seen_keys:
            continue
        seen_keys.add(key)
        deduped.append(event)
        if len(deduped) >= limit:
            break
    return deduped


def build_living_state(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    agent_id: str,
) -> dict[str, Any]:
    """Aggregate bounded living-state snapshot — read-only, no mutations."""
    agent_row = sqlite.execute("SELECT * FROM agents WHERE id = ?", (agent_id,)).fetchone()
    if agent_row is None:
        raise ValueError(f"agent {agent_id} not found")

    level = int(agent_row["level"])
    readiness = evaluate_evolution_readiness(sqlite, kuzu_conn, agent_id)
    current_form = _current_form(sqlite, agent_row)
    battles = _recent_battles(sqlite, agent_id, limit=RECENT_BATTLES_LIMIT)
    xp_events = _recent_xp_events(sqlite, agent_id, limit=RECENT_XP_LIMIT)
    learning_cycles = _recent_learning_cycles(sqlite, limit=RECENT_LEARNING_LIMIT)
    evolution_trail = _evolution_trail(kuzu_conn, agent_id, limit=RECENT_EVOLUTION_LIMIT)
    avatar_events = _avatar_events(sqlite, agent_id, limit=RECENT_EVOLUTION_LIMIT)
    counts = _count_skill_statuses(sqlite)

    risks = _build_risk_signals(
        sqlite,
        kuzu_conn,
        agent_id,
        readiness=readiness,
        learning_cycles=learning_cycles,
        current_form=current_form,
    )
    timeline = _timeline_from_sources(
        battles=battles,
        xp_events=xp_events,
        learning_cycles=learning_cycles,
        evolution_trail=evolution_trail,
        avatar_events=avatar_events,
        sqlite=sqlite,
        limit=TIMELINE_LIMIT,
    )

    return {
        "identity": {
            "agent_id": agent_id,
            "name": str(agent_row["name"]),
            "species_name": str(agent_row["species_name"]),
            "evolution_stage": str(agent_row["evolution_stage"]),
            "created_at": str(agent_row["created_at"]),
        },
        "growth": {
            "level": level,
            "total_xp": int(agent_row["total_xp"]),
            "current_level_xp": int(agent_row["current_level_xp"]),
            "xp_to_next_level": xp_required_for_next_level(level),
        },
        "current_form": current_form,
        "recent_battles": battles,
        "recent_xp_events": xp_events,
        "move_growth": {
            "counts": counts,
            "recent_proposed": _recent_moves_by_status(
                sqlite, "proposed", limit=RECENT_MOVES_LIMIT
            ),
            "recent_probation": _recent_moves_by_status(
                sqlite, "probation", limit=RECENT_MOVES_LIMIT
            ),
            "recent_active": _recent_moves_by_status(
                sqlite, "active", limit=RECENT_MOVES_LIMIT
            ),
            "recent_mastered": _recent_moves_by_status(
                sqlite, "mastered", limit=RECENT_MOVES_LIMIT
            ),
        },
        "recent_learning_cycles": [
            {key: value for key, value in cycle.items() if key != "outcome"}
            for cycle in learning_cycles
        ],
        "evolution_trail": evolution_trail,
        "avatar_events": avatar_events,
        "risks_blockers": risks,
        "timeline": timeline,
        "bounds": {
            "recent_battles_limit": RECENT_BATTLES_LIMIT,
            "recent_xp_events_limit": RECENT_XP_LIMIT,
            "recent_moves_limit": RECENT_MOVES_LIMIT,
            "recent_evolution_events_limit": RECENT_EVOLUTION_LIMIT,
            "recent_learning_cycles_limit": RECENT_LEARNING_LIMIT,
            "timeline_limit": TIMELINE_LIMIT,
        },
        "inspection_note": "Read-only living state inspection. No mutations triggered.",
    }
