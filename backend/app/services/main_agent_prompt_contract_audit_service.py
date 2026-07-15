"""Read-only Main Agent prompt-role and response-contract audit (D-096C/D)."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from app.services.main_agent_context_service import (
    build_learned_constraints_section,
    compile_main_agent_system,
)
from app.services.main_agent_response_contract_service import (
    CompiledMainAgentResponseContract,
    compile_main_agent_response_contract,
)
from app.services.failure_lesson_retrieval_service import retrieve_failure_lessons
from app.services.skill_usage_service import build_skill_system_addon, resolve_selected_skills

_EVALUATOR_FIELD_MARKERS = frozenset(
    {
        "completion_score",
        "instruction_following",
        "factuality_score",
        "usefulness_score",
        "conciseness_score",
        "verdict",
    }
)
_TRUTH_AUDITOR_MARKERS = frozenset(
    {
        "hallucination_detected",
        "fake_source_detected",
        "uncertainty_handled_correctly",
        "penalty_xp",
        "unsupported_claims",
    }
)
_EVALUATOR_RUBRIC_MARKERS = frozenset({"rubric", "score the agent", "0-30", "0-20", "0-25"})
_ROLE_CONFUSION_COMPONENTS = frozenset(
    {"evaluator_schema", "evaluator_rubric", "truth_auditor_schema", "evaluator_system"}
)


def _stable_digest(payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def _content_fingerprint(content: str) -> str:
    return _stable_digest({"content": content})[:32]


@dataclass(frozen=True)
class PromptAuditInput:
    role: str
    component: str
    content: str


@dataclass(frozen=True)
class PromptComponent:
    role: str
    component: str
    fingerprint: str


@dataclass(frozen=True)
class PromptContractAudit:
    battle_id: str | None
    prompt_fingerprint: str
    message_roles: tuple[PromptComponent, ...]
    response_contract: dict[str, Any]
    evaluator_content_present: bool
    truth_auditor_content_present: bool
    conflicts: tuple[str, ...]
    classifications: tuple[str, ...]
    decision: str

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "battle_id": self.battle_id,
            "prompt_fingerprint": self.prompt_fingerprint,
            "message_roles": [
                {"role": item.role, "component": item.component, "fingerprint": item.fingerprint}
                for item in self.message_roles
            ],
            "response_contract": self.response_contract,
            "evaluator_content_present": self.evaluator_content_present,
            "truth_auditor_content_present": self.truth_auditor_content_present,
            "conflicts": list(self.conflicts),
            "classifications": list(self.classifications),
            "decision": self.decision,
        }


def _contains_markers(text: str, markers: frozenset[str], *, minimum: int = 2) -> bool:
    lowered = text.lower()
    hits = sum(1 for marker in markers if marker in lowered)
    return hits >= minimum


def _detect_classifications(
    *,
    response_contract: dict[str, Any] | None,
    learned_constraints: Sequence[str],
    selected_moves: Sequence[str],
    extra_components: Sequence[PromptAuditInput],
    provider_output_mode: str | None,
) -> tuple[tuple[str, ...], tuple[str, ...], str]:
    classifications: list[str] = []
    conflicts: list[str] = []

    contract_mode = str((response_contract or {}).get("mode") or "").lower()
    if not response_contract or not response_contract.get("present"):
        classifications.append("missing_response_contract")
    elif contract_mode == "json" and not response_contract.get("required_fields"):
        classifications.append("ambiguous_response_contract")

    for component in extra_components:
        content = component.content
        component_name = component.component
        if component_name in _ROLE_CONFUSION_COMPONENTS or (
            component.role == "system"
            and component_name.startswith("evaluator")
        ):
            classifications.append("message_role_confusion")
            conflicts.append(f"role_confusion:{component_name}")
        if component_name == "evaluator_schema" or _contains_markers(
            content, _EVALUATOR_FIELD_MARKERS
        ):
            classifications.append("evaluator_schema_leak")
        if component_name == "evaluator_rubric" or _contains_markers(
            content, _EVALUATOR_RUBRIC_MARKERS, minimum=1
        ):
            classifications.append("evaluator_rubric_leak")
        if component_name == "truth_auditor_schema" or _contains_markers(
            content, _TRUTH_AUDITOR_MARKERS
        ):
            classifications.append("truth_auditor_schema_leak")

    if contract_mode == "json":
        for move in selected_moves:
            if re.search(r"\byaml\b", move, re.I):
                classifications.append("move_instruction_conflict")
                conflicts.append("move_requires_yaml_under_json_contract")
        for lesson in learned_constraints:
            if "plain text only" in lesson.lower() and contract_mode == "json":
                classifications.append("learned_constraint_conflict")
                conflicts.append("lesson_conflicts_with_json_contract")
            if "json object" in lesson.lower() and contract_mode == "plain_text":
                classifications.append("learned_constraint_conflict")
                conflicts.append("lesson_conflicts_with_plain_text_contract")

    if provider_output_mode == "json_object" and contract_mode == "plain_text":
        classifications.append("output_mode_mismatch")
        conflicts.append("provider_json_object_vs_plain_text_contract")

    if (
        response_contract
        and response_contract.get("present")
        and "conflicting_response_contract" not in classifications
        and set(response_contract.get("required_fields") or [])
        & set(response_contract.get("forbidden_fields") or [])
    ):
        classifications.append("conflicting_response_contract")
        conflicts.append("required_fields_overlap_forbidden_fields")

    if not classifications:
        classifications.append("isolated")

    # Preserve priority order, dedupe.
    priority = (
        "evaluator_schema_leak",
        "evaluator_rubric_leak",
        "truth_auditor_schema_leak",
        "message_role_confusion",
        "missing_response_contract",
        "ambiguous_response_contract",
        "conflicting_response_contract",
        "move_instruction_conflict",
        "learned_constraint_conflict",
        "output_mode_mismatch",
        "isolated",
        "limited",
    )
    ordered = tuple(dict.fromkeys(classifications))
    decision = next((item for item in priority if item in ordered), ordered[-1])
    return tuple(ordered), tuple(dict.fromkeys(conflicts)), decision


def audit_prompt_components(
    *,
    battle_id: str | None = None,
    base_governance: str,
    response_contract: CompiledMainAgentResponseContract | None,
    learned_constraints: Sequence[str] = (),
    selected_moves: Sequence[str] = (),
    task_text: str = "",
    extra_components: Sequence[PromptAuditInput] = (),
    provider_output_mode: str | None = None,
) -> PromptContractAudit:
    components: list[PromptComponent] = [
        PromptComponent(
            role="system",
            component="base_governance",
            fingerprint=_content_fingerprint(base_governance),
        )
    ]
    contract_payload: dict[str, Any]
    if response_contract is None:
        contract_payload = {"present": False}
    else:
        contract_payload = {
            "present": True,
            "mode": response_contract.contract.expected_output_mode,
            "required_fields": list(response_contract.contract.required_fields),
            "optional_fields": list(response_contract.contract.optional_fields),
            "forbidden_fields": list(response_contract.contract.forbidden_fields),
            "forbidden_extra_prose": not response_contract.contract.allow_extra_prose,
            "fingerprint": response_contract.fingerprint,
        }
        components.append(
            PromptComponent(
                role="system",
                component="response_contract",
                fingerprint=response_contract.fingerprint,
            )
        )

    if learned_constraints:
        joined = "\n".join(learned_constraints)
        components.append(
            PromptComponent(
                role="system",
                component="learned_constraints",
                fingerprint=_content_fingerprint(joined),
            )
        )
    if selected_moves:
        joined = "\n\n".join(selected_moves)
        components.append(
            PromptComponent(
                role="system",
                component="selected_moves",
                fingerprint=_content_fingerprint(joined),
            )
        )
    if task_text.strip():
        components.append(
            PromptComponent(
                role="user",
                component="task",
                fingerprint=_content_fingerprint(task_text),
            )
        )
    for extra in extra_components:
        components.append(
            PromptComponent(
                role=extra.role,
                component=extra.component,
                fingerprint=_content_fingerprint(extra.content),
            )
        )

    prompt_fingerprint = _stable_digest(
        {
            "components": [
                {"role": c.role, "component": c.component, "fingerprint": c.fingerprint}
                for c in components
            ],
            "contract": contract_payload,
        }
    )[:32]

    classifications, conflicts, decision = _detect_classifications(
        response_contract=contract_payload,
        learned_constraints=learned_constraints,
        selected_moves=selected_moves,
        extra_components=extra_components,
        provider_output_mode=provider_output_mode,
    )
    evaluator_present = any(
        item in classifications
        for item in ("evaluator_schema_leak", "evaluator_rubric_leak", "message_role_confusion")
    )
    truth_present = "truth_auditor_schema_leak" in classifications
    return PromptContractAudit(
        battle_id=battle_id,
        prompt_fingerprint=prompt_fingerprint,
        message_roles=tuple(components),
        response_contract=contract_payload,
        evaluator_content_present=evaluator_present,
        truth_auditor_content_present=truth_present,
        conflicts=conflicts,
        classifications=classifications,
        decision=decision,
    )


_GOVERNANCE_BASE = (
    "You are AgentMon, a local-first AI creature completing user tasks. "
    "Answer clearly and admit uncertainty when needed."
)


class MainAgentPromptContractAuditService:
    """Read-only audit of persisted battles and campaigns."""

    def __init__(self, sqlite: sqlite3.Connection) -> None:
        self._sqlite = sqlite

    def audit_battle(self, battle_id: str) -> PromptContractAudit | None:
        task = self._sqlite.execute(
            "SELECT * FROM tasks WHERE id = ?", (battle_id,)
        ).fetchone()
        if task is None:
            return None

        attempt = self._sqlite.execute(
            """
            SELECT agent_id, used_skill_ids_json, provider_id
            FROM task_attempts WHERE task_id = ?
            ORDER BY created_at DESC LIMIT 1
            """,
            (battle_id,),
        ).fetchone()
        if attempt is None:
            return None

        agent = self._sqlite.execute(
            "SELECT * FROM agents WHERE id = ?",
            (attempt["agent_id"],),
        ).fetchone()
        if agent is None:
            return None

        remediation_task = self._sqlite.execute(
            """
            SELECT response_contract_json, expected_output_contract_json
            FROM golden_eval_remediation_campaign_tasks
            WHERE battle_task_id = ?
            LIMIT 1
            """,
            (battle_id,),
        ).fetchone()

        compiled_contract: CompiledMainAgentResponseContract | None = None
        if remediation_task is not None:
            # Prefer response_contract_json (D-096); fall back to expected_output_contract_json.
            raw = json.loads(
                remediation_task["response_contract_json"]
                or remediation_task["expected_output_contract_json"]
                or "{}"
            )
            if raw.get("expected_output_mode"):
                try:
                    compiled_contract = compile_main_agent_response_contract(raw)
                except Exception:
                    compiled_contract = None

        lessons = retrieve_failure_lessons(
            self._sqlite,
            agent_id=str(agent["id"]),
            capability_category=str(task["domain"] or task["task_type"] or "general"),
            domain=str(task["domain"] or task["task_type"] or "general"),
        )
        learned_section = build_learned_constraints_section(lessons)
        learned_lines = [
            line.strip("- ").strip()
            for line in learned_section.splitlines()
            if line.startswith("- ")
        ]

        selected_moves: list[str] = []
        provider_output_mode: str | None = None
        skill_ids = json.loads(attempt["used_skill_ids_json"] or "[]")
        skills = resolve_selected_skills(self._sqlite, skill_ids)
        move_addon = build_skill_system_addon(skills)
        if move_addon.strip():
            selected_moves = [move_addon]
        provider_row = self._sqlite.execute(
            "SELECT structured_output_mode FROM provider_configs WHERE id = ?",
            (attempt["provider_id"],),
        ).fetchone()
        if provider_row is not None:
            provider_output_mode = str(provider_row["structured_output_mode"] or "")

        base_governance = compile_main_agent_system(
            base_system=_GOVERNANCE_BASE,
            agent_name=str(agent["name"]),
            response_contract_addon=compiled_contract.rendered if compiled_contract else "",
            learned_constraints_addon=learned_section,
            skill_system_addon=selected_moves[0] if selected_moves else "",
        )

        return audit_prompt_components(
            battle_id=battle_id,
            base_governance=base_governance,
            response_contract=compiled_contract,
            learned_constraints=learned_lines,
            selected_moves=selected_moves,
            task_text=str(task["user_prompt"] or ""),
            provider_output_mode=provider_output_mode,
        )

    def audit_campaign(self, campaign_id: str) -> dict[str, Any] | None:
        row = self._sqlite.execute(
            "SELECT campaign_id FROM golden_eval_remediation_campaigns WHERE campaign_id = ?",
            (campaign_id,),
        ).fetchone()
        if row is None:
            return None
        battles = self._sqlite.execute(
            """
            SELECT battle_task_id FROM golden_eval_remediation_campaign_tasks
            WHERE campaign_id = ? AND battle_task_id IS NOT NULL
            ORDER BY created_at ASC
            """,
            (campaign_id,),
        ).fetchall()
        audits = []
        for battle in battles:
            battle_id = str(battle["battle_task_id"])
            audit = self.audit_battle(battle_id)
            if audit is not None:
                audits.append(audit.to_public_dict())
        decisions = {item["decision"] for item in audits}
        if "evaluator_schema_leak" in decisions or "evaluator_rubric_leak" in decisions:
            status = "evaluator_leak_detected"
        elif "missing_response_contract" in decisions:
            status = "missing_response_contract"
        elif decisions == {"isolated"}:
            status = "isolated"
        else:
            status = sorted(decisions)[0] if decisions else "unknown"
        return {
            "campaign_id": campaign_id,
            "prompt_contract_status": status,
            "battle_audits": audits,
        }
