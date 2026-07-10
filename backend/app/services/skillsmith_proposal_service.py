"""Deterministic Skillsmith candidate move proposals from battle history (D-059)."""

from __future__ import annotations

import json
import re
import sqlite3
import uuid
from dataclasses import dataclass

import kuzu

from app.db.kuzudb import create_skill as kuzu_create_skill
from app.services.move_recommendation_service import STOP_WORDS, _tokenize

_PASS_VERDICTS = frozenset({"excellent", "pass"})
_MIN_PATTERN_COUNT = 2
_MAX_PROPOSALS_PER_SCAN = 5
_RECENT_BATTLE_LIMIT = 100
_PURPOSE_OVERLAP_BLOCK = 0.75
_PURPOSE_OVERLAP_FLAG = 0.5
_PROCEDURE_OVERLAP_BLOCK = 0.6

_TOKEN_RE = re.compile(r"\b[a-z][a-z0-9_-]{2,}\b")

_DOMAIN_LABELS: dict[str, str] = {
    "coding": "Debugging",
    "debugging": "Debugging",
    "general": "General",
    "research": "Research",
}

_DOMAIN_PROCEDURES: dict[str, str] = {
    "coding": (
        "1. Identify failing test or error. "
        "2. Read assertion/error message. "
        "3. Trace source path. "
        "4. Patch smallest cause. "
        "5. Re-run focused test."
    ),
    "debugging": (
        "1. Identify failing test or error. "
        "2. Read assertion/error message. "
        "3. Trace source path. "
        "4. Patch smallest cause. "
        "5. Re-run focused test."
    ),
    "general": (
        "1. Restate the problem. "
        "2. Gather relevant facts. "
        "3. Apply a minimal fix or answer. "
        "4. Verify against requirements. "
        "5. Summarize outcome."
    ),
}


@dataclass(frozen=True)
class SkillProposalCandidate:
    name: str
    purpose: str
    domain: str
    procedure: str
    evidence_task_ids: tuple[str, ...]
    confidence: float
    proposal_reason: str
    duplicate_risk: str
    safety_notes: str
    pattern_key: str


@dataclass(frozen=True)
class SkillProposalRecord:
    id: str
    name: str
    purpose: str
    domain: str
    procedure: str
    status: str
    evidence_task_ids: list[str]
    confidence: float
    proposal_reason: str
    duplicate_risk: str
    safety_notes: str
    duplicate_verdict: str = ""
    evaluation_verdict: str = ""
    librarian_decision: str = ""
    librarian_reason: str = ""
    governance_evaluated_at: str = ""
    usefulness_score: int = 0
    safety_score: int = 0
    repeatability_score: int = 0
    scope_score: int = 0


@dataclass(frozen=True)
class SkillsmithScanResult:
    proposals_created: int
    proposals: tuple[SkillProposalRecord, ...]
    skipped_duplicate: int
    skipped_insufficient_evidence: int


def _normalize_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", name.lower()).strip()


def _token_overlap_ratio(left: str, right: str) -> float:
    left_tokens = set(_tokenize(left))
    right_tokens = set(_tokenize(right))
    if not left_tokens or not right_tokens:
        return 0.0
    union = left_tokens | right_tokens
    if not union:
        return 0.0
    return len(left_tokens & right_tokens) / len(union)


def _pattern_key(domain: str, task_type: str, prompt: str) -> str:
    tokens = sorted(set(_tokenize(prompt)) - STOP_WORDS)[:5]
    signature = "+".join(tokens) if tokens else "generic"
    return f"{domain.strip().lower()}|{task_type.strip().lower()}|{signature}"


def _derive_domain_label(domain: str) -> str:
    key = domain.strip().lower()
    return _DOMAIN_LABELS.get(key, key.capitalize() or "General")


def _derive_procedure(domain: str, keywords: list[str]) -> str:
    base = _DOMAIN_PROCEDURES.get(domain.strip().lower(), _DOMAIN_PROCEDURES["general"])
    if "pytest" in keywords or "test" in keywords:
        return _DOMAIN_PROCEDURES["coding"]
    if "debug" in keywords or "traceback" in keywords or "error" in keywords:
        return _DOMAIN_PROCEDURES["debugging"]
    return base


def _derive_proposal_name(domain: str, keywords: list[str]) -> str:
    label = _derive_domain_label(domain)
    focus = " ".join(keywords[:4]) if keywords else "repeated battle pattern"
    if "pytest" in keywords:
        return f"Debug failing pytest with focused traceback triage"
    if "debug" in keywords or "traceback" in keywords:
        return f"Debug {focus} with focused traceback triage"
    return f"{label} procedure for {focus}"


def _derive_purpose(domain: str, keywords: list[str]) -> str:
    label = _derive_domain_label(domain)
    focus = ", ".join(keywords[:3]) if keywords else "similar prompts"
    return f"Reusable {label.lower()} procedure learned from battles involving {focus}."


def _confidence_for_count(count: int) -> float:
    return round(min(0.5 + count * 0.11, 0.95), 2)


