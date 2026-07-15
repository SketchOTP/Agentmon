"""Bounded failure-lesson retrieval for Main Agent context (D-095J/K)."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from app.remediation.failure_lesson_policy import (
    DEFAULT_FAILURE_LESSON_POLICY,
    FailureLessonPolicy,
)

_ACTIVE_STATUSES = frozenset({"active"})
_WATCH_ALLOWED = frozenset({"active", "watch"})


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _stable_digest(payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def _parse_json_list(raw: str | None) -> list[str]:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return []
    return [str(item) for item in parsed] if isinstance(parsed, list) else []


@dataclass(frozen=True)
class RetrievedFailureLesson:
    lesson_id: str
    generalized_instruction: str
    capability_category: str
    domain: str
    relevance_score: float
    retrieval_reason: str
    retrieval_rank: int
    trusted_evidence_count: int


def _score_lesson(
    row: sqlite3.Row,
    *,
    capability_category: str,
    domain: str,
    output_contract_tags: list[str],
) -> tuple[float, str]:
    score = 0.0
    reasons: list[str] = []
    lesson_category = str(row["capability_category"] or "")
    lesson_domain = str(row["domain"] or "")
    if lesson_category == capability_category:
        score += 4.0
        reasons.append("capability_match")
    if lesson_domain == domain or lesson_category == domain:
        score += 2.0
        reasons.append("domain_match")

    tags = _parse_json_list(str(row["output_contract_tags_json"]))
    if output_contract_tags and tags:
        overlap = len(set(tags) & set(output_contract_tags))
        if overlap:
            score += float(overlap)
            reasons.append("contract_tag_match")

    score += min(int(row["trusted_evidence_count"] or 0), 10) * 0.1
    reasons.append("evidence_weight")
    return score, "+".join(reasons) if reasons else "baseline"


def retrieve_failure_lessons(
    sqlite: sqlite3.Connection,
    *,
    agent_id: str,
    capability_category: str,
    domain: str,
    output_contract_tags: list[str] | None = None,
    policy: FailureLessonPolicy | None = None,
) -> list[RetrievedFailureLesson]:
    """Read-only bounded retrieval — deterministic for same DB state."""
    policy = policy or DEFAULT_FAILURE_LESSON_POLICY
    allowed_statuses = _WATCH_ALLOWED if policy.allow_watch_status_lessons else _ACTIVE_STATUSES
    placeholders = ",".join("?" for _ in allowed_statuses)
    rows = sqlite.execute(
        f"""
        SELECT * FROM failure_lessons
        WHERE agent_id = ?
          AND status IN ({placeholders})
          AND trust_status = 'trusted'
          AND status NOT IN ('quarantined', 'superseded')
        ORDER BY lesson_id ASC
        """,
        (agent_id, *sorted(allowed_statuses)),
    ).fetchall()

    scored: list[tuple[float, sqlite3.Row, str]] = []
    contract_tags = output_contract_tags or []
    for row in rows:
        category = str(row["capability_category"] or "")
        if capability_category and category != capability_category:
            continue
        relevance, reason = _score_lesson(
            row,
            capability_category=capability_category,
            domain=domain,
            output_contract_tags=contract_tags,
        )
        if relevance <= 0:
            continue
        scored.append((relevance, row, reason))

    scored.sort(key=lambda item: (-item[0], str(item[1]["lesson_id"])))

    # Enforce max one per capability category
    selected: list[RetrievedFailureLesson] = []
    seen_categories: set[str] = set()
    for relevance, row, reason in scored:
        category = str(row["capability_category"] or "")
        if category in seen_categories:
            continue
        if len(selected) >= policy.maximum_lessons_per_battle:
            break
        instruction = str(row["generalized_instruction"] or "")[: policy.maximum_instruction_characters]
        if not instruction.strip():
            continue
        seen_categories.add(category)
        selected.append(
            RetrievedFailureLesson(
                lesson_id=str(row["lesson_id"]),
                generalized_instruction=instruction,
                capability_category=category,
                domain=str(row["domain"] or ""),
                relevance_score=round(relevance, 4),
                retrieval_reason=reason,
                retrieval_rank=len(selected) + 1,
                trusted_evidence_count=int(row["trusted_evidence_count"] or 0),
            )
        )
    return selected


def deterministic_retrieval_event_id(
    *,
    battle_id: str,
    lesson_id: str,
    context_compiler_version: str,
) -> str:
    return _stable_digest(
        {
            "battle_id": battle_id,
            "lesson_id": lesson_id,
            "context_compiler_version": context_compiler_version,
        }
    )[:32]


def persist_retrieval_events(
    sqlite: sqlite3.Connection,
    *,
    agent_id: str,
    battle_id: str,
    task_id: str,
    lessons: list[RetrievedFailureLesson],
    context_fingerprint: str,
    policy: FailureLessonPolicy | None = None,
    created_at: str | None = None,
) -> list[str]:
    """Append-only idempotent retrieval provenance (D-095M)."""
    policy = policy or DEFAULT_FAILURE_LESSON_POLICY
    now = created_at or _utc_now()
    event_ids: list[str] = []
    for lesson in lessons:
        event_id = deterministic_retrieval_event_id(
            battle_id=battle_id,
            lesson_id=lesson.lesson_id,
            context_compiler_version=policy.context_compiler_version,
        )
        sqlite.execute(
            """
            INSERT OR IGNORE INTO failure_lesson_retrieval_events (
                retrieval_event_id, agent_id, battle_id, task_id, lesson_id,
                retrieval_rank, relevance_score, retrieval_reason,
                context_fingerprint, created_at, schema_version
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event_id,
                agent_id,
                battle_id,
                task_id,
                lesson.lesson_id,
                lesson.retrieval_rank,
                lesson.relevance_score,
                lesson.retrieval_reason,
                context_fingerprint,
                now,
                policy.schema_version,
            ),
        )
        event_ids.append(event_id)
    return event_ids


