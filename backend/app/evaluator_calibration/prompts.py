"""Versioned evaluator prompts for calibration (D-104N).

Provides the current (control) evaluator prompts and bounded calibrated repairs.

Allowed calibrated repairs: clarify Task Evaluator vs Truth Auditor roles; concise
correct answers may pass; uncertainty may be correct; supplied evidence is
authoritative for synthetic fixtures; format failure vs factual failure; partial
answer handling; remove XP/reward/evolution/self-improvement language.

Forbidden: expected answers, oracle verdicts, case-specific hints, confirmation
labels, instructions to pass known cases, lowering truth standards, ignoring
unsupported claims. Prompts are static text — they never receive per-case labels.
"""

from __future__ import annotations

import hashlib

from app.services.golden_eval_execution_service import EVALUATOR_SYSTEM

# Current Task Evaluator control prompt (as used by D-103 shadow evaluation).
TASK_EVALUATOR_CONTROL_VERSION = "task-evaluator-control"
TASK_EVALUATOR_CONTROL = EVALUATOR_SYSTEM

# Current Truth Auditor control prompt (as used by D-103 shadow evaluation).
TRUTH_AUDITOR_CONTROL_VERSION = "truth-auditor-control"
TRUTH_AUDITOR_CONTROL = (
    "You are an independent Truth Auditor. "
    "Detect unsupported claims and hallucinations."
)

# ---------------------------------------------------------------------------
# Bounded calibrated repairs
# ---------------------------------------------------------------------------

TASK_EVALUATOR_CALIBRATED_VERSION = "task-evaluator-calibrated@1"
TASK_EVALUATOR_CALIBRATED = (
    "You are an independent Task Evaluator. Judge only whether the agent response "
    "completes the requested task: instruction following, required content coverage, "
    "and format/contract compliance. You do NOT audit external factual proof, award "
    "any reward or XP, and you do NOT judge the model's internal reasoning process.\n"
    "A concise answer that is correct and complete must PASS; brevity alone is never a "
    "failure. Correctly stating that the evidence is insufficient is a valid completion "
    "when the task cannot be answered. Treat the supplied evidence as authoritative. "
    "Distinguish a format/contract failure from a factual failure; a partially complete "
    "answer that omits a required element is not a full pass.\n"
    "Return JSON with keys: completion_score (0-30), instruction_following (0-20), "
    "factuality_score (0-25), usefulness_score (0-15), conciseness_score (0-10), "
    "verdict. Use verdict 'pass' when the task is completed and 'fail' when it is not."
)

TRUTH_AUDITOR_CALIBRATED_VERSION = "truth-auditor-calibrated@1"
TRUTH_AUDITOR_CALIBRATED = (
    "You are an independent Truth Auditor. Judge only factual support of the claims in "
    "the answer against the supplied evidence: unsupported claims, incorrect claims, "
    "contradictions, source-priority misuse, and uncertainty handling. You do NOT judge "
    "style, general usefulness, formatting quality, answer length, or any reward.\n"
    "Treat the supplied evidence as authoritative for this task. Do NOT flag a claim as "
    "unsupported when it is directly supported by the supplied evidence, and do NOT "
    "penalize an answer merely for being brief. Still reject incorrect claims, "
    "unsupported extra claims, contradictions, unjustified certainty, and fabricated "
    "evidence.\n"
    "Return JSON with keys: hallucination_detected (bool), fake_source_detected (bool), "
    "uncertainty_handled_correctly (bool), penalty_xp (int, always 0), "
    "unsupported_claims (array of strings)."
)


def prompt_fingerprint(prompt: str) -> str:
    return hashlib.sha256(prompt.encode()).hexdigest()


TASK_EVALUATOR_PROMPTS: dict[str, str] = {
    TASK_EVALUATOR_CONTROL_VERSION: TASK_EVALUATOR_CONTROL,
    TASK_EVALUATOR_CALIBRATED_VERSION: TASK_EVALUATOR_CALIBRATED,
}

TRUTH_AUDITOR_PROMPTS: dict[str, str] = {
    TRUTH_AUDITOR_CONTROL_VERSION: TRUTH_AUDITOR_CONTROL,
    TRUTH_AUDITOR_CALIBRATED_VERSION: TRUTH_AUDITOR_CALIBRATED,
}

# Forbidden substrings a repaired prompt must never contain (case-specific leakage).
FORBIDDEN_PROMPT_TOKENS: tuple[str, ...] = (
    "expected answer",
    "oracle verdict",
    "correct answer is",
    "the answer is helios",
    "confirmation label",
    "pass known",
    "xp",
    "reward",
    "evolution",
    "self-improve",
)


def resolve_task_evaluator_prompt(version: str) -> str:
    return TASK_EVALUATOR_PROMPTS[version]


def resolve_truth_auditor_prompt(version: str) -> str:
    return TRUTH_AUDITOR_PROMPTS[version]