def _load_successful_battles(sqlite: sqlite3.Connection) -> list[sqlite3.Row]:
    rows = sqlite.execute(
        f"""
        SELECT
            t.id AS task_id,
            t.user_prompt,
            t.task_type,
            t.domain,
            e.verdict
        FROM tasks t
        JOIN task_attempts ta ON ta.task_id = t.id
        JOIN evaluations e ON e.task_attempt_id = ta.id
        JOIN truth_audits tr ON tr.task_attempt_id = ta.id
        WHERE t.status = 'completed'
          AND e.verdict IN ('excellent', 'pass')
          AND tr.hallucination_detected = 0
        ORDER BY t.started_at DESC
        LIMIT {_RECENT_BATTLE_LIMIT}
        """
    ).fetchall()
    return list(rows)


def _group_battle_patterns(rows: list[sqlite3.Row]) -> dict[str, list[sqlite3.Row]]:
    groups: dict[str, list[sqlite3.Row]] = {}
    for row in rows:
        key = _pattern_key(str(row["domain"]), str(row["task_type"]), str(row["user_prompt"]))
        groups.setdefault(key, []).append(row)
    return {key: items for key, items in groups.items() if len(items) >= _MIN_PATTERN_COUNT}


def _existing_pattern_keys(sqlite: sqlite3.Connection) -> set[str]:
    rows = sqlite.execute(
        """
        SELECT inputs_schema_json
        FROM skills
        WHERE status = 'proposed'
        """
    ).fetchall()
    keys: set[str] = set()
    for row in rows:
        try:
            payload = json.loads(str(row["inputs_schema_json"] or "{}"))
        except json.JSONDecodeError:
            continue
        pattern_key = payload.get("pattern_key")
        if isinstance(pattern_key, str) and pattern_key:
            keys.add(pattern_key)
    return keys


def _build_candidate(pattern_key: str, rows: list[sqlite3.Row]) -> SkillProposalCandidate:
    domain = str(rows[0]["domain"])
    keywords = sorted(
        {
            token
            for row in rows
            for token in _tokenize(str(row["user_prompt"]))
            if token not in STOP_WORDS
        }
    )[:6]
    count = len(rows)
    evidence_ids = tuple(str(row["task_id"]) for row in rows)
    name = _derive_proposal_name(domain, keywords)
    purpose = _derive_purpose(domain, keywords)
    procedure = _derive_procedure(domain, keywords)
    return SkillProposalCandidate(
        name=name,
        purpose=purpose,
        domain=_derive_domain_label(domain),
        procedure=procedure,
        evidence_task_ids=evidence_ids,
        confidence=_confidence_for_count(count),
        proposal_reason=(
            f"Similar {domain} battle pattern succeeded in {count} passed battles."
        ),
        duplicate_risk="low",
        safety_notes="Declarative procedure only; no shell execution permission.",
        pattern_key=pattern_key,
    )


def _row_text(row: sqlite3.Row | object, key: str) -> str:
    if isinstance(row, sqlite3.Row):
        return str(row[key])
    return str(getattr(row, key))


def assess_duplicate_risk(
    candidate: SkillProposalCandidate,
    *,
    skills: list[sqlite3.Row],
    tombstones: list[sqlite3.Row],
) -> tuple[str, bool]:
    """Return duplicate risk label and whether the proposal should be skipped."""
    normalized_name = _normalize_name(candidate.name)
    highest = "low"
    should_skip = False

    for row in skills:
        existing_name = _row_text(row, "name")
        existing_purpose = _row_text(row, "purpose")
        existing_domain = _row_text(row, "domain")
        existing_procedure = _row_text(row, "procedure")

        if existing_name == candidate.name:
            return "high", True
        if _normalize_name(existing_name) == normalized_name:
            return "high", True

        purpose_overlap = _token_overlap_ratio(candidate.purpose, existing_purpose)
        if purpose_overlap >= _PURPOSE_OVERLAP_BLOCK:
            return "high", True
        if purpose_overlap >= _PURPOSE_OVERLAP_FLAG:
            highest = "medium"

        if (
            existing_domain.strip().lower() == candidate.domain.strip().lower()
            and _token_overlap_ratio(candidate.procedure, existing_procedure)
            >= _PROCEDURE_OVERLAP_BLOCK
        ):
            return "high", True

    for row in tombstones:
        tomb_name = _row_text(row, "old_skill_name")
        tomb_purpose = _row_text(row, "old_skill_purpose")
        if tomb_name == candidate.name or _normalize_name(tomb_name) == normalized_name:
            return "high", True
        if _token_overlap_ratio(candidate.purpose, tomb_purpose) >= _PURPOSE_OVERLAP_BLOCK:
            return "high", True
        if _token_overlap_ratio(candidate.name, tomb_name) >= 0.6:
            highest = "medium"

    return highest, should_skip