def list_lessons(
    sqlite: sqlite3.Connection,
    *,
    agent_id: str | None = None,
    capability_category: str | None = None,
    domain: str | None = None,
    status: str | None = None,
    source_mode: str | None = None,
    battle_id: str | None = None,
    campaign_id: str | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    clauses = ["1=1"]
    params: list[Any] = []
    if agent_id:
        clauses.append("fl.agent_id = ?")
        params.append(agent_id)
    if capability_category:
        clauses.append("fl.capability_category = ?")
        params.append(capability_category)
    if domain:
        clauses.append("fl.domain = ?")
        params.append(domain)
    if status:
        clauses.append("fl.status = ?")
        params.append(status)
    if source_mode:
        clauses.append("fl.source_mode = ?")
        params.append(source_mode)
    if battle_id:
        clauses.append(
            "EXISTS (SELECT 1 FROM failure_lesson_evidence fle "
            "WHERE fle.lesson_id = fl.lesson_id AND fle.battle_id = ?)"
        )
        params.append(battle_id)
    if campaign_id:
        clauses.append(
            "EXISTS (SELECT 1 FROM failure_lesson_evidence fle "
            "JOIN golden_eval_remediation_campaign_tasks grct "
            "ON grct.battle_task_id = fle.battle_id "
            "WHERE fle.lesson_id = fl.lesson_id AND grct.campaign_id = ?)"
        )
        params.append(campaign_id)

    where = " AND ".join(clauses)
    rows = sqlite.execute(
        f"""
        SELECT fl.*,
               (SELECT COUNT(*) FROM failure_lesson_retrieval_events fre
                WHERE fre.lesson_id = fl.lesson_id) AS retrieval_count,
               (SELECT fre.battle_id FROM failure_lesson_retrieval_events fre
                WHERE fre.lesson_id = fl.lesson_id
                ORDER BY fre.created_at DESC LIMIT 1) AS latest_consumed_battle_id
        FROM failure_lessons fl
        WHERE {where}
        ORDER BY fl.last_supported_at DESC, fl.lesson_id ASC
        LIMIT ?
        """,
        (*params, limit),
    ).fetchall()
    return [dict(row) for row in rows]


def get_lesson(sqlite: sqlite3.Connection, lesson_id: str) -> dict[str, Any] | None:
    row = sqlite.execute(
        "SELECT * FROM failure_lessons WHERE lesson_id = ?",
        (lesson_id,),
    ).fetchone()
    if row is None:
        return None
    payload = dict(row)
    payload["retrieval_count"] = sqlite.execute(
        "SELECT COUNT(*) AS n FROM failure_lesson_retrieval_events WHERE lesson_id = ?",
        (lesson_id,),
    ).fetchone()["n"]
    return payload


def list_retrievals_for_lesson(
    sqlite: sqlite3.Connection,
    lesson_id: str,
    *,
    limit: int = 50,
) -> list[dict[str, Any]]:
    rows = sqlite.execute(
        """
        SELECT * FROM failure_lesson_retrieval_events
        WHERE lesson_id = ?
        ORDER BY created_at ASC, retrieval_rank ASC
        LIMIT ?
        """,
        (lesson_id, limit),
    ).fetchall()
    return [dict(row) for row in rows]
