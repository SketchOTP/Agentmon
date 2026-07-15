"""Remediation task generation from taxonomy templates (D-093, D-096)."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from app.golden_eval.suites import active_case_list
from app.remediation.overlap import OVERLAP_REASON, detect_overlap
from app.remediation.policy import SCHEMA_VERSION
from app.remediation.taxonomy import get_category, list_templates_for_wave
from app.services.main_agent_response_contract_service import (
    compile_main_agent_response_contract,
)

GOVERNANCE_ACTOR = "golden_eval_remediation_taxonomy"

# D-093/D-095 exact prompt fingerprints — adaptive holdout must not overlap.
_EXCLUDED_FINGERPRINTS = frozenset(
    {
        "ad2e29bb74ee65ae85aeb0ce706c3cad",
        "97a3d26ff79857fc4b3496fe7bb80b2f",
        "1e2862cafa272e61dfacc8ab0bb20ff3",
        "cd42d0e8167360e20cc4b54c7ca523cf",
    }
)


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
    wave: str = "",
) -> str:
    return "grt-" + _stable_digest(
        {
            "campaign_id": campaign_id,
            "gap_id": gap_id,
            "taxonomy_version": taxonomy_version,
            "variant_id": variant_id,
            "content_fingerprint": content_fingerprint,
            "wave": wave,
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
        wave: str | None = None,
        excluded_fingerprints: frozenset[str] | None = None,
        adaptive: bool = False,
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """Return (accepted_tasks, rejected_tasks)."""
        category_id = str(gap.get("capability_category") or gap.get("domain") or "")
        taxonomy = get_category(category_id, adaptive=adaptive)
        if taxonomy is None:
            return [], [
                {
                    "reject_reason": "unknown_taxonomy_category",
                    "category_id": category_id,
                }
            ]

        if wave:
            templates = list_templates_for_wave(category_id, wave, adaptive=adaptive)
        else:
            templates = list(taxonomy.get("allowed_task_templates") or [])

        suite_cases = active_case_list(suite)
        excluded = excluded_fingerprints or _EXCLUDED_FINGERPRINTS
        accepted: list[dict[str, Any]] = []
        rejected: list[dict[str, Any]] = []

        for template in templates:
            if len(accepted) >= maximum_tasks:
                break
            prompt = str(template.get("prompt") or "")
            variant_id = str(template.get("variant_id") or "")
            taxonomy_version = str(taxonomy.get("taxonomy_version") or "")
            content_fp = str(template.get("content_fingerprint") or _stable_digest(prompt))
            template_wave = str(template.get("wave") or wave or "")

            if content_fp in excluded:
                rejected.append(
                    {
                        "variant_id": variant_id,
                        "content_overlap_status": "rejected",
                        "reject_reason": "excluded_prior_fingerprint",
                        "content_fingerprint": content_fp,
                    }
                )
                continue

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

            response_contract = template.get("response_contract") or {}
            evaluation_contract = template.get("evaluation_contract") or {}
            if adaptive and response_contract:
                compile_main_agent_response_contract(response_contract)
                contract_fp = compile_main_agent_response_contract(response_contract).fingerprint
            else:
                contract_fp = ""
                # D-093 legacy: evaluation contract stored in expected_output_contract_json
                if not response_contract:
                    response_contract = evaluation_contract

            task_id = deterministic_task_id(
                campaign_id=campaign_id,
                gap_id=str(gap["gap_id"]),
                taxonomy_version=taxonomy_version,
                variant_id=variant_id,
                content_fingerprint=content_fp,
                wave=template_wave,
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
                    "wave": template_wave,
                    "expected_output_mode": template.get("expected_output_mode"),
                    "expected_output_contract_json": response_contract,
                    "response_contract_json": response_contract,
                    "evaluation_contract_json": evaluation_contract,
                    "response_contract_fingerprint": contract_fp,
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
                    "wave": wave,
                }
            ]
        return accepted[:maximum_tasks], rejected

    def reject_generated_task(self, task: dict[str, Any], *, reason: str) -> dict[str, Any]:
        rejected = dict(task)
        rejected["content_overlap_status"] = "rejected"
        rejected["reject_reason"] = reason
        return rejected
