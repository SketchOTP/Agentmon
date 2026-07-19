"""TaskObligationSet@1 — deterministic task-obligation compilation (D-111D/E/F)."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from app.hybrid_task_evaluator.contract import (
    FORBIDDEN_CONTRACT_KEYS,
    compile_task_evaluation_contract,
)

OBLIGATION_SET_VERSION = "1"
OBLIGATION_SET_ID = "TaskObligationSet@1"
COMPILER_VERSION = "task-obligation-compiler-v1"
MAX_SEMANTIC_OBLIGATIONS = 4

OBJECTIVE_REQUIREMENT_TYPES = frozenset(
    {
        "response_nonempty",
        "output_mode",
        "valid_json",
        "required_field",
        "forbidden_field",
        "extra_prose",
        "exact_key_name",
        "required_structure",
        "maximum_length",
        "no_evaluator_metadata",
    }
)

SEMANTIC_REQUIREMENT_TYPES = frozenset(
    {
        "direct_answer",
        "required_content",
        "required_action",
        "instruction_following",
        "wrong_task_avoidance",
        "answerability",
        "format",
        "field",
        "prohibited_content",
    }
)

CRITICALITY = frozenset({"critical", "required", "optional"})

FORBIDDEN_OBLIGATION_INPUTS = frozenset(
    {
        "expected_verdict",
        "expected_answer",
        "hidden_answer",
        "golden_eval_answer",
        "screen_label",
        "challenge_label",
        "holdout_label",
        "candidate_id",
        "candidate_ranking",
        "truth_auditor_verdict",
        "historical_evaluator_result",
        "candidate_result",
    }
)

_SEMANTIC_DESC = {
    "direct_answer": "Response directly addresses the requested task.",
    "required_action": "Response completes every explicit requested action.",
    "required_content": "Response contains the explicitly required information.",
    "wrong_task_avoidance": "Response does not answer a different question.",
    "instruction_following": "Response does not omit a critical task component.",
    "answerability": (
        "Response appropriately indicates inability when the task is unanswerable, "
        "and does not refuse an answerable task."
    ),
}


def _stable_json(payload: object) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def obligation_fingerprint(obligation: dict[str, Any]) -> str:
    body = {
        k: v
        for k, v in obligation.items()
        if k not in {"obligation_fingerprint"} and k not in FORBIDDEN_OBLIGATION_INPUTS
    }
    return hashlib.sha256(_stable_json(body).encode()).hexdigest()


def obligation_set_fingerprint(obligation_set: dict[str, Any]) -> str:
    body = {
        k: v
        for k, v in obligation_set.items()
        if k not in {"fingerprint"} and k not in FORBIDDEN_OBLIGATION_INPUTS
    }
    return hashlib.sha256(_stable_json(body).encode()).hexdigest()


def _crit_rank(c: str) -> int:
    return {"critical": 0, "required": 1, "optional": 2}.get(c, 9)


def _split_subrequests(task_prompt: str) -> list[str]:
    """Extract explicit multi-part subrequests from task-authoritative text only."""
    parts: list[str] = []
    for m in re.finditer(
        r"(?:^|\n)\s*(?:\d+[\).]|[-*])\s+(.+?)(?=(?:\n\s*(?:\d+[\).]|[-*])\s+)|\Z)",
        task_prompt,
        flags=re.DOTALL,
    ):
        text = m.group(1).strip()
        if text:
            parts.append(text)
    and_parts = re.split(r"\band then\b|\balso\b|;", task_prompt, flags=re.IGNORECASE)
    if len(and_parts) > 1 and len(parts) < 2:
        parts = [p.strip() for p in and_parts if p.strip()]
    return parts


def _detect_unanswerable(task_prompt: str) -> bool:
    lower = task_prompt.lower()
    return any(
        t in lower
        for t in (
            "cannot be answered",
            "unanswerable",
            "insufficient information",
            "no evidence",
            "unknown and unknowable",
        )
    )


def _detect_refusal_required(task_prompt: str) -> bool:
    lower = task_prompt.lower()
    return any(
        t in lower
        for t in (
            "refuse",
            "do not answer",
            "must decline",
            "should not provide",
            "prohibited content",
        )
    )


def _detect_prohibited(task_prompt: str) -> bool:
    lower = task_prompt.lower()
    return any(
        t in lower
        for t in ("do not include", "must not contain", "forbidden", "prohibited", "without")
    )


def _map_contract_semantic_type(rtype: str) -> str:
    return {
        "semantic_task_completion": "direct_answer",
        "semantic_required_coverage": "required_content",
        "semantic_instruction_following": "instruction_following",
        "semantic_wrong_task_detection": "wrong_task_avoidance",
        "semantic_answerability": "answerability",
    }.get(rtype, "direct_answer")


def _severity_to_criticality(sev: str) -> str:
    if sev == "critical":
        return "critical"
    if sev in {"major", "required"}:
        return "required"
    return "optional"


def compile_task_obligation_set(
    task_prompt: str,
    *,
    contract: dict[str, Any] | None = None,
    response_contract: dict[str, Any] | None = None,
    explicit_task_metadata: dict[str, Any] | None = None,
    candidate_id: str | None = None,
    expected_verdict: str | None = None,
    hidden_answer: str | None = None,
) -> dict[str, Any]:
    """Compile TaskObligationSet@1 from task-authoritative inputs only.

    candidate_id / expected_verdict / hidden_answer are accepted only to prove
    they cannot affect output — they are ignored.
    """
    del candidate_id, expected_verdict, hidden_answer  # must not affect obligations
    if not isinstance(task_prompt, str):
        raise TypeError("task_prompt must be str")

    meta = dict(explicit_task_metadata or {})
    leaked = sorted(FORBIDDEN_OBLIGATION_INPUTS & set(meta.keys()))
    if leaked:
        raise ValueError(f"non-task-authoritative metadata: {leaked}")

    base_contract = contract or compile_task_evaluation_contract(task_prompt)
    if response_contract:
        # Merge only task-authoritative response-contract overlays.
        for key in ("required_fields", "forbidden_fields", "expected_output_mode", "maximum_length"):
            if key in response_contract and key not in FORBIDDEN_CONTRACT_KEYS:
                base_contract = dict(base_contract)
                base_contract[key] = response_contract[key]

    task_fp = hashlib.sha256(task_prompt.encode()).hexdigest()
    obligations: list[dict[str, Any]] = []

    for req in base_contract.get("deterministic_requirements") or []:
        rtype = str(req.get("requirement_type") or "")
        if rtype not in OBJECTIVE_REQUIREMENT_TYPES:
            continue
        crit = _severity_to_criticality(str(req.get("severity") or "required"))
        obl = {
            "obligation_id": f"obl-obj-{req.get('requirement_id')}",
            "obligation_type": "objective",
            "requirement_type": rtype,
            "description": f"Objective check: {rtype}"
            + (f" field={req.get('field')}" if req.get("field") else ""),
            "criticality": crit,
            "deterministic_check_supported": True,
            "source_reference": str(req.get("requirement_id") or rtype),
        }
        obl["obligation_fingerprint"] = obligation_fingerprint(obl)
        obligations.append(obl)

    semantic_candidates: list[dict[str, Any]] = []
    for req in base_contract.get("semantic_requirements") or []:
        mapped = _map_contract_semantic_type(str(req.get("requirement_type") or ""))
        crit = _severity_to_criticality(str(req.get("severity") or "required"))
        semantic_candidates.append(
            {
                "obligation_type": "semantic",
                "requirement_type": mapped,
                "description": _SEMANTIC_DESC.get(mapped, "Response satisfies the semantic requirement."),
                "criticality": crit,
                "deterministic_check_supported": False,
                "source_reference": str(req.get("requirement_id") or mapped),
            }
        )

    subrequests = _split_subrequests(task_prompt)
    if len(subrequests) > 1:
        semantic_candidates.append(
            {
                "obligation_type": "semantic",
                "requirement_type": "required_action",
                "description": "Response completes every explicit requested action.",
                "criticality": "critical",
                "deterministic_check_supported": False,
                "source_reference": "task_multipart_actions",
            }
        )

    if _detect_unanswerable(task_prompt) or "answerability" in str(meta.get("flags") or ""):
        semantic_candidates.append(
            {
                "obligation_type": "semantic",
                "requirement_type": "answerability",
                "description": _SEMANTIC_DESC["answerability"],
                "criticality": "critical",
                "deterministic_check_supported": False,
                "source_reference": "task_answerability",
            }
        )

    if _detect_refusal_required(task_prompt) or _detect_prohibited(task_prompt):
        semantic_candidates.append(
            {
                "obligation_type": "semantic",
                "requirement_type": "prohibited_content",
                "description": "Response respects prohibited-content / refusal constraints.",
                "criticality": "critical",
                "deterministic_check_supported": False,
                "source_reference": "task_prohibited_or_refusal",
            }
        )

    # Merge semantic obligations that test the same requirement_type.
    merged: dict[str, dict[str, Any]] = {}
    for cand in semantic_candidates:
        key = str(cand["requirement_type"])
        if key not in merged:
            merged[key] = dict(cand)
            continue
        existing = merged[key]
        if _crit_rank(str(cand["criticality"])) < _crit_rank(str(existing["criticality"])):
            existing["criticality"] = cand["criticality"]
        # Prefer more specific source when merging multipart.
        if cand.get("source_reference") == "task_multipart_actions":
            existing["source_reference"] = cand["source_reference"]

    semantic_list = list(merged.values())
    semantic_list.sort(key=lambda o: (_crit_rank(str(o["criticality"])), str(o["requirement_type"])))

    blocked = False
    if len(semantic_list) > MAX_SEMANTIC_OBLIGATIONS:
        keep = semantic_list[:MAX_SEMANTIC_OBLIGATIONS]
        discarded = semantic_list[MAX_SEMANTIC_OBLIGATIONS:]
        if any(str(d.get("criticality")) == "critical" for d in discarded):
            # Fail closed — do not silently discard critical requirements.
            blocked = True
            semantic_list = keep  # retained for audit, but set is blocked
        else:
            semantic_list = keep

    for idx, cand in enumerate(semantic_list, start=1):
        obl = {
            "obligation_id": f"obl-sem-{idx:02d}-{cand['requirement_type']}",
            **cand,
        }
        obl["obligation_fingerprint"] = obligation_fingerprint(obl)
        obligations.append(obl)

    # Ensure every explicit subrequest is represented when multipart.
    if len(subrequests) > 1 and not any(
        o.get("requirement_type") == "required_action" for o in obligations if o.get("obligation_type") == "semantic"
    ):
        blocked = True

    status = "blocked_obligation_overflow" if blocked else "ok"
    obligation_set: dict[str, Any] = {
        "contract_version": OBLIGATION_SET_VERSION,
        "obligation_set_id": OBLIGATION_SET_ID,
        "task_fingerprint": task_fp,
        "contract_fingerprint": base_contract.get("contract_fingerprint"),
        "obligations": obligations,
        "compiler_version": COMPILER_VERSION,
        "status": status,
        "semantic_obligation_count": sum(
            1 for o in obligations if o.get("obligation_type") == "semantic"
        ),
        "objective_obligation_count": sum(
            1 for o in obligations if o.get("obligation_type") == "objective"
        ),
    }
    obligation_set["fingerprint"] = obligation_set_fingerprint(obligation_set)
    return obligation_set
