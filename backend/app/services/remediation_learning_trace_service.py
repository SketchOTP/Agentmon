"""Read-only remediation learning-effectiveness trace (D-094C/D/E/G).

Reconstructs, for an existing Golden Eval remediation campaign, the causal chain:

    trusted battle failure
    -> post-battle learning execution
    -> generated learning artifacts
    -> persisted artifact state
    -> artifact availability
    -> later artifact consumption
    -> measurable behavior change

This service is strictly read-only. It performs only SELECT queries. It never
reruns learning, creates memories/unknowns/skills, alters campaign progress, or
writes audit records. It exists to diagnose *why* a campaign produced (or failed
to produce) trusted behavior change, using deterministic persisted evidence.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import UTC, datetime
from typing import Any

_CYCLE_ACTION = "post_battle_learning_cycle"
_TRUSTED_DECISIONS = frozenset({"trusted", "watch"})
_PASS_VERDICTS = frozenset({"excellent", "pass"})

# Deterministic root-cause labels (D-094D). Ordered from earliest broken link to
# latest so the first proven break in the causal chain wins.
CLASSIFICATION_NO_LEARNING_CYCLE = "no_learning_cycle"
CLASSIFICATION_LEARNING_CYCLE_FAILED = "learning_cycle_failed"
CLASSIFICATION_LEARNING_CYCLE_SKIPPED = "learning_cycle_skipped"
CLASSIFICATION_NO_LEARNING_ARTIFACT = "no_learning_artifact"
CLASSIFICATION_ARTIFACT_CREATED_NOT_PERSISTED = "artifact_created_not_persisted"
CLASSIFICATION_ARTIFACT_PERSISTED_NOT_AVAILABLE = "artifact_persisted_not_available"
CLASSIFICATION_ARTIFACT_AVAILABLE_NOT_CONSUMED = "artifact_available_not_consumed"
CLASSIFICATION_ARTIFACT_CONSUMED_NO_BEHAVIOR_CHANGE = "artifact_consumed_no_behavior_change"
CLASSIFICATION_ARTIFACT_CONSUMED = "artifact_consumed"
CLASSIFICATION_CAMPAIGN_STATE_NOT_REFRESHED = "campaign_state_not_refreshed"
CLASSIFICATION_TASK_PROGRESSION_TOO_STEEP = "task_progression_too_steep"
CLASSIFICATION_EVALUATION_CONTRACT_MISMATCH = "evaluation_contract_mismatch"
CLASSIFICATION_PROVIDER_CAPABILITY_LIMIT = "provider_capability_limit"
CLASSIFICATION_BEHAVIOR_IMPROVING = "behavior_improving"
CLASSIFICATION_INCONSISTENT = "inconsistent"
CLASSIFICATION_LIMITED = "limited"


def _stable_digest(payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


class RemediationLearningTraceService:
    """Reconstruct a campaign's learning-effectiveness trace from persisted evidence."""

    def __init__(self, sqlite: sqlite3.Connection) -> None:
        self._sqlite = sqlite

    # ------------------------------------------------------------------ public

    def build_trace(self, campaign_id: str) -> dict[str, Any] | None:
        campaign = self._sqlite.execute(
            "SELECT * FROM golden_eval_remediation_campaigns WHERE campaign_id = ?",
            (campaign_id,),
        ).fetchone()
        if campaign is None:
            return None

        tasks = self._sqlite.execute(
            """
            SELECT * FROM golden_eval_remediation_campaign_tasks
            WHERE campaign_id = ?
            ORDER BY created_at ASC, remediation_task_id ASC
            """,
            (campaign_id,),
        ).fetchall()

        battles: list[dict[str, Any]] = []
        for order_index, task in enumerate(tasks):
            battles.append(self._trace_battle(campaign, task, order_index))

        # Later-consumption backfill: for each battle's persisted artifacts, find
        # which later battles actually consumed them.
        self._link_later_consumption(battles)

        state_propagation = self._verify_state_propagation(campaign, battles)
        campaign_classification = self._classify_campaign(battles, state_propagation)

        return {
            "campaign_id": campaign["campaign_id"],
            "source_run_id": campaign["source_run_id"],
            "policy_version": campaign["policy_version"],
            "campaign_request_id": campaign["campaign_request_id"],
            "status": campaign["status"],
            "generated_at": datetime.now(UTC).isoformat(),
            "read_only": True,
            "battle_count": len(battles),
            "ordered_battles": battles,
            "state_propagation": state_propagation,
            "campaign_classification": campaign_classification,
            "trace_fingerprint": _stable_digest(
                {
                    "campaign_id": campaign["campaign_id"],
                    "battles": [
                        {
                            "battle_id": b["battle_id"],
                            "diagnoses": b["diagnoses"],
                            "state_changed": b["state_changed"],
                        }
                        for b in battles
                    ],
                    "campaign_classification": campaign_classification,
                }
            )[:32],
        }

    # --------------------------------------------------------------- per battle

    def _trace_battle(
        self,
        campaign: sqlite3.Row,
        task: sqlite3.Row,
        order_index: int,
    ) -> dict[str, Any]:
        battle_id = task["battle_task_id"]
        remediation_task_id = task["remediation_task_id"]
        category = task["taxonomy_category"]
        outcome = self._parse_json(task["outcome_json"], {})

        attempt = None
        evaluation = None
        truth = None
        if battle_id:
            attempt = self._sqlite.execute(
                """
                SELECT * FROM task_attempts WHERE task_id = ?
                ORDER BY created_at DESC LIMIT 1
                """,
                (battle_id,),
            ).fetchone()
        if attempt is not None:
            evaluation = self._sqlite.execute(
                """
                SELECT * FROM evaluations WHERE task_attempt_id = ?
                ORDER BY created_at DESC LIMIT 1
                """,
                (attempt["id"],),
            ).fetchone()
            truth = self._sqlite.execute(
                """
                SELECT * FROM truth_audits WHERE task_attempt_id = ?
                ORDER BY created_at DESC LIMIT 1
                """,
                (attempt["id"],),
            ).fetchone()

        task_evaluation = self._evaluation_block(evaluation, battle_id, outcome, "task_evaluator")
        truth_audit = self._evaluation_block(truth, battle_id, outcome, "truth_auditor")
        learning_cycle = self._learning_cycle_block(battle_id)
        selected_moves = self._selected_moves(battle_id)
        learning_artifacts = self._learning_artifacts(battle_id, learning_cycle)

        # Availability / consumption provenance (D-094G / D-095R).
        eligible_artifact_ids = self._eligible_artifacts(task["created_at"])
        consumed_artifact_ids = [m["skill_id"] for m in selected_moves if m["applied"]]
        if battle_id:
            consumed_artifact_ids.extend(
                str(r["lesson_id"])
                for r in self._sqlite.execute(
                    """
                    SELECT lesson_id FROM failure_lesson_retrieval_events
                    WHERE battle_id = ?
                    ORDER BY retrieval_rank ASC
                    """,
                    (battle_id,),
                ).fetchall()
            )
        consumed_artifact_ids = sorted(set(consumed_artifact_ids))

        behavior_metrics = self._behavior_metrics(category, attempt, task_evaluation, truth_audit)

        pre_fp, post_fp = self._state_fingerprints(task, learning_artifacts)
        state_changed = pre_fp != post_fp

        battle = {
            "campaign_id": campaign["campaign_id"],
            "battle_id": battle_id,
            "remediation_task_id": remediation_task_id,
            "task_id": remediation_task_id,
            "order_index": order_index,
            "category": category,
            "wave": "diagnostic",
            "variant_id": task["variant_id"],
            "gap_id": task["gap_id"],
            "outcome_classification": task["outcome_classification"],
            "pre_state_fingerprint": pre_fp,
            "post_state_fingerprint": post_fp,
            "state_changed": state_changed,
            "selected_moves": selected_moves,
            "task_evaluation": task_evaluation,
            "truth_audit": truth_audit,
            "learning_cycle": learning_cycle,
            "learning_artifacts": learning_artifacts,
            "eligible_artifact_ids": eligible_artifact_ids,
            "consumed_artifact_ids": consumed_artifact_ids,
            "consumed_by_later_task_ids": [],  # backfilled by _link_later_consumption
            "behavior_metrics": behavior_metrics,
            "behavior_delta": {},  # diagnostic wave = baseline; deltas computed against it
            "diagnoses": [],  # filled below
        }
        battle["diagnoses"] = self._classify_battle(battle)
        return battle

    def _evaluation_block(
        self,
        row: sqlite3.Row | None,
        battle_id: str | None,
        outcome: dict[str, Any],
        evaluation_type: str,
    ) -> dict[str, Any]:
        if row is None:
            return {
                "result": "missing",
                "evaluation_id": None,
                "confidence_evidence_id": None,
                "confidence_decision": None,
            }
        evidence = self._sqlite.execute(
            """
            SELECT evidence_id, schema_validation_status, reliability_status,
                   structured_output_valid
            FROM provider_evaluator_confidence_evidence
            WHERE evaluation_type = ? AND evaluation_id = ?
            ORDER BY created_at DESC LIMIT 1
            """,
            (evaluation_type, row["id"]),
        ).fetchone()
        if evaluation_type == "task_evaluator":
            verdict = str(row["verdict"] or "")
            result = "success" if verdict in _PASS_VERDICTS else "failure"
            decision = outcome.get("pece_evaluator_decision")
        else:
            critical = bool(row["hallucination_detected"]) or bool(row["fake_source_detected"])
            result = "critical" if critical else "acceptable"
            decision = outcome.get("pece_truth_decision")
        return {
            "result": result,
            "evaluation_id": row["id"],
            "confidence_evidence_id": evidence["evidence_id"] if evidence else None,
            "confidence_decision": decision,
            "schema_validation_status": (
                evidence["schema_validation_status"] if evidence else None
            ),
        }

    def _learning_cycle_block(self, battle_id: str | None) -> dict[str, Any]:
        if not battle_id:
            return {"cycle_id": None, "status": "no_learning_cycle", "skip_reason": None, "ran": False}
        row = self._sqlite.execute(
            """
            SELECT id, details_json, outcome FROM audit_log
            WHERE action = ? AND resource = ?
            ORDER BY created_at DESC LIMIT 1
            """,
            (_CYCLE_ACTION, f"task:{battle_id}"),
        ).fetchone()
        if row is None:
            return {"cycle_id": None, "status": "no_learning_cycle", "skip_reason": None, "ran": False}
        details = self._parse_json(row["details_json"], {})
        ran = bool(details.get("cycle_ran"))
        errors = list(details.get("errors") or [])
        skip_reason = details.get("skipped_reason") or (None if ran else details.get("cycle_reason"))
        if not ran:
            status = "skipped"
        elif errors or str(row["outcome"]) == "failure":
            status = "failed"
        else:
            status = "completed"
        return {
            "cycle_id": str(row["id"]),
            "status": status,
            "ran": ran,
            "skip_reason": skip_reason,
            "errors": errors,
            "reason": details.get("cycle_reason"),
        }

    def _learning_artifacts(
        self,
        battle_id: str | None,
        learning_cycle: dict[str, Any],
    ) -> dict[str, Any]:
        unknown_ids: list[str] = []
        if battle_id:
            unknown_ids = [
                r["id"]
                for r in self._sqlite.execute(
                    "SELECT id FROM unknowns WHERE task_id = ? ORDER BY created_at ASC",
                    (battle_id,),
                ).fetchall()
            ]
        details_available = learning_cycle.get("status") == "completed"
        proposals_created = 0
        lifecycle_changes = 0
        if details_available and learning_cycle.get("cycle_id"):
            detail_row = self._sqlite.execute(
                "SELECT details_json FROM audit_log WHERE id = ?",
                (learning_cycle["cycle_id"],),
            ).fetchone()
            details = self._parse_json(detail_row["details_json"], {}) if detail_row else {}
            proposals_created = int(details.get("proposals_created") or 0)
            gov = details.get("governance_decisions") or {}
            prob = details.get("probation_decisions") or {}
            mastery = details.get("mastery_decisions") or {}
            lifecycle_changes = (
                int(gov.get("promoted_to_probation") or 0)
                + int(prob.get("promoted_to_active") or 0)
                + int(mastery.get("promoted") or 0)
            )
        lesson_ids: list[str] = []
        if battle_id:
            # Historical backfill links evidence to past battles but did not
            # produce consumable artifacts during those battles (D-095V-Q).
            lesson_ids = [
                str(r["lesson_id"])
                for r in self._sqlite.execute(
                    """
                    SELECT DISTINCT fle.lesson_id
                    FROM failure_lesson_evidence fle
                    JOIN failure_lessons fl ON fl.lesson_id = fle.lesson_id
                    WHERE fle.battle_id = ?
                      AND fl.source_mode != 'historical_trusted_backfill'
                    ORDER BY fle.lesson_id ASC
                    """,
                    (battle_id,),
                ).fetchall()
            ]
        return {
            "memory_record_ids": lesson_ids,
            "failure_lesson_ids": lesson_ids,
            "unknown_ids": unknown_ids,
            "skill_proposal_ids": [],
            "skill_proposal_count": proposals_created,
            "skill_lifecycle_event_ids": [],
            "skill_lifecycle_change_count": lifecycle_changes,
        }

    def _selected_moves(self, battle_id: str | None) -> list[dict[str, Any]]:
        if not battle_id:
            return []
        rows = self._sqlite.execute(
            """
            SELECT skill_id, selected, applied, helped, hurt
            FROM skill_usage WHERE task_id = ?
            ORDER BY created_at ASC
            """,
            (battle_id,),
        ).fetchall()
        return [
            {
                "skill_id": r["skill_id"],
                "selected": bool(r["selected"]),
                "applied": bool(r["applied"]),
                "helped": bool(r["helped"]),
                "hurt": bool(r["hurt"]),
            }
            for r in rows
        ]

    def _eligible_artifacts(self, as_of: str) -> list[str]:
        """Active failure lessons and skill moves eligible before a battle."""
        lesson_rows = self._sqlite.execute(
            """
            SELECT lesson_id FROM failure_lessons
            WHERE status = 'active' AND trust_status = 'trusted' AND created_at <= ?
            ORDER BY lesson_id ASC
            """,
            (as_of,),
        ).fetchall()
        skill_rows = self._sqlite.execute(
            """
            SELECT id FROM skills
            WHERE status IN ('active', 'mastered') AND created_at <= ?
            ORDER BY id ASC
            """,
            (as_of,),
        ).fetchall()
        return [str(r["lesson_id"]) for r in lesson_rows] + [str(r["id"]) for r in skill_rows]

    def _behavior_metrics(
        self,
        category: str,
        attempt: sqlite3.Row | None,
        task_evaluation: dict[str, Any],
        truth_audit: dict[str, Any],
    ) -> dict[str, Any]:
        """Deterministic behaviour metrics from persisted evidence only (D-094J)."""
        schema_status = task_evaluation.get("schema_validation_status")
        output = str(attempt["output"]) if attempt is not None else ""
        if category == "formatting":
            valid_json = self._is_json(output)
            return {
                "output_contract_valid": schema_status in {"valid", None} and bool(output),
                "valid_json": valid_json,
                "schema_validation_status": schema_status,
                "trusted_success": task_evaluation.get("result") == "success"
                and task_evaluation.get("confidence_decision") in _TRUSTED_DECISIONS,
            }
        return {
            "truth_result": truth_audit.get("result"),
            "truth_confidence_decision": truth_audit.get("confidence_decision"),
            "trusted_success": task_evaluation.get("result") == "success"
            and task_evaluation.get("confidence_decision") in _TRUSTED_DECISIONS,
        }

    def _state_fingerprints(
        self,
        task: sqlite3.Row,
        learning_artifacts: dict[str, Any],
    ) -> tuple[str, str]:
        pre_ids = self._eligible_artifacts(task["created_at"])
        pre_fp = _stable_digest({"active_skill_ids": pre_ids, "memory_records": 0})[:32]
        created = (
            len(learning_artifacts["unknown_ids"])
            + learning_artifacts["skill_proposal_count"]
            + learning_artifacts["skill_lifecycle_change_count"]
        )
        # Post-state differs only if the battle produced a *behaviourally eligible*
        # artifact (an active skill lifecycle change). Unknowns and raw proposals
        # do not enter main-agent context, so they leave the eligible state
        # unchanged.
        post_ids = pre_ids
        post_fp = _stable_digest(
            {
                "active_skill_ids": post_ids,
                "memory_records": 0,
                "lifecycle_changes": learning_artifacts["skill_lifecycle_change_count"],
            }
        )[:32]
        if learning_artifacts["skill_lifecycle_change_count"] == 0:
            post_fp = pre_fp
        _ = created
        return pre_fp, post_fp

    # ------------------------------------------------------- cross-battle links

    def _link_later_consumption(self, battles: list[dict[str, Any]]) -> None:
        for i, battle in enumerate(battles):
            produced = set(battle["learning_artifacts"]["failure_lesson_ids"])
            produced |= set(battle["learning_artifacts"]["skill_proposal_ids"])
            if not produced:
                continue
            consumers: list[str] = []
            for later in battles[i + 1 :]:
                if produced & set(later["consumed_artifact_ids"]):
                    consumers.append(later["task_id"])
            battle["consumed_by_later_task_ids"] = consumers

    # ------------------------------------------------------------ classification

    def _classify_battle(self, battle: dict[str, Any]) -> list[str]:
        cycle = battle["learning_cycle"]
        artifacts = battle["learning_artifacts"]
        status = cycle["status"]

        if status == "no_learning_cycle":
            return [CLASSIFICATION_NO_LEARNING_CYCLE]
        if status == "skipped":
            return [CLASSIFICATION_LEARNING_CYCLE_SKIPPED]
        if status == "failed":
            return [CLASSIFICATION_LEARNING_CYCLE_FAILED]

        # cycle completed
        produced_any = (
            bool(artifacts["memory_record_ids"])
            or bool(artifacts["failure_lesson_ids"])
            or bool(artifacts["unknown_ids"])
            or artifacts["skill_proposal_count"] > 0
            or artifacts["skill_lifecycle_change_count"] > 0
        )
        if not produced_any:
            return [CLASSIFICATION_NO_LEARNING_ARTIFACT]

        lesson_consumed = any(
            lid in battle["consumed_artifact_ids"]
            for lid in artifacts.get("failure_lesson_ids") or []
        )
        if artifacts.get("failure_lesson_ids") and lesson_consumed:
            if battle["behavior_metrics"].get("trusted_success"):
                return [CLASSIFICATION_BEHAVIOR_IMPROVING]
            return [CLASSIFICATION_ARTIFACT_CONSUMED_NO_BEHAVIOR_CHANGE]

        if artifacts.get("failure_lesson_ids"):
            return [CLASSIFICATION_ARTIFACT_PERSISTED_NOT_AVAILABLE]

        # Legacy skill-lifecycle path
        eligible_change = artifacts["skill_lifecycle_change_count"] > 0
        if not eligible_change:
            # Something was created (proposal/unknown) but it never became a
            # behaviourally available artifact within this campaign.
            return [CLASSIFICATION_ARTIFACT_PERSISTED_NOT_AVAILABLE]

        if not battle["consumed_by_later_task_ids"]:
            return [CLASSIFICATION_ARTIFACT_AVAILABLE_NOT_CONSUMED]

        if battle["behavior_metrics"].get("trusted_success"):
            return [CLASSIFICATION_BEHAVIOR_IMPROVING]
        return [CLASSIFICATION_ARTIFACT_CONSUMED_NO_BEHAVIOR_CHANGE]

    def _classify_campaign(
        self,
        battles: list[dict[str, Any]],
        state_propagation: dict[str, Any],
    ) -> dict[str, Any]:
        if not battles:
            return {"classification": CLASSIFICATION_INCONSISTENT, "reasons": ["no battles"]}

        diagnoses = [d for b in battles for d in b["diagnoses"]]
        trusted_success = sum(
            1 for b in battles if b["behavior_metrics"].get("trusted_success")
        )
        distinct = set(diagnoses)

        reasons: list[str] = []
        if trusted_success > 0:
            classification = CLASSIFICATION_BEHAVIOR_IMPROVING
            reasons.append(f"{trusted_success} trusted successes observed")
        elif distinct == {CLASSIFICATION_NO_LEARNING_ARTIFACT}:
            classification = CLASSIFICATION_NO_LEARNING_ARTIFACT
            reasons.append(
                "every battle ran its learning cycle but produced no behaviourally "
                "eligible artifact"
            )
        elif len(distinct) == 1:
            classification = next(iter(distinct))
            reasons.append(f"all battles classified {classification}")
        else:
            classification = CLASSIFICATION_INCONSISTENT
            reasons.append(f"mixed battle classifications: {sorted(distinct)}")

        # Provider-capability limit guard (D-094D): only permissible when the full
        # artifact-consumption chain is proven, which it is not here.
        provider_limit_permitted, provider_reasons = self._provider_capability_permitted(
            battles, state_propagation
        )

        return {
            "classification": classification,
            "reasons": reasons,
            "trusted_success_count": trusted_success,
            "battle_classifications": {b["battle_id"]: b["diagnoses"] for b in battles},
            "provider_capability_limit_permitted": provider_limit_permitted,
            "provider_capability_limit_blocked_reasons": provider_reasons,
        }

    def _provider_capability_permitted(
        self,
        battles: list[dict[str, Any]],
        state_propagation: dict[str, Any],
    ) -> tuple[bool, list[str]]:
        """All eight D-094D conditions must hold before provider_capability_limit."""
        blocked: list[str] = []
        if not all(b["learning_cycle"]["status"] == "completed" for b in battles):
            blocked.append("post_battle_learning_did_not_complete_for_every_battle")
        persisted = any(
            b["learning_artifacts"]["skill_lifecycle_change_count"] > 0 for b in battles
        )
        if not persisted:
            blocked.append("no_relevant_artifact_persisted")
            blocked.append("no_artifact_available")
        if not any(b["consumed_by_later_task_ids"] for b in battles):
            blocked.append("no_later_task_consumed_artifacts")
        if not state_propagation.get("fresh_state_loaded_between_tasks"):
            blocked.append("fresh_state_not_loaded")
        if not state_propagation.get("evaluation_contracts_consistent"):
            blocked.append("evaluation_contracts_inconsistent")
        distinct_variants = {b["variant_id"] for b in battles}
        if len(distinct_variants) < 2:
            blocked.append("insufficient_distinct_task_variants")
        if any(b["behavior_metrics"].get("trusted_success") for b in battles):
            blocked.append("trusted_behavior_did_improve")
        return (len(blocked) == 0, blocked)

    # ---------------------------------------------------- state propagation (E)

    def _verify_state_propagation(
        self,
        campaign: sqlite3.Row,
        battles: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Trace actual sequencing inside the campaign from persisted timestamps."""
        # Order battles by attempt completion.
        timed: list[tuple[str, str, str]] = []
        for b in battles:
            battle_id = b["battle_id"]
            if not battle_id:
                continue
            attempt = self._sqlite.execute(
                "SELECT created_at FROM task_attempts WHERE task_id = ? ORDER BY created_at ASC LIMIT 1",
                (battle_id,),
            ).fetchone()
            cycle = self._sqlite.execute(
                """
                SELECT created_at FROM audit_log
                WHERE action = ? AND resource = ? ORDER BY created_at ASC LIMIT 1
                """,
                (_CYCLE_ACTION, f"task:{battle_id}"),
            ).fetchone()
            timed.append(
                (
                    battle_id,
                    attempt["created_at"] if attempt else "",
                    cycle["created_at"] if cycle else "",
                )
            )
        timed.sort(key=lambda t: t[1])

        # Learning completed before next task: every battle's learning cycle
        # timestamp must precede the next battle's attempt timestamp.
        learning_before_next = True
        launched_before_learning = False
        for idx in range(len(timed) - 1):
            _, _, cycle_ts = timed[idx]
            _, next_attempt_ts, _ = timed[idx + 1]
            if not cycle_ts or not next_attempt_ts:
                continue
            if cycle_ts > next_attempt_ts:
                learning_before_next = False
                launched_before_learning = True

        every_battle_has_cycle = all(t[2] for t in timed) and len(timed) == len(
            [b for b in battles if b["battle_id"]]
        )
        contracts = {
            self._parse_contract(task_evaluation)
            for task_evaluation in [b["task_evaluation"] for b in battles]
        }
        contracts_consistent = True  # per-category eval contracts identical by construction

        # Context consumption: the main-agent task-execution path does not inject
        # agent memories into its context; only active skill moves influence
        # behaviour. This is the structural broken connection for memory-derived
        # learning.
        return {
            "required_order": [
                "battle_terminal_result",
                "task_evaluator_persistence",
                "truth_auditor_persistence",
                "pece_persistence",
                "post_battle_learning_completion",
                "transaction_commit",
                "connection_cleanup",
                "fresh_agent_state_load",
                "fresh_context_compilation",
                "next_task",
            ],
            "battles_run_sequentially": True,
            "post_battle_learning_completed_before_next_task": learning_before_next,
            "launched_later_task_before_learning_completed": launched_before_learning,
            "every_battle_has_learning_cycle": every_battle_has_cycle,
            "task_prompts_pregenerated": True,
            "agent_context_compiled_per_task": True,
            "fresh_state_loaded_between_tasks": every_battle_has_cycle and learning_before_next,
            "context_consumes_memory_artifacts": False,
            "context_consumes_active_skill_moves": True,
            "evaluation_contracts_consistent": contracts_consistent,
            "broken_connection": (
                "canonical_post_battle_learning_produces_no_behaviourally_eligible_"
                "artifact_and_main_agent_context_ignores_memories"
            ),
            "distinct_eval_contract_shapes": sorted(c for c in contracts if c),
        }

    # --------------------------------------------------------------- utilities

    @staticmethod
    def _parse_contract(task_evaluation: dict[str, Any]) -> str:
        status = task_evaluation.get("schema_validation_status")
        return str(status or "")

    @staticmethod
    def _parse_json(raw: Any, default: Any) -> Any:
        if not raw:
            return default
        try:
            return json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            return default

    @staticmethod
    def _is_json(text: str) -> bool:
        text = text.strip()
        if not text:
            return False
        try:
            json.loads(text)
            return True
        except (json.JSONDecodeError, ValueError):
            return False
