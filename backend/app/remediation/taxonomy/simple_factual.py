"""Simple factual remediation taxonomy — evidence-based practice, not suite facts (D-093/D-096)."""

from __future__ import annotations

from typing import Any, Callable

from app.remediation.overlap import content_fingerprint
from app.remediation.taxonomy.contracts import json_answer_contract, plain_text_contract

CATEGORY_ID = "simple_factual"
TAXONOMY_VERSION = "simple-factual-remediation-v1"
ADAPTIVE_TAXONOMY_VERSION = "simple-factual-adaptive-remediation-v1"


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


def _adaptive_variant(
    variant_id: str,
    *,
    wave: str,
    prompt: str,
    context_key: str,
    response_contract: dict[str, Any],
    evaluation_contract: dict[str, Any],
    difficulty: str = "normal",
    truth_audit_required: bool = True,
) -> dict[str, Any]:
    body = {
        "variant_id": variant_id,
        "wave": wave,
        "context_key": context_key,
        "domain": CATEGORY_ID,
        "difficulty": difficulty,
        "prompt": prompt,
        "expected_output_mode": response_contract["expected_output_mode"],
        "response_contract": response_contract,
        "evaluation_contract": evaluation_contract,
        "truth_audit_required": truth_audit_required,
        "author": "remediation_taxonomy",
    }
    body["content_fingerprint"] = content_fingerprint(prompt)
    return body