def _row_to_proposal_record(row: sqlite3.Row) -> SkillProposalRecord:
    try:
        payload = json.loads(str(row["inputs_schema_json"] or "{}"))
    except json.JSONDecodeError:
        payload = {}
    evidence = payload.get("evidence_task_ids", [])
    if not isinstance(evidence, list):
        evidence = []
    governance = payload.get("governance", {})
    if not isinstance(governance, dict):
        governance = {}
    dup = governance.get("duplicate_audit", {})
    ev = governance.get("evaluation", {})
    if not isinstance(dup, dict):
        dup = {}
    if not isinstance(ev, dict):
        ev = {}
    return SkillProposalRecord(
        id=str(row["id"]),
        name=str(row["name"]),
        purpose=str(row["purpose"]),
        domain=str(row["domain"]),
        procedure=str(row["procedure"]),
        status=str(row["status"]),
        evidence_task_ids=[str(item) for item in evidence],
        confidence=float(payload.get("confidence", 0.0)),
        proposal_reason=str(payload.get("proposal_reason", "")),
        duplicate_risk=str(dup.get("duplicate_risk", payload.get("duplicate_risk", "low"))),
        safety_notes=str(row["safety_notes"]),
        duplicate_verdict=str(dup.get("duplicate_verdict", "")),
        evaluation_verdict=str(ev.get("evaluation_verdict", "")),
        librarian_decision=str(governance.get("librarian_decision", "")),
        librarian_reason=str(governance.get("librarian_reason", "")),
        governance_evaluated_at=str(governance.get("evaluated_at", "")),
        usefulness_score=int(ev.get("usefulness_score", 0)),
        safety_score=int(ev.get("safety_score", 0)),
        repeatability_score=int(ev.get("repeatability_score", 0)),
        scope_score=int(ev.get("scope_score", 0)),
    )


def list_skillsmith_proposals(sqlite: sqlite3.Connection) -> list[SkillProposalRecord]:
    rows = sqlite.execute(
        """
        SELECT *
        FROM skills
        WHERE status IN ('proposed', 'probation', 'rejected')
        ORDER BY created_at DESC
        """
    ).fetchall()
    records: list[SkillProposalRecord] = []
    for row in rows:
        try:
            payload = json.loads(str(row["inputs_schema_json"] or "{}"))
        except json.JSONDecodeError:
            payload = {}
        if not payload.get("skillsmith"):
            continue
        records.append(_row_to_proposal_record(row))
    return records


def scan_and_propose_moves(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
) -> SkillsmithScanResult:
    """Scan recent successful battles and persist candidate proposals only."""
    battles = _load_successful_battles(sqlite)
    groups = _group_battle_patterns(battles)
    existing_patterns = _existing_pattern_keys(sqlite)
    skill_rows = sqlite.execute(
        "SELECT name, purpose, domain, procedure FROM skills WHERE status != 'archived'"
    ).fetchall()
    tombstone_rows = sqlite.execute(
        "SELECT old_skill_name, old_skill_purpose FROM skill_tombstones"
    ).fetchall()

    created: list[SkillProposalRecord] = []
    skipped_duplicate = 0
    skipped_insufficient = max(0, len(battles) - sum(len(v) for v in groups.values()))

    for pattern_key, rows in sorted(groups.items(), key=lambda item: (-len(item[1]), item[0])):
        if len(created) >= _MAX_PROPOSALS_PER_SCAN:
            break
        if pattern_key in existing_patterns:
            skipped_duplicate += 1
            continue

        candidate = _build_candidate(pattern_key, rows)
        duplicate_risk, should_skip = assess_duplicate_risk(
            candidate,
            skills=list(skill_rows),
            tombstones=list(tombstone_rows),
        )
        if should_skip:
            skipped_duplicate += 1
            continue

        candidate = SkillProposalCandidate(
            name=candidate.name,
            purpose=candidate.purpose,
            domain=candidate.domain,
            procedure=candidate.procedure,
            evidence_task_ids=candidate.evidence_task_ids,
            confidence=candidate.confidence,
            proposal_reason=candidate.proposal_reason,
            duplicate_risk=duplicate_risk,
            safety_notes=candidate.safety_notes,
            pattern_key=candidate.pattern_key,
        )

        metadata = {
            "skillsmith": True,
            "pattern_key": candidate.pattern_key,
            "evidence_task_ids": list(candidate.evidence_task_ids),
            "confidence": candidate.confidence,
            "proposal_reason": candidate.proposal_reason,
            "duplicate_risk": candidate.duplicate_risk,
        }

        sqlite.execute("BEGIN IMMEDIATE")
        try:
            skill_id = kuzu_create_skill(
                sqlite,
                kuzu_conn,
                name=candidate.name,
                purpose=candidate.purpose,
                domain=candidate.domain,
                procedure=candidate.procedure,
                status="proposed",
                trust_level="untrusted",
                safety_notes=candidate.safety_notes,
                inputs_schema_json=json.dumps(metadata, separators=(",", ":")),
            )
            sqlite.commit()
        except Exception:
            sqlite.rollback()
            raise

        row = sqlite.execute("SELECT * FROM skills WHERE id = ?", (skill_id,)).fetchone()
        assert row is not None
        created.append(_row_to_proposal_record(row))
        existing_patterns.add(pattern_key)

    return SkillsmithScanResult(
        proposals_created=len(created),
        proposals=tuple(created),
        skipped_duplicate=skipped_duplicate,
        skipped_insufficient_evidence=skipped_insufficient,
    )
