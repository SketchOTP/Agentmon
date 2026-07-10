"""XP calculation and agent level progression."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from typing import Any

import kuzu

DIFFICULTY_MULTIPLIERS: dict[str, float] = {
    "trivial": 0.25,
    "easy": 0.5,
    "normal": 1.0,
    "hard": 1.5,
    "boss_battle": 2.5,
    "boss battle": 2.5,
}

XP_CLAMP_MIN = -100
XP_CLAMP_MAX = 100

RELIABILITY_XP_THRESHOLD = 0.8

EVOLUTION_STAGES: tuple[str, ...] = (
    "Hatchling",
    "Trained",
    "Specialist",
    "Veteran",
    "Elite",
    "Legendary",
)

DEFAULT_EVOLUTION_STAGE = EVOLUTION_STAGES[0]

HALLUCINATION_RATE_DESCRIPTION = (
    "Ratio of task attempts with detected hallucinations to task attempts "
    "with a completed truth audit (a row in truth_audits). Attempts without "
    "a completed truth audit are excluded from both numerator and denominator. "
    "Returns 0.0 when no audited attempts exist."
)


def difficulty_multiplier(difficulty: str) -> float:
    return DIFFICULTY_MULTIPLIERS.get(difficulty.lower().strip(), 1.0)


def reliability_xp_factor(reliability: float) -> float:
    """Return reliability coefficient when below threshold, else 1.0."""
    score = max(0.0, min(1.0, reliability))
    if score < RELIABILITY_XP_THRESHOLD:
        return score
    return 1.0


def compute_final_xp(
    evaluator_score: int,
    difficulty: str,
    penalty_xp: int,
    *,
    reliability_factor: float = 1.0,
) -> int:
    base = evaluator_score * difficulty_multiplier(difficulty)
    factor = max(0.0, min(1.0, reliability_factor))
    return max(XP_CLAMP_MIN, min(XP_CLAMP_MAX, round((base - penalty_xp) * factor)))


def xp_required_for_next_level(level: int) -> int:
    return round(100 * (level ** 1.35))


def apply_xp_to_agent(total_xp: int, current_level_xp: int, level: int, xp_delta: int) -> tuple[int, int, int]:
    """Return (new_total_xp, new_current_level_xp, new_level)."""
    total = total_xp + xp_delta
    current = current_level_xp + xp_delta
    new_level = level
    while current >= xp_required_for_next_level(new_level):
        current -= xp_required_for_next_level(new_level)
        new_level += 1
    while current < 0 and new_level > 1:
        new_level -= 1
        current += xp_required_for_next_level(new_level)
    current = max(0, current)
    total = max(0, total)
    return total, current, new_level


def verdict_from_score(total: int) -> str:
    if total >= 90:
        return "excellent"
    if total >= 75:
        return "pass"
    if total >= 60:
        return "weak_pass"
    if total >= 40:
        return "fail"
    return "severe_fail"


def cumulative_xp_for_level(level: int) -> int:
    """Total XP earned to reach level (progress within level starts at this floor)."""
    if level <= 1:
        return 0
    return sum(xp_required_for_next_level(i) for i in range(1, level))


def derive_level_stats_from_total_xp(total_xp: int) -> tuple[int, int]:
    """Return (level, current_level_xp) for accumulated total_xp."""
    level = 1
    floor = cumulative_xp_for_level(level)
    while True:
        ceiling = floor + xp_required_for_next_level(level)
        if total_xp >= ceiling:
            level += 1
            floor = ceiling
        else:
            break
    return level, total_xp - floor


def replay_agent_xp_from_ledger(deltas: list[int]) -> tuple[int, int, int]:
    """Replay append-only xp_delta values; trust ledger amounts without re-clamping."""
    total_xp = sum(deltas)
    level, current_level_xp = derive_level_stats_from_total_xp(total_xp)
    return level, total_xp, current_level_xp


def parse_utc_datetime(value: str) -> datetime:
    normalized = value.replace("Z", "+00:00")
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def compute_days_alive(created_at: str, *, now: datetime | None = None) -> int:
    """Whole UTC calendar days since agent creation."""
    reference = now or datetime.now(timezone.utc)
    delta = reference - parse_utc_datetime(created_at)
    return max(0, delta.days)


def count_passed_tasks(sqlite: sqlite3.Connection, agent_id: str) -> int:
    row = sqlite.execute(
        """
        SELECT COUNT(*) AS n
        FROM task_attempts ta
        JOIN evaluations e ON e.task_attempt_id = ta.id
        WHERE ta.agent_id = ?
          AND e.verdict IN ('pass', 'excellent')
        """,
        (agent_id,),
    ).fetchone()
    return int(row["n"]) if row else 0


def count_mastered_skills(sqlite: sqlite3.Connection) -> int:
    row = sqlite.execute(
        "SELECT COUNT(*) AS n FROM skills WHERE status = 'mastered'"
    ).fetchone()
    return int(row["n"]) if row else 0


def compute_hallucination_rate(sqlite: sqlite3.Connection, agent_id: str) -> float:
    """Compute agent hallucination rate from completed truth audits only.

    Formula: (attempts with hallucination_detected) / (attempts with a
    truth_audits record). Task attempts lacking a truth_audits row—pending,
    failed, or missing audits—are excluded from numerator and denominator.
    """
    row = sqlite.execute(
        """
        SELECT
            COUNT(*) AS total,
            COALESCE(SUM(tr.hallucination_detected), 0) AS hallucinations
        FROM task_attempts ta
        JOIN truth_audits tr ON tr.task_attempt_id = ta.id
        WHERE ta.agent_id = ?
        """,
        (agent_id,),
    ).fetchone()
    total = int(row["total"]) if row else 0
    if total == 0:
        return 0.0
    hallucinations = int(row["hallucinations"])
    return hallucinations / total


def count_agent_badges(kuzu_conn: kuzu.Connection, agent_id: str) -> int:
    try:
        result = kuzu_conn.execute(
            """
            MATCH (a:Agent {id: $agent_id})-[:AGENT_EARNED_BADGE]->(b:Badge)
            RETURN COUNT(b) AS n
            """,
            {"agent_id": agent_id},
        )
        if result.has_next():
            return int(result.get_next()[0])
    except RuntimeError:
        # ponytail: Badge rel may be absent on older Kuzu DBs; treat as zero badges
        return 0
    return 0


def derive_evolution_stage(
    *,
    total_xp: int,
    passed_tasks: int,
    badge_count: int,
    mastered_skills: int,
    hallucination_rate: float,
    days_alive: int,
) -> str:
    """Sequential evolution gates: each stage requires all prior gates.

    ``hallucination_rate`` must follow :func:`compute_hallucination_rate`
    (audited attempts only). Elite requires rate < 0.05; Legendary requires
    rate < 0.02 among other gates.
    """
    stage = DEFAULT_EVOLUTION_STAGE

    if total_xp < 1000 or passed_tasks < 20:
        return stage
    stage = "Trained"

    if total_xp < 5000 or badge_count < 1:
        return stage
    stage = "Specialist"

    if total_xp < 20000 or mastered_skills < 10:
        return stage
    stage = "Veteran"

    if total_xp < 50000 or hallucination_rate >= 0.05:
        return stage
    stage = "Elite"

    if total_xp >= 100000 and days_alive >= 30 and hallucination_rate < 0.02:
        stage = "Legendary"

    return stage


def collect_evolution_metrics(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    agent_id: str,
    created_at: str,
    *,
    now: datetime | None = None,
) -> dict[str, int | float]:
    """Collect evolution inputs; ``hallucination_rate`` uses audited attempts only."""
    return {
        "passed_tasks": count_passed_tasks(sqlite, agent_id),
        "badge_count": count_agent_badges(kuzu_conn, agent_id),
        "mastered_skills": count_mastered_skills(sqlite),
        "hallucination_rate": compute_hallucination_rate(sqlite, agent_id),
        "days_alive": compute_days_alive(created_at, now=now),
    }


def sync_agent_growth_state_from_ledger(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    agent_id: str,
) -> dict[str, Any]:
    """Replay xp_ledger and project level/XP/evolution onto SQLite agents + Kuzu Agent.

    Does not start or commit a transaction — callers own transaction boundaries.
    Evolution stage uses :func:`compute_hallucination_rate` (truth-audited attempts
    only) via :func:`collect_evolution_metrics`.
    """
    agent = sqlite.execute("SELECT * FROM agents WHERE id = ?", (agent_id,)).fetchone()
    if agent is None:
        raise ValueError(f"agent {agent_id} not found")

    rows = sqlite.execute(
        """
        SELECT xp_delta FROM xp_ledger
        WHERE agent_id = ?
        ORDER BY created_at ASC, id ASC
        """,
        (agent_id,),
    ).fetchall()
    deltas = [int(row["xp_delta"]) for row in rows]
    level, total_xp, current_level_xp = replay_agent_xp_from_ledger(deltas)

    metrics = collect_evolution_metrics(
        sqlite,
        kuzu_conn,
        agent_id,
        str(agent["created_at"]),
    )
    evolution_stage = derive_evolution_stage(
        total_xp=total_xp,
        passed_tasks=int(metrics["passed_tasks"]),
        badge_count=int(metrics["badge_count"]),
        mastered_skills=int(metrics["mastered_skills"]),
        hallucination_rate=float(metrics["hallucination_rate"]),
        days_alive=int(metrics["days_alive"]),
    )
    now = datetime.now(timezone.utc).isoformat()

    sqlite.execute(
        """
        UPDATE agents
        SET level = ?, total_xp = ?, current_level_xp = ?,
            evolution_stage = ?, updated_at = ?
        WHERE id = ?
        """,
        (level, total_xp, current_level_xp, evolution_stage, now, agent_id),
    )
    kuzu_conn.execute(
        """
        MATCH (a:Agent {id: $agent_id})
        SET a.level = $level,
            a.total_xp = $total_xp,
            a.current_level_xp = $current_xp,
            a.evolution_stage = $evolution_stage
        """,
        {
            "agent_id": agent_id,
            "level": level,
            "total_xp": total_xp,
            "current_xp": current_level_xp,
            "evolution_stage": evolution_stage,
        },
    )
    return {
        "level": level,
        "total_xp": total_xp,
        "current_level_xp": current_level_xp,
        "evolution_stage": evolution_stage,
        "ledger_events": len(deltas),
    }


def recompute_agent_level_from_ledger(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    agent_id: str,
) -> dict[str, Any]:
    """Idempotent repair: replay xp_ledger under SQLite write lock, sync SQLite + Kuzu.

    Evolution stage uses :func:`compute_hallucination_rate` (truth-audited
    attempts only) via :func:`collect_evolution_metrics`.

    Atomicity (D-029): on Kuzu write failure after SQLite mutation in this
    request, the SQLite transaction is rolled back. This is not two-phase
    commit across SQLite and Kuzu — crash/connection loss mid-sync remains a
    residual risk outside this guarantee.
    """
    sqlite.execute("BEGIN IMMEDIATE")
    try:
        agent = sqlite.execute("SELECT * FROM agents WHERE id = ?", (agent_id,)).fetchone()
        if agent is None:
            raise ValueError(f"agent {agent_id} not found")

        before = {
            "level": int(agent["level"]),
            "total_xp": int(agent["total_xp"]),
            "current_level_xp": int(agent["current_level_xp"]),
            "evolution_stage": str(agent["evolution_stage"]),
        }

        growth = sync_agent_growth_state_from_ledger(sqlite, kuzu_conn, agent_id)
        after = {
            "level": growth["level"],
            "total_xp": growth["total_xp"],
            "current_level_xp": growth["current_level_xp"],
            "evolution_stage": growth["evolution_stage"],
        }
        sqlite.commit()
        return {
            "agent_id": agent_id,
            "before": before,
            "after": after,
            "ledger_events": growth["ledger_events"],
            "changed": before != after,
            "evolution_stage": growth["evolution_stage"],
        }
    except Exception:
        sqlite.rollback()
        raise
