"""Skill lifecycle orchestration — SQLite transactions + Kuzu dual-write."""

from __future__ import annotations

import sqlite3
from typing import Any

import kuzu

from app.db.kuzudb import (
    archive_skill_as_tombstone,
    create_skill as kuzu_create_skill,
    record_skill_usage as kuzu_record_skill_usage,
    update_skill as kuzu_update_skill,
)

_GOVERNANCE_TRANSITIONS: dict[str, frozenset[str]] = {
    "proposed": frozenset({"probation", "rejected"}),
}

_PROBATION_GOVERNANCE_TRANSITIONS: dict[str, frozenset[str]] = {
    "probation": frozenset({"active", "rejected"}),
}

_MASTERY_GOVERNANCE_TRANSITIONS: dict[str, frozenset[str]] = {
    "active": frozenset({"mastered"}),
}

_ALLOWED_TRANSITIONS: dict[str, frozenset[str]] = {
    "candidate": frozenset({"probation", "rejected"}),
    "probation": frozenset({"active"}),
    "active": frozenset({"mastered"}),
}


def count_non_archived_skills(sqlite: sqlite3.Connection) -> int:
    """Count skills that are not archived (for agent summary stats)."""
    row = sqlite.execute(
        "SELECT COUNT(*) AS n FROM skills WHERE status != 'archived'"
    ).fetchone()
    return int(row["n"]) if row else 0


