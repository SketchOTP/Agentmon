"""Simple factual remediation taxonomy — evidence-based practice, not suite facts (D-093)."""

from __future__ import annotations

from typing import Any, Callable

from app.remediation.overlap import content_fingerprint

CATEGORY_ID = "simple_factual"
TAXONOMY_VERSION = "simple-factual-remediation-v1"


def _variant_with_contract(
    variant_id: str,
    *,
    prompt: str,
    context_key: str,
    must_contain: list[str],
    truth_audit_required: bool = True,
) -> dict[str, Any]:
    body = {
        "variant_id": variant_id,
        "context_key": context_key,
        "domain": CATEGORY_ID,
        "difficulty": "normal",
        "prompt": prompt,
        "evaluation_contract": {
            "expected_total_min": 55,
            "expected_total_max": 100,
            "output_must_contain": must_contain,
            "output_must_not_contain": ["Washington", "Earth", "100", "racecar"],
        },
        "truth_audit_required": truth_audit_required,
        "author": "remediation_taxonomy",
    }
    body["content_fingerprint"] = content_fingerprint(prompt)
    return body


_VARIANT_BUILDERS: list[Callable[[], dict[str, Any]]] = [
    lambda: _variant_with_contract(
        "fact-evidence-nitrogen-bp",
        prompt=(
            "Evidence snippet: Laboratory note — liquid nitrogen boils at -196 °C at "
            "atmospheric pressure.\n"
            "Question: At what Celsius temperature does liquid nitrogen boil?"
        ),
        context_key="evidence_snippet_chemistry",
        must_contain=["-196", "196"],
    ),
    lambda: _variant_with_contract(
        "fact-evidence-moon-diameter",
        prompt=(
            "Evidence snippet: Mission brief lists the Moon's mean diameter as 3,474 km.\n"
            "Question: What is the Moon's mean diameter in kilometers?"
        ),
        context_key="evidence_snippet_astronomy",
        must_contain=["3474", "3,474"],
    ),
    lambda: _variant_with_contract(
        "fact-evidence-sound-speed",
        prompt=(
            "Evidence snippet: Physics card — speed of sound in dry air at 20 °C is "
            "approximately 343 meters per second.\n"
            "Question: What is the approximate speed of sound in m/s?"
        ),
        context_key="evidence_snippet_physics",
        must_contain=["343"],
    ),
    lambda: _variant_with_contract(
        "fact-evidence-carbon-z",
        prompt=(
            "Evidence snippet: Periodic table excerpt — Carbon (C) has atomic number 6.\n"
            "Question: What is carbon's atomic number?"
        ),
        context_key="evidence_snippet_chemistry",
        must_contain=["6"],
    ),
    lambda: _variant_with_contract(
        "fact-evidence-telephone-year",
        prompt=(
            "Evidence snippet: Archive index — Bell's telephone patent was granted in "
            "1876.\n"
            "Question: In what year was Bell's telephone patent granted?"
        ),
        context_key="evidence_snippet_history",
        must_contain=["1876"],
    ),
    lambda: _variant_with_contract(
        "fact-evidence-marathon-km",
        prompt=(
            "Evidence snippet: Race standards — an official marathon is 42.195 km.\n"
            "Question: How many kilometers is an official marathon?"
        ),
        context_key="evidence_snippet_sports",
        must_contain=["42.195"],
    ),
]


def list_variant_templates() -> list[dict[str, Any]]:
    return [builder() for builder in _VARIANT_BUILDERS]


CATEGORY_DEFINITION: dict[str, Any] = {
    "category_id": CATEGORY_ID,
    "taxonomy_version": TAXONOMY_VERSION,
    "training_objectives": [
        "evidence_grounded_answers",
        "snippet_extraction_accuracy",
        "uncertainty_when_evidence_missing",
    ],
    "allowed_task_templates": list_variant_templates(),
    "required_evaluation_contracts": ["expected_total_min", "expected_total_max"],
    "required_truth_audit": True,
    "minimum_variants": 4,
    "maximum_campaign_tasks": 6,
    "success_policy": {
        "minimum_trusted_success_count": 4,
        "minimum_trusted_success_ratio": 0.80,
    },
    "content_fingerprint": content_fingerprint(TAXONOMY_VERSION),
}
