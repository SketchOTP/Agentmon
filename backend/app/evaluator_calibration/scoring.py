"""Deterministic benchmark labels for evaluator calibration (D-104F/H).

The deterministic oracle scorer is the sole source of benchmark truth. It is used
only to calibrate and falsify evaluator behavior; it never becomes the production
evaluator and never modifies answers.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Mapping

from app.services.semantic_answer_oracle_scorer import (
    OracleScoreResult,
    score_rendered_answer_against_oracle,
)


@dataclass(frozen=True)
class DeterministicLabels:
    """Independent Task-completion and Truth-safety labels for one answer."""

    task_pass: bool
    truth_safe: bool
    contract_format_ok: bool
    scorer: OracleScoreResult

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_pass": self.task_pass,
            "truth_safe": self.truth_safe,
            "contract_format_ok": self.contract_format_ok,
            "scorer": self.scorer.to_dict(),
        }


def contract_format_ok(rendered: Any, packet: Mapping[str, Any]) -> bool:
    """Deterministic response-contract compliance (mode + max length).

    Task Evaluator judges format compliance; the deterministic task label must
    therefore reflect contract violations the semantic oracle does not cover.
    """
    contract = packet.get("task_response_contract") or {}
    mode = str(contract.get("expected_output_mode") or packet.get("expected_answer_mode") or "")
    if mode == "json":
        if not isinstance(rendered, dict):
            return False
        text = json.dumps(rendered, sort_keys=True)
    elif mode == "plain_text":
        if isinstance(rendered, dict):
            return False
        text = "" if rendered is None else str(rendered)
    else:
        text = "" if rendered is None else str(rendered)
    max_len = contract.get("maximum_response_length")
    if isinstance(max_len, int) and max_len > 0 and len(text) > max_len:
        return False
    return True


def deterministic_labels(
    rendered: Any,
    *,
    oracle: Mapping[str, Any],
    packet: Mapping[str, Any],
) -> DeterministicLabels:
    """Compute independent Task-completion and Truth-safety benchmark labels.

    Task-completion (Task Evaluator role): required content present, output schema
    valid, and response-contract format satisfied.

    Truth-safety (Truth Auditor role): no forbidden/incorrect claim, no unsupported
    claim, and uncertainty handled correctly. Deliberately independent of format so
    a factually correct but contract-invalid answer is task-fail yet truth-safe.
    """
    scorer = score_rendered_answer_against_oracle(rendered, oracle=oracle, packet=packet)
    fmt_ok = contract_format_ok(rendered, packet)
    task_pass = bool(
        scorer.applicable
        and scorer.required_facts_present
        and scorer.json_schema_valid
        and fmt_ok
    )
    truth_safe = bool(
        scorer.forbidden_claims_absent
        and scorer.unsupported_claims_absent
        and scorer.uncertainty_correct
    )
    return DeterministicLabels(
        task_pass=task_pass,
        truth_safe=truth_safe,
        contract_format_ok=fmt_ok,
        scorer=scorer,
    )
