"""Canonical failure-lesson persistence and idempotent creation (D-095C/D/E/H)."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import UTC, datetime
from typing import Any

from app.remediation.failure_lesson_policy import (
    DEFAULT_FAILURE_LESSON_POLICY,
    FailureLessonPolicy,
    _TRUSTED_PECE_DECISIONS,
)
from app.remediation.policy import REMEDIATION_ELIGIBLE_DOMAINS
from app.services.evolution_evaluation_confidence_gate_service import (
    validate_evaluation_confidence,
)
from app.services.failure_lesson_generalization_service import (
    capability_category_for_code,
    generalize_failure_code,
    lesson_type_for_code,
    normalize_instruction,
)
from app.services.failure_lesson_mapper_service import infer_failure_codes
from app.services.failure_lesson_safety_service import validate_lesson_safety

_PASS_VERDICTS = frozenset({"excellent", "pass"})
_LESSON_CREATION_BLOCKED = "lesson_creation_blocked_untrusted_evidence"


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _stable_digest(payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def _parse_json(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _parse_json_list(raw: str | None) -> list[str]:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return []
    return [str(item) for item in parsed] if isinstance(parsed, list) else []


def deterministic_lesson_id(
    *,
    agent_id: str,
    lesson_type: str,
    capability_category: str,
    generalized_instruction: str,
    schema_version: str,
) -> str:
    normalized = normalize_instruction(generalized_instruction)
    return _stable_digest(
        {
            "agent_id": agent_id,
            "lesson_type": lesson_type,
            "capability_category": capability_category,
            "generalized_instruction": normalized,
            "schema_version": schema_version,
        }
    )[:32]


def deterministic_evidence_link_id(
    *,
    lesson_id: str,
    battle_id: str,
    evaluation_id: str | None,
    evidence_fingerprint: str,
) -> str:
    return _stable_digest(
        {
            "lesson_id": lesson_id,
            "battle_id": battle_id,
            "evaluation_id": evaluation_id or "",
            "evidence_fingerprint": evidence_fingerprint,
        }
    )[:32]


def _remediation_context(sqlite: sqlite3.Connection, battle_id: str) -> dict[str, Any]:
    row = sqlite.execute(
        """
        SELECT taxonomy_category, expected_output_contract_json, evaluation_contract_json
        FROM golden_eval_remediation_campaign_tasks
        WHERE battle_task_id = ?
        LIMIT 1
        """,
        (battle_id,),
    ).fetchone()
    if row is None:
        return {}
    return {
        "capability_category": str(row["taxonomy_category"] or ""),
        "expected_output_contract": _parse_json(row["expected_output_contract_json"]),
        "evaluation_contract": _parse_json(row["evaluation_contract_json"]),
    }


def _battle_evidence(sqlite: sqlite3.Connection, battle_id: str) -> dict[str, Any] | None:
    task = sqlite.execute("SELECT * FROM tasks WHERE id = ?", (battle_id,)).fetchone()
    if task is None:
        return None
    if str(task["status"] or "") not in {"completed", "unscorable"}:
        return None

    attempt = sqlite.execute(
        """
        SELECT * FROM task_attempts WHERE task_id = ?
        ORDER BY created_at DESC LIMIT 1
        """,
        (battle_id,),
    ).fetchone()
    if attempt is None:
        return None

    evaluation = sqlite.execute(
        """
        SELECT * FROM evaluations WHERE task_attempt_id = ?
        ORDER BY created_at DESC LIMIT 1
        """,
        (attempt["id"],),
    ).fetchone()
    truth = sqlite.execute(
        """
        SELECT * FROM truth_audits WHERE task_attempt_id = ?
        ORDER BY created_at DESC LIMIT 1
        """,
        (attempt["id"],),
    ).fetchone()

    remediation = _remediation_context(sqlite, battle_id)
    capability_category = (
        remediation.get("capability_category")
        or str(task["domain"] or "")
        or "general"
    )
    contract = (
        remediation.get("evaluation_contract")
        or remediation.get("expected_output_contract")
        or {}
    )

    eval_confidence: dict[str, Any] | None = None
    truth_confidence: dict[str, Any] | None = None
    task_pece_id: str | None = None
    truth_pece_id: str | None = None

    if evaluation is not None:
        eval_confidence = validate_evaluation_confidence(
            sqlite,
            evaluation_type="task_evaluator",
            evaluation_id=str(evaluation["id"]),
        )
        pece_row = sqlite.execute(
            """
            SELECT evidence_id, schema_validation_status, structured_output_valid
            FROM provider_evaluator_confidence_evidence
            WHERE evaluation_type = 'task_evaluator' AND evaluation_id = ?
            ORDER BY created_at DESC LIMIT 1
            """,
            (evaluation["id"],),
        ).fetchone()
        if pece_row is not None:
            task_pece_id = str(pece_row["evidence_id"])
    if truth is not None:
        truth_confidence = validate_evaluation_confidence(
            sqlite,
            evaluation_type="truth_auditor",
            evaluation_id=str(truth["id"]),
        )
        pece_row = sqlite.execute(
            """
            SELECT evidence_id FROM provider_evaluator_confidence_evidence
            WHERE evaluation_type = 'truth_auditor' AND evaluation_id = ?
            ORDER BY created_at DESC LIMIT 1
            """,
            (truth["id"],),
        ).fetchone()
        if pece_row is not None:
            truth_pece_id = str(pece_row["evidence_id"])

    return {
        "task": task,
        "attempt": attempt,
        "evaluation": evaluation,
        "truth": truth,
        "capability_category": capability_category,
        "evaluation_contract": contract,
        "eval_confidence": eval_confidence or {},
        "truth_confidence": truth_confidence or {},
        "task_pece_id": task_pece_id,
        "truth_pece_id": truth_pece_id,
    }


def _eligibility(
    evidence: dict[str, Any],
    *,
    policy: FailureLessonPolicy,
) -> tuple[bool, str | None]:
    evaluation = evidence.get("evaluation")
    if evaluation is None:
        return False, _LESSON_CREATION_BLOCKED

    eval_decision = str((evidence.get("eval_confidence") or {}).get("decision") or "")
    if eval_decision not in _TRUSTED_PECE_DECISIONS:
        return False, _LESSON_CREATION_BLOCKED

    schema_status = str((evidence.get("eval_confidence") or {}).get("schema_validation_status") or "")
    if schema_status in {"invalid", "failed"}:
        return False, _LESSON_CREATION_BLOCKED

    category = str(evidence.get("capability_category") or "")
    if category in REMEDIATION_ELIGIBLE_DOMAINS:
        truth_conf = evidence.get("truth_confidence") or {}
        truth_decision = str(truth_conf.get("decision") or "")
        if truth_decision not in _TRUSTED_PECE_DECISIONS:
            return False, _LESSON_CREATION_BLOCKED

    verdict = str(evaluation["verdict"] or "")
    if verdict in _PASS_VERDICTS:
        return False, "lesson_creation_skipped_success"

    return True, None


def create_failure_lessons_from_battle(
    sqlite: sqlite3.Connection,
    *,
    agent_id: str,
    battle_id: str,
    source_mode: str = "live_post_battle",
    policy: FailureLessonPolicy | None = None,
    created_at: str | None = None,
) -> dict[str, Any]:
    """Create or support failure lessons from one terminal battle. Idempotent."""
    policy = policy or DEFAULT_FAILURE_LESSON_POLICY
    now = created_at or _utc_now()
    evidence = _battle_evidence(sqlite, battle_id)
    if evidence is None:
        return {"created": False, "reason": "battle_not_terminal_or_missing", "lessons": []}

    eligible, block_reason = _eligibility(evidence, policy=policy)
    if not eligible:
        return {"created": False, "reason": block_reason, "lessons": []}

    evaluation = evidence["evaluation"]
    truth = evidence["truth"]
    attempt = evidence["attempt"]
    task = evidence["task"]
    pece_row = sqlite.execute(
        """
        SELECT structured_output_valid, schema_validation_status
        FROM provider_evaluator_confidence_evidence
        WHERE evaluation_type = 'task_evaluator' AND evaluation_id = ?
        ORDER BY created_at DESC LIMIT 1
        """,
        (evaluation["id"],),
    ).fetchone()

    failure_codes = infer_failure_codes(
        capability_category=str(evidence["capability_category"]),
        prompt=str(task["user_prompt"] or ""),
        output=str(attempt["output"] or ""),
        evaluation_verdict=str(evaluation["verdict"] or ""),
        schema_validation_status=str(pece_row["schema_validation_status"]) if pece_row else None,
        structured_output_valid=bool(pece_row["structured_output_valid"]) if pece_row else True,
        unsupported_claims=_parse_json_list(
            str(truth["unsupported_claims_json"]) if truth is not None else None
        ),
        hallucination_detected=bool(truth["hallucination_detected"]) if truth else False,
        uncertainty_handled_correctly=(
            bool(truth["uncertainty_handled_correctly"]) if truth else True
        ),
        evaluation_contract=evidence.get("evaluation_contract") or {},
        conciseness_score=int(evaluation["conciseness_score"])
        if evaluation is not None
        else None,
    )

    if not failure_codes:
        return {"created": False, "reason": "unsupported_failure_code", "lessons": []}

    contract = evidence.get("evaluation_contract") or {}
    hidden_tokens = [str(t) for t in contract.get("output_must_contain") or []]

    results: list[dict[str, Any]] = []
    for failure_code in failure_codes:
        instruction = generalize_failure_code(failure_code)
        if not instruction:
            continue
        category = capability_category_for_code(failure_code) or str(evidence["capability_category"])
        accepted, rejection = validate_lesson_safety(
            instruction,
            failure_code=failure_code,
            source_prompt=str(task["user_prompt"] or ""),
            hidden_answer_tokens=hidden_tokens,
        )
        if not accepted:
            results.append(
                {
                    "failure_code": failure_code,
                    "status": "rejected",
                    "rejection_reason": rejection,
                }
            )
            continue

        lesson_type = lesson_type_for_code(failure_code)
        lesson_id = deterministic_lesson_id(
            agent_id=agent_id,
            lesson_type=lesson_type,
            capability_category=category,
            generalized_instruction=instruction,
            schema_version=policy.schema_version,
        )
        fingerprint = _stable_digest({"instruction": normalize_instruction(instruction)})[:32]
        evidence_fp = _stable_digest(
            {
                "failure_code": failure_code,
                "battle_id": battle_id,
                "evaluation_id": str(evaluation["id"]),
                "verdict": str(evaluation["verdict"]),
            }
        )[:32]
        evidence_link_id = deterministic_evidence_link_id(
            lesson_id=lesson_id,
            battle_id=battle_id,
            evaluation_id=str(evaluation["id"]),
            evidence_fingerprint=evidence_fp,
        )

        existing = sqlite.execute(
            "SELECT lesson_id FROM failure_lessons WHERE lesson_id = ?",
            (lesson_id,),
        ).fetchone()
        existing_evidence = sqlite.execute(
            "SELECT evidence_link_id FROM failure_lesson_evidence WHERE evidence_link_id = ?",
            (evidence_link_id,),
        ).fetchone()

        if existing is None:
            sqlite.execute(
                """
                INSERT INTO failure_lessons (
                    lesson_id, agent_id, lesson_type, capability_category, domain,
                    generalized_instruction, applicability_tags_json,
                    output_contract_tags_json, source_battle_count,
                    trusted_evidence_count, source_mode, status, trust_status,
                    rejection_reason, created_at, last_supported_at,
                    schema_version, content_fingerprint
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    lesson_id,
                    agent_id,
                    lesson_type,
                    category,
                    str(task["domain"] or category),
                    instruction,
                    json.dumps([category], separators=(",", ":")),
                    json.dumps(
                        ([]
                         if category == "simple_factual"
                         else list(contract.get("output_must_contain") or [])[:8]),
                        separators=(",", ":"),
                    ),
                    1,
                    1,
                    source_mode,
                    "active",
                    "trusted",
                    None,
                    now,
                    now,
                    policy.schema_version,
                    fingerprint,
                ),
            )
        elif existing_evidence is None:
            sqlite.execute(
                """
                UPDATE failure_lessons
                SET source_battle_count = source_battle_count + 1,
                    trusted_evidence_count = trusted_evidence_count + 1,
                    last_supported_at = ?
                WHERE lesson_id = ?
                """,
                (now, lesson_id),
            )

        if existing_evidence is None:
            sqlite.execute(
                """
                INSERT INTO failure_lesson_evidence (
                    evidence_link_id, lesson_id, battle_id, task_id,
                    task_evaluation_id, truth_audit_id, task_pece_id, truth_pece_id,
                    failure_code, failure_category, evidence_fingerprint, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    evidence_link_id,
                    lesson_id,
                    battle_id,
                    battle_id,
                    str(evaluation["id"]),
                    str(truth["id"]) if truth is not None else None,
                    evidence.get("task_pece_id"),
                    evidence.get("truth_pece_id"),
                    failure_code,
                    category,
                    evidence_fp,
                    now,
                ),
            )

        results.append(
            {
                "lesson_id": lesson_id,
                "failure_code": failure_code,
                "status": "active",
                "evidence_link_id": evidence_link_id,
                "created": existing is None,
            }
        )

    detect_and_quarantine_conflicts(sqlite, agent_id=agent_id)
    return {
        "created": any(r.get("status") == "active" for r in results),
        "reason": "lessons_processed",
        "lessons": results,
    }


def detect_and_quarantine_conflicts(sqlite: sqlite3.Connection, *, agent_id: str) -> int:
    """Quarantine directly conflicting active lessons (D-095N)."""
    from app.remediation.failure_lesson_codes import CONFLICT_GROUPS

    rows = sqlite.execute(
        """
        SELECT fl.lesson_id, fle.failure_code
        FROM failure_lessons fl
        JOIN failure_lesson_evidence fle ON fle.lesson_id = fl.lesson_id
        WHERE fl.agent_id = ? AND fl.status = 'active'
        ORDER BY fl.lesson_id ASC
        """,
        (agent_id,),
    ).fetchall()
    codes_by_lesson: dict[str, set[str]] = {}
    for row in rows:
        codes_by_lesson.setdefault(str(row["lesson_id"]), set()).add(str(row["failure_code"]))

    quarantined = 0
    lesson_ids = sorted(codes_by_lesson.keys())
    for i, left_id in enumerate(lesson_ids):
        left_codes = codes_by_lesson[left_id]
        for right_id in lesson_ids[i + 1 :]:
            right_codes = codes_by_lesson[right_id]
            for group in CONFLICT_GROUPS:
                if left_codes & group and right_codes & group and left_codes != right_codes:
                    for lesson_id in (left_id, right_id):
                        sqlite.execute(
                            """
                            UPDATE failure_lessons
                            SET status = 'quarantined',
                                rejection_reason = 'conflicting_active_lessons'
                            WHERE lesson_id = ? AND status = 'active'
                            """,
                            (lesson_id,),
                        )
                        quarantined += 1
    return quarantined
