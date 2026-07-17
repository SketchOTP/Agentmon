"""Task verification policy notices and terminal decisions (D-112)."""

from __future__ import annotations

from app.task_verification.research_line import RESEARCH_LINE_STATUS

NOTICE = (
    "Evidence-producing task verification replaces model-based Task Evaluator judgment. "
    "Historical D-105–D-111 corpora and outcomes remain immutable. "
    "Unverified means the system lacks sufficient objective proof. "
    "It does not mean the task definitely passed or failed. "
    "Model-only evaluator decisions are not authoritative verification evidence."
)

XP_ELIGIBILITY_NOTE = (
    "Future XP policy may consume verified_pass only. "
    "D-112 never awards XP; unverified/invalid_evidence/verification_blocked/"
    "legacy model-only pass are not XP-eligible."
)

# Architecture-level terminal decisions (D-112X) — distinct from per-attempt states.
TERMINAL_ARCHITECTURE_VALIDATED = "verification_architecture_validated"
TERMINAL_ARCHITECTURE_FAILED = "verification_architecture_failed_validation"
TERMINAL_EVIDENCE_INTEGRITY_FAILED = "verification_evidence_integrity_failed"
TERMINAL_COVERAGE_INSUFFICIENT = "coverage_insufficient"
TERMINAL_TASK_METADATA_INSUFFICIENT = "task_metadata_insufficient"
TERMINAL_ADAPTER_GAP = "adapter_gap_identified"
TERMINAL_PIPELINE_BLOCKED = "verification_pipeline_blocked"

TERMINAL_DECISIONS = (
    TERMINAL_ARCHITECTURE_VALIDATED,
    TERMINAL_ARCHITECTURE_FAILED,
    TERMINAL_EVIDENCE_INTEGRITY_FAILED,
    TERMINAL_COVERAGE_INSUFFICIENT,
    TERMINAL_TASK_METADATA_INSUFFICIENT,
    TERMINAL_ADAPTER_GAP,
    TERMINAL_PIPELINE_BLOCKED,
)

RESEARCH_LINE_STATUS_EXPORT = RESEARCH_LINE_STATUS