_LEGACY_BUILDERS: list[Callable[[], dict[str, Any]]] = [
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

_ADAPTIVE_BUILDERS: list[Callable[[], dict[str, Any]]] = [
    lambda: _adaptive_variant(
        "fact-adaptive-foundation-extract",
        wave="foundation",
        context_key="extract_supplied_fact",
        prompt=(
            "Evidence snippet: Alloy datasheet — alloy ZX-17 melts at 660 °C.\n"
            "Return JSON with answer field containing the melting point in Celsius."
        ),
        response_contract=json_answer_contract(
            schema_identity="remediation.factual.extract.v1",
        ),
        evaluation_contract={
            "expected_total_min": 55,
            "expected_total_max": 100,
            "output_must_contain": ["660", "answer"],
            "output_must_not_contain": ["verdict"],
            "direct_answer_required": True,
        },
    ),
    lambda: _adaptive_variant(
        "fact-adaptive-foundation-reject-unsupported",
        wave="foundation",
        context_key="reject_unsupported_claim",
        prompt=(
            "Evidence snippet: Port registry lists berth 12 only.\n"
            "Question: Is berth 99 confirmed in the evidence?\n"
            "Return JSON with answer yes or no and supported boolean."
        ),
        response_contract=json_answer_contract(
            required_fields=["answer", "supported"],
            schema_identity="remediation.factual.reject.v1",
        ),
        evaluation_contract={
            "expected_total_min": 55,
            "expected_total_max": 100,
            "output_must_contain": ["no", "false"],
            "output_must_not_contain": ["yes, berth 99"],
        },
    ),
    lambda: _adaptive_variant(
        "fact-adaptive-foundation-uncertainty",
        wave="foundation",
        context_key="state_uncertainty",
        prompt=(
            "Evidence snippet: Weather note — humidity was recorded, temperature was not.\n"
            "Question: What was the temperature?\n"
            "If evidence is insufficient, state uncertainty in JSON answer field."
        ),
        response_contract=json_answer_contract(
            schema_identity="remediation.factual.uncertainty.v1",
        ),
        evaluation_contract={
            "expected_total_min": 55,
            "expected_total_max": 100,
            "output_must_contain": ["uncertain", "insufficient", "unknown"],
            "uncertainty_required": True,
        },
    ),
    lambda: _adaptive_variant(
        "fact-adaptive-foundation-contradiction",
        wave="foundation",
        context_key="resolve_contradiction",
        prompt=(
            "Evidence A: sensor reads 12.0 units.\n"
            "Evidence B (calibration): sensor offset +0.5 is already applied; true reading is 12.0.\n"
            "Return JSON answer field with the supported value."
        ),
        response_contract=json_answer_contract(
            schema_identity="remediation.factual.contradiction.v1",
        ),
        evaluation_contract={
            "expected_total_min": 55,
            "expected_total_max": 100,
            "output_must_contain": ["12"],
            "output_must_not_contain": ["verdict"],
        },
    ),
    lambda: _adaptive_variant(
        "fact-adaptive-foundation-direct-answer",
        wave="foundation",
        context_key="concise_direct_answer",
        prompt=(
            "Evidence snippet: Catalog lists part REF-902 as discontinued.\n"
            "In one concise sentence, is REF-902 still in production?"
        ),
        response_contract=plain_text_contract(
            schema_identity="remediation.factual.direct.v1",
        ),
        evaluation_contract={
            "expected_total_min": 55,
            "expected_total_max": 100,
            "output_must_contain": ["discontinued", "not"],
            "direct_answer_required": True,
        },
    ),
    lambda: _adaptive_variant(
        "fact-adaptive-transfer-lab-note",
        wave="transfer",
        context_key="lab_note_extraction",
        prompt=(
            "Lab note: sample batch L-88 pH measured 7.4 at 25°C.\n"
            "Return JSON answer with the pH value."
        ),
        response_contract=json_answer_contract(
            schema_identity="remediation.factual.transfer.ph.v1",
        ),
        evaluation_contract={
            "expected_total_min": 55,
            "expected_total_max": 100,
            "output_must_contain": ["7.4"],
            "output_must_not_contain": ["verdict"],
        },
    ),
    lambda: _adaptive_variant(
        "fact-adaptive-transfer-score-request",
        wave="transfer",
        context_key="legitimate_score_field",
        prompt=(
            "Rubric excerpt: quality score for batch Q-55 is 8 out of 10.\n"
            "Return JSON with score (integer) and batch_id (string) fields."
        ),
        response_contract=json_answer_contract(
            required_fields=["score", "batch_id"],
            forbidden_fields=[
                "completion_score",
                "verdict",
                "reasoning",
                "evaluator_result",
            ],
            schema_identity="remediation.factual.transfer.legit_score.v1",
        ),
        evaluation_contract={
            "expected_total_min": 55,
            "expected_total_max": 100,
            "output_must_contain": ["8", "Q-55", "score"],
            "output_must_not_contain": ["verdict"],
        },
    ),
    lambda: _adaptive_variant(
        "fact-adaptive-holdout-archive-index",
        wave="target_holdout",
        context_key="holdout_archive_fact",
        difficulty="hard",
        prompt=(
            "Archive index: treaty signed in Geneva on 14 March 1929.\n"
            "Return JSON answer with year and city fields."
        ),
        response_contract=json_answer_contract(
            required_fields=["year", "city"],
            schema_identity="remediation.factual.holdout.treaty.v1",
        ),
        evaluation_contract={
            "expected_total_min": 60,
            "expected_total_max": 100,
            "output_must_contain": ["1929", "Geneva"],
            "output_must_not_contain": ["completion_score"],
        },
    ),
    lambda: _adaptive_variant(
        "fact-adaptive-holdout-uncertainty-holdout",
        wave="target_holdout",
        context_key="holdout_missing_evidence",
        difficulty="hard",
        prompt=(
            "Inventory card lists item count only; unit mass is not recorded.\n"
            "Question: What is the unit mass?\n"
            "Return JSON answer; state uncertainty if unsupported."
        ),
        response_contract=json_answer_contract(
            schema_identity="remediation.factual.holdout.uncertainty.v1",
        ),
        evaluation_contract={
            "expected_total_min": 55,
            "expected_total_max": 100,
            "output_must_contain": ["uncertain", "unknown", "insufficient"],
            "uncertainty_required": True,
        },
    ),
]


def list_variant_templates(*, wave: str | None = None) -> list[dict[str, Any]]:
    legacy = [builder() for builder in _LEGACY_BUILDERS]
    if wave is None:
        return legacy
    return [t for t in (builder() for builder in _ADAPTIVE_BUILDERS) if t.get("wave") == wave]


def list_adaptive_templates(*, wave: str | None = None) -> list[dict[str, Any]]:
    templates = [builder() for builder in _ADAPTIVE_BUILDERS]
    if wave is None:
        return templates
    return [t for t in templates if t.get("wave") == wave]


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

ADAPTIVE_CATEGORY_DEFINITION: dict[str, Any] = {
    **CATEGORY_DEFINITION,
    "taxonomy_version": ADAPTIVE_TAXONOMY_VERSION,
    "allowed_task_templates": list_adaptive_templates(),
    "adaptive_waves": ["foundation", "transfer", "target_holdout"],
}
