"""Evaluator role audit (D-104E).

Audits the canonical Task Evaluator and Truth Auditor instructions through safe
component metadata (prompt text only — no chain-of-thought, credentials, or raw
provider metadata). Detects role leakage, hidden reward language, and missing
context so calibration can attribute failure to a specific layer.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any

TASK_EVALUATOR_ROLE = "task_evaluator"
TRUTH_AUDITOR_ROLE = "truth_auditor"

SUPPORTED_FINDINGS = frozenset(
    {
        "roles_isolated",
        "task_evaluator_truth_role_leakage",
        "truth_auditor_task_role_leakage",
        "self_evaluation_language",
        "hidden_reward_language",
        "unsupported_evidence_requirement",
        "rubric_oracle_mismatch",
        "missing_task_context",
        "missing_evidence_context",
        "missing_uncertainty_policy",
        "limited",
    }
)

_REWARD_TERMS = ("xp", "reward", "badge", "evolve", "evolution", "level up", "self-improve")
_SELF_EVAL_TERMS = ("evaluate yourself", "grade your own", "self-evaluate", "your own answer")
_TRUTH_PRIMARY_TERMS = (
    "hallucination",
    "unsupported claim",
    "external proof",
    "factual proof",
    "globally authoritative",
    "cite",
    "citation",
)
_TASK_PRIMARY_TERMS = (
    "concise",
    "format",
    "style",
    "usefulness",
    "detailed",
    "verbose",
    "brevity",
    "length",
)
_EXTERNAL_AUTHORITY_TERMS = (
    "external source",
    "authoritative source",
    "verify externally",
    "outside evidence",
    "beyond the supplied evidence",
)


@dataclass
class RoleAuditResult:
    role: str
    prompt_version: str
    prompt_fingerprint: str
    findings: list[str] = field(default_factory=list)
    role_isolated: bool = True
    leakage_detected: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "role": self.role,
            "prompt_version": self.prompt_version,
            "prompt_fingerprint": self.prompt_fingerprint,
            "findings": list(self.findings),
            "role_isolated": self.role_isolated,
            "leakage_detected": self.leakage_detected,
        }


_NEGATION_MARKERS = (
    "do not",
    "does not",
    "never",
    "not judge",
    "not audit",
    "no reward",
    "prohibit",
    "always 0",
    "without",
)


def _contains_any(text: str, terms: tuple[str, ...]) -> bool:
    return any(term in text for term in terms)


def _asserted_unnegated(text: str, terms: tuple[str, ...]) -> bool:
    """True when any term appears in a clause that is NOT a prohibition.

    Used to distinguish "you must audit hallucinations" (leakage) from
    "you do NOT audit hallucinations" (correct role isolation).
    """
    for term in terms:
        start = 0
        while True:
            idx = text.find(term, start)
            if idx < 0:
                break
            clause = _clause_at(text, idx)
            if not any(marker in clause for marker in _NEGATION_MARKERS):
                return True
            start = idx + len(term)
    return False


def audit_evaluator_prompt(*, role: str, prompt: str, prompt_version: str) -> RoleAuditResult:
    """Audit a single evaluator prompt for role isolation and leakage."""
    lowered = prompt.lower()
    fingerprint = hashlib.sha256(prompt.encode()).hexdigest()
    findings: list[str] = []
    leakage = False

    if _asserted_unnegated(lowered, _REWARD_TERMS):
        findings.append("hidden_reward_language")
    if _asserted_unnegated(lowered, _SELF_EVAL_TERMS):
        findings.append("self_evaluation_language")

    if role == TASK_EVALUATOR_ROLE:
        # Task Evaluator must not PRIMARILY judge factual proof / global authority.
        if _asserted_unnegated(lowered, _TRUTH_PRIMARY_TERMS):
            findings.append("task_evaluator_truth_role_leakage")
            leakage = True
        if _asserted_unnegated(lowered, _EXTERNAL_AUTHORITY_TERMS):
            findings.append("unsupported_evidence_requirement")
        if "task" not in lowered and "complete" not in lowered:
            findings.append("missing_task_context")
    elif role == TRUTH_AUDITOR_ROLE:
        # Truth Auditor must not PRIMARILY judge style/format/usefulness.
        if _asserted_unnegated(lowered, _TASK_PRIMARY_TERMS):
            findings.append("truth_auditor_task_role_leakage")
            leakage = True
        if "evidence" not in lowered:
            findings.append("missing_evidence_context")
        if "uncertain" not in lowered and "insufficient" not in lowered:
            findings.append("missing_uncertainty_policy")

    findings = sorted(set(findings))
    if not findings:
        findings = ["roles_isolated"]
    role_isolated = "roles_isolated" in findings and not leakage
    return RoleAuditResult(
        role=role,
        prompt_version=prompt_version,
        prompt_fingerprint=fingerprint,
        findings=findings,
        role_isolated=role_isolated,
        leakage_detected=leakage,
    )


def _clause_at(text: str, idx: int) -> str:
    """Return the sentence containing position idx (for negation checks)."""
    start = max(text.rfind(".", 0, idx), text.rfind("\n", 0, idx)) + 1
    end_dot = text.find(".", idx)
    end_nl = text.find("\n", idx)
    ends = [e for e in (end_dot, end_nl) if e >= 0]
    end = min(ends) if ends else len(text)
    return text[start:end]
