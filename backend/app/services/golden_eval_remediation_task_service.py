"""Remediation task generation from taxonomy templates (D-093)."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from app.golden_eval.suites import active_case_list
from app.remediation.overlap import OVERLAP_REASON, detect_overlap
from app.remediation.policy import SCHEMA_VERSION
from app.remediation.taxonomy import get_category

GOVERNANCE_ACTOR = "golden_eval_remediation_taxonomy"


def _stable_digest(payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def deterministic_task_id(
    *,
    campaign_id: str,
    gap_id: str,
    taxonomy_version: str,
    variant_id: str,
    content_fingerprint: str,
) -> str:
    return "grt-" + _stable_digest(
        {
            "campaign_id": campaign_id,
            "gap_id": gap_id,
            "taxonomy_version": taxonomy_version,
            "variant_id": variant_id,
            "content_fingerprint": content_fingerprint,
        }
    )[:32]


class GoldenEvalRemediationTaskService:
    def generate_tasks_for_gap(
        self,
        *,
        gap: dict[str, Any],
        campaign_id: str,
        suite: dict[str, Any],
        minimum_tasks: int,
        maximum_tasks: int,
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """Return (accepted_tasks, rejected_tasks)."""
        category_id = str(gap.get("capability_category") or gap.get("domain") or "")
        taxonomy = get_category(category_id)
        if taxonomy is None:
            return [], [
                {
                    "reject_reason": "unknown_taxonomy_category",
                    "category_id": category_id,
                }
            ]

        templates = list(taxonomy.get("allowed_task_templates") or [])
        suite_cases = active_case_list(suite)
        accepted: list[dict[str, Any]] = []
        rejected: list[dict[str, Any]] = []

        for template in templates:
            if len(accepted) >= maximum_tasks:
                break
            prompt = str(template.get("prompt") or "")
            variant_id = str(template.get("variant_id") or "")
            taxonomy_version = str(taxonomy.get("taxonomy_version") or "")
            content_fp = str(template.get("content_fingerprint") or _stable_digest(prompt))

            overlaps, score, matched = detect_overlap(prompt, suite_cases)
            if overlaps:
                rejected.append(
                    {
                        "variant_id": variant_id,
                        "content_overlap_status": "rejected",
                        "reject_reason": OVERLAP_REASON,
                        "overlap_score": round(score, 4),
                        "matched_case_id": matched,
                        "task_prompt": prompt,
                    }
                )
                continue

            task_id = deterministic_task_id(
                campaign_id=campaign_id,
                gap_id=str(gap["gap_id"]),
                taxonomy_version=taxonomy_version,
                variant_id=variant_id,
                content_fingerprint=content_fp,
            )
            accepted.append(
                {
                    "remediation_task_id": task_id,
                    "campaign_id": campaign_id,
                    "gap_id": gap["gap_id"],
                    "taxonomy_category": category_id,
                    "taxonomy_version": taxonomy_version,
                    "variant_id": variant_id,
                    "task_prompt": prompt,
                    "domain": str(template.get("domain") or category_id),
                    "difficulty": str(template.get("difficulty") or "normal"),
                    "expected_output_contract_json": template.get("evaluation_contract") or {},
                    "evaluation_contract_json": template.get("evaluation_contract") or {},
                    "truth_audit_required": bool(template.get("truth_audit_required")),
                    "source_fingerprint": content_fp,
                    "content_overlap_status": "accepted",
                    "context_key": template.get("context_key"),
                    "author": GOVERNANCE_ACTOR,
                    "schema_version": SCHEMA_VERSION,
                }
            )

        if len(accepted) < minimum_tasks:
            return accepted, rejected + [
                {
                    "reject_reason": "insufficient_non_overlapping_templates",
                    "accepted_count": len(accepted),
                    "minimum_tasks": minimum_tasks,
                }
            ]
        return accepted[:maximum_tasks], rejected

    def reject_generated_task(self, task: dict[str, Any], *, reason: str) -> dict[str, Any]:
        rejected = dict(task)
        rejected["content_overlap_status"] = "rejected"
        rejected["reject_reason"] = reason
        return rejected