class SkillLifecycleService:
    """Phase-1 declarative skill lifecycle with SQLite+Kuzu atomicity."""

    def __init__(self, sqlite: sqlite3.Connection, kuzu_conn: kuzu.Connection) -> None:
        self._sqlite = sqlite
        self._kuzu = kuzu_conn

    def list_equipped_moves(self, agent_level: int, *, slot_capacity: int) -> list[sqlite3.Row]:
        """Active slot skills: pinned first, then last_used_at DESC, capped by capacity."""
        rows = self._sqlite.execute(
            """
            SELECT *
            FROM skills
            WHERE status IN ('active', 'probation', 'mastered')
               OR (pinned = 1 AND status NOT IN ('archived', 'rejected'))
            ORDER BY pinned DESC,
                     CASE WHEN last_used_at IS NULL THEN 1 ELSE 0 END,
                     last_used_at DESC,
                     created_at DESC
            LIMIT ?
            """,
            (slot_capacity,),
        ).fetchall()
        return list(rows)

    def get_skill(self, skill_id: str) -> sqlite3.Row | None:
        return self._sqlite.execute(
            "SELECT * FROM skills WHERE id = ?", (skill_id,)
        ).fetchone()

    def create_skill(
        self,
        *,
        name: str,
        purpose: str,
        domain: str = "general",
        procedure: str = "",
        skill_id: str | None = None,
    ) -> str:
        self._sqlite.execute("BEGIN IMMEDIATE")
        try:
            new_id = kuzu_create_skill(
                self._sqlite,
                self._kuzu,
                name=name,
                purpose=purpose,
                domain=domain,
                skill_id=skill_id,
                status="candidate",
                trust_level="untrusted",
                version=1,
                procedure=procedure,
            )
            self._sqlite.commit()
            return new_id
        except Exception:
            self._sqlite.rollback()
            raise

    def mastery_governance_transition(self, skill_id: str, new_status: str) -> None:
        """Autonomous mastery review — active → mastered only."""
        row = self._sqlite.execute(
            "SELECT status FROM skills WHERE id = ?", (skill_id,)
        ).fetchone()
        if row is None:
            raise ValueError(f"skill {skill_id} not found")
        current = str(row["status"])
        allowed = _MASTERY_GOVERNANCE_TRANSITIONS.get(current, frozenset())
        if new_status not in allowed:
            raise ValueError(
                f"invalid mastery governance transition: {current} -> {new_status}"
            )
        if new_status != "mastered":
            raise ValueError(
                f"mastery governance cannot promote to {new_status}"
            )
        owns_tx = not self._sqlite.in_transaction
        if owns_tx:
            self._sqlite.execute("BEGIN IMMEDIATE")
        try:
            kuzu_update_skill(self._sqlite, self._kuzu, skill_id, status=new_status)
            if owns_tx:
                self._sqlite.commit()
        except Exception:
            if owns_tx:
                self._sqlite.rollback()
            raise

    def probation_governance_transition(self, skill_id: str, new_status: str) -> None:
        """Autonomous probation review — probation → active or rejected only."""
        row = self._sqlite.execute(
            "SELECT status FROM skills WHERE id = ?", (skill_id,)
        ).fetchone()
        if row is None:
            raise ValueError(f"skill {skill_id} not found")
        current = str(row["status"])
        allowed = _PROBATION_GOVERNANCE_TRANSITIONS.get(current, frozenset())
        if new_status not in allowed:
            raise ValueError(
                f"invalid probation governance transition: {current} -> {new_status}"
            )
        if new_status in {"mastered", "archived"}:
            raise ValueError(
                f"probation governance cannot promote to {new_status}"
            )
        owns_tx = not self._sqlite.in_transaction
        if owns_tx:
            self._sqlite.execute("BEGIN IMMEDIATE")
        try:
            kuzu_update_skill(self._sqlite, self._kuzu, skill_id, status=new_status)
            if owns_tx:
                self._sqlite.commit()
        except Exception:
            if owns_tx:
                self._sqlite.rollback()
            raise

    def governance_transition_status(self, skill_id: str, new_status: str) -> None:
        """Autonomous Librarian transitions — proposed → probation or rejected only."""
        row = self._sqlite.execute(
            "SELECT status FROM skills WHERE id = ?", (skill_id,)
        ).fetchone()
        if row is None:
            raise ValueError(f"skill {skill_id} not found")
        current = str(row["status"])
        allowed = _GOVERNANCE_TRANSITIONS.get(current, frozenset())
        if new_status not in allowed:
            raise ValueError(
                f"invalid governance transition: {current} -> {new_status}"
            )
        if new_status in {"active", "mastered", "archived"}:
            raise ValueError(
                f"governance cannot promote to {new_status}"
            )
        owns_tx = not self._sqlite.in_transaction
        if owns_tx:
            self._sqlite.execute("BEGIN IMMEDIATE")
        try:
            kuzu_update_skill(self._sqlite, self._kuzu, skill_id, status=new_status)
            if owns_tx:
                self._sqlite.commit()
        except Exception:
            if owns_tx:
                self._sqlite.rollback()
            raise

    def operator_transition_status(self, skill_id: str, new_status: str) -> None:
        """Operator Librarian transitions — separate from declarative patch flow."""
        row = self._sqlite.execute(
            "SELECT status FROM skills WHERE id = ?", (skill_id,)
        ).fetchone()
        if row is None:
            raise ValueError(f"skill {skill_id} not found")
        self._sqlite.execute("BEGIN IMMEDIATE")
        try:
            kuzu_update_skill(self._sqlite, self._kuzu, skill_id, status=new_status)
            self._sqlite.commit()
        except Exception:
            self._sqlite.rollback()
            raise

    def transition_status(self, skill_id: str, new_status: str) -> None:
        row = self._sqlite.execute(
            "SELECT status FROM skills WHERE id = ?", (skill_id,)
        ).fetchone()
        if row is None:
            raise ValueError(f"skill {skill_id} not found")
        current = str(row["status"])
        allowed = _ALLOWED_TRANSITIONS.get(current, frozenset())
        if new_status not in allowed:
            raise ValueError(
                f"invalid status transition: {current} -> {new_status}"
            )
        self._sqlite.execute("BEGIN IMMEDIATE")
        try:
            kuzu_update_skill(self._sqlite, self._kuzu, skill_id, status=new_status)
            self._sqlite.commit()
        except Exception:
            self._sqlite.rollback()
            raise

    def set_pinned(self, skill_id: str, pinned: bool) -> None:
        row = self._sqlite.execute(
            "SELECT id FROM skills WHERE id = ?", (skill_id,)
        ).fetchone()
        if row is None:
            raise ValueError(f"skill {skill_id} not found")
        self._sqlite.execute("BEGIN IMMEDIATE")
        try:
            kuzu_update_skill(self._sqlite, self._kuzu, skill_id, pinned=int(pinned))
            self._sqlite.commit()
        except Exception:
            self._sqlite.rollback()
            raise

    def archive_skill(
        self,
        skill_id: str,
        *,
        removal_reason: str,
        embedding_hash: str,
    ) -> str:
        row = self._sqlite.execute(
            "SELECT id FROM skills WHERE id = ?", (skill_id,)
        ).fetchone()
        if row is None:
            raise ValueError(f"skill {skill_id} not found")
        self._sqlite.execute("BEGIN IMMEDIATE")
        try:
            tombstone_id = archive_skill_as_tombstone(
                self._sqlite,
                self._kuzu,
                skill_id,
                removal_reason=removal_reason,
                embedding_hash=embedding_hash,
            )
            self._sqlite.commit()
            return tombstone_id
        except Exception:
            self._sqlite.rollback()
            raise

    def record_usage(
        self,
        *,
        skill_id: str,
        task_id: str,
        usage_id: str | None = None,
        **fields: Any,
    ) -> str:
        owns_tx = not self._sqlite.in_transaction
        if owns_tx:
            self._sqlite.execute("BEGIN IMMEDIATE")
        try:
            new_usage_id = kuzu_record_skill_usage(
                self._sqlite,
                self._kuzu,
                skill_id=skill_id,
                task_id=task_id,
                usage_id=usage_id,
                **fields,
            )
            if owns_tx:
                self._sqlite.commit()
            return new_usage_id
        except Exception:
            if owns_tx:
                self._sqlite.rollback()
            raise
