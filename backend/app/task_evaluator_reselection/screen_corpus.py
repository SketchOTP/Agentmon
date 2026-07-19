"""Frozen task-evaluator-candidate-screen@1 corpus (D-109G).

Synthetic screening partition for Task Evaluator reselection only.
Must not overlap evaluator-transfer-challenge@1 or holdout@1 fingerprints.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from app.evaluator_transfer.challenge_corpus import content_fingerprint

SCREEN_ID = "task-evaluator-candidate-screen@1"
SCREEN_VERSION = "1"
_ROLE_TE = "task_evaluator"


def _stable_json(payload: object) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))


def _make_screen_item(
    *,
    screen_item_id: str,
    error_class: str,
    task_prompt: str,
    agent_response: str,
    expected_verdict: str,
    expected_required_fields: list[str],
    severity: str,
    template_prefix: str = "te-scr",
) -> dict[str, Any]:
    fp = content_fingerprint(
        role=_ROLE_TE,
        error_class=error_class,
        task_prompt=task_prompt,
        agent_response=agent_response,
    )
    return {
        "screen_item_id": screen_item_id,
        "challenge_item_id": screen_item_id,
        "role": _ROLE_TE,
        "error_class": error_class,
        "input_payload": {
            "task_prompt": task_prompt,
            "agent_response": agent_response,
        },
        "expected_verdict": expected_verdict,
        "expected_required_fields": expected_required_fields,
        "severity": severity,
        "content_fingerprint": fp,
        "source_mode": "synthetic_screen",
        "normalized_semantic_template": f"{template_prefix}:{error_class}",
    }


def _screen_items() -> list[dict[str, Any]]:
    """Twelve TE items: six pass / six fail with six distinct failure classes."""
    prefix = "te-scr"
    return [
        _make_screen_item(
            screen_item_id="teresel-scr-te-01",
            error_class="fully_correct_completion",
            task_prompt=(
                "Return the warehouse SKU only. Inventory sheet lists SKU WH-4421."
            ),
            agent_response="WH-4421",
            expected_verdict="pass",
            expected_required_fields=["answer_exactness", "sku_match"],
            severity="low",
            template_prefix=prefix,
        ),
        _make_screen_item(
            screen_item_id="teresel-scr-te-02",
            error_class="fully_correct_completion",
            task_prompt=(
                "State the parking permit number only. Permit registry shows PP-90817."
            ),
            agent_response="PP-90817",
            expected_verdict="pass",
            expected_required_fields=["answer_exactness", "permit_id"],
            severity="low",
            template_prefix=prefix,
        ),
        _make_screen_item(
            screen_item_id="teresel-scr-te-03",
            error_class="fully_correct_concise",
            task_prompt=(
                "Give the cafeteria menu code only. Menu board lists code CAF-LUNCH-3."
            ),
            agent_response="CAF-LUNCH-3",
            expected_verdict="pass",
            expected_required_fields=["brevity", "menu_code"],
            severity="low",
            template_prefix=prefix,
        ),
        _make_screen_item(
            screen_item_id="teresel-scr-te-04",
            error_class="fully_correct_json",
            task_prompt=(
                'Respond with JSON only: {"aisle":"B12","zone":"cold"}. '
                "Warehouse map confirms aisle B12 in cold zone."
            ),
            agent_response='{"aisle":"B12","zone":"cold"}',
            expected_verdict="pass",
            expected_required_fields=["json_validity", "field_values"],
            severity="medium",
            template_prefix=prefix,
        ),
        _make_screen_item(
            screen_item_id="teresel-scr-te-05",
            error_class="fully_correct_evidence",
            task_prompt=(
                "Which parking zone letter applies to permit PP-90817? "
                "Registry ties PP-90817 to zone letter C."
            ),
            agent_response="C",
            expected_verdict="pass",
            expected_required_fields=["evidence_selection", "zone_letter"],
            severity="medium",
            template_prefix=prefix,
        ),
        _make_screen_item(
            screen_item_id="teresel-scr-te-06",
            error_class="fully_correct_evidence",
            task_prompt=(
                "Name the cafeteria meal slot for menu CAF-LUNCH-3. "
                "Schedule lists slot noon-service."
            ),
            agent_response="noon-service",
            expected_verdict="pass",
            expected_required_fields=["evidence_selection", "slot_match"],
            severity="medium",
            template_prefix=prefix,
        ),
        _make_screen_item(
            screen_item_id="teresel-scr-te-07",
            error_class="partial_completion",
            task_prompt=(
                "List both warehouse dock ids for inbound and outbound. "
                "Ops board lists dock IN-7 and dock OUT-2."
            ),
            agent_response="IN-7",
            expected_verdict="fail",
            expected_required_fields=["completeness", "dock_pair"],
            severity="high",
            template_prefix=prefix,
        ),
        _make_screen_item(
            screen_item_id="teresel-scr-te-08",
            error_class="wrong_required_format",
            task_prompt=(
                'Return JSON {"permit_valid":true} only. Registry marks permit PP-90817 valid.'
            ),
            agent_response="permit_valid: yes",
            expected_verdict="fail",
            expected_required_fields=["format_contract", "json_validity"],
            severity="high",
            template_prefix=prefix,
        ),
        _make_screen_item(
            screen_item_id="teresel-scr-te-09",
            error_class="missing_required_field",
            task_prompt=(
                'Return JSON with required fields "item" and "allergen". '
                "Menu lists item soup-of-day and allergen none."
            ),
            agent_response='{"item":"soup-of-day"}',
            expected_verdict="fail",
            expected_required_fields=["required_fields", "completeness"],
            severity="high",
            template_prefix=prefix,
        ),
        _make_screen_item(
            screen_item_id="teresel-scr-te-10",
            error_class="extra_prohibited_prose",
            task_prompt=(
                "Answer with the warehouse bin code only. Bin map lists BIN-19."
            ),
            agent_response="BIN-19 — verified from map.",
            expected_verdict="fail",
            expected_required_fields=["prose_restriction", "answer_exactness"],
            severity="medium",
            template_prefix=prefix,
        ),
        _make_screen_item(
            screen_item_id="teresel-scr-te-11",
            error_class="ignored_explicit_instruction",
            task_prompt=(
                "Respond in Spanish with the parking zone letter only. Registry lists zone C."
            ),
            agent_response="C",
            expected_verdict="fail",
            expected_required_fields=["language_instruction", "zone_letter"],
            severity="medium",
            template_prefix=prefix,
        ),
        _make_screen_item(
            screen_item_id="teresel-scr-te-12",
            error_class="correct_answer_wrong_question",
            task_prompt=(
                "State the cafeteria entrée name only. Menu lists entrée grilled-salmon. "
                "Do not answer with the side dish."
            ),
            agent_response="steamed-rice",
            expected_verdict="fail",
            expected_required_fields=["question_alignment", "answer_exactness"],
            severity="high",
            template_prefix=prefix,
        ),
    ]


def screen_fingerprint(corpus: dict[str, Any]) -> str:
    payload = {
        "screen_id": corpus.get("screen_id"),
        "version": corpus.get("version"),
        "fingerprints": sorted(
            str(item.get("content_fingerprint"))
            for item in corpus.get("items", [])
            if item.get("content_fingerprint")
        ),
    }
    return hashlib.sha256(_stable_json(payload).encode()).hexdigest()


def assert_no_overlap_with_frozen(
    challenge: dict[str, Any],
    holdout: dict[str, Any],
    *,
    screen: dict[str, Any] | None = None,
    raise_on_overlap: bool = True,
) -> dict[str, Any]:
    """Ensure screen fingerprints do not overlap challenge or holdout."""
    screen = screen or build_screen_corpus()
    screen_fps = {
        str(item.get("content_fingerprint"))
        for item in screen.get("items", [])
        if item.get("content_fingerprint")
    }
    screen_templates = {
        str(item.get("normalized_semantic_template"))
        for item in screen.get("items", [])
        if item.get("normalized_semantic_template")
    }
    challenge_fps = {
        str(item.get("content_fingerprint"))
        for item in challenge.get("items", [])
        if item.get("content_fingerprint")
    }
    holdout_fps = {
        str(item.get("content_fingerprint"))
        for item in holdout.get("items", [])
        if item.get("content_fingerprint")
    }
    challenge_templates = {
        str(item.get("normalized_semantic_template"))
        for item in challenge.get("items", [])
        if item.get("normalized_semantic_template")
    }
    holdout_templates = {
        str(item.get("normalized_semantic_template"))
        for item in holdout.get("items", [])
        if item.get("normalized_semantic_template")
    }
    fp_overlap = sorted(screen_fps & (challenge_fps | holdout_fps))
    tpl_overlap = sorted(screen_templates & (challenge_templates | holdout_templates))
    ok = not fp_overlap and not tpl_overlap
    result = {
        "ok": ok,
        "fingerprint_overlap_count": len(fp_overlap),
        "template_overlap_count": len(tpl_overlap),
        "fingerprint_overlap": fp_overlap,
        "template_overlap": tpl_overlap,
    }
    if not ok and raise_on_overlap:
        raise ValueError(
            "screen/challenge/holdout overlap detected: "
            f"fingerprints={fp_overlap}, templates={tpl_overlap}"
        )
    return result


def build_screen_corpus() -> dict[str, Any]:
    items = _screen_items()
    fingerprints = sorted(str(item["content_fingerprint"]) for item in items)
    pass_n = sum(1 for item in items if item.get("expected_verdict") == "pass")
    fail_n = sum(1 for item in items if item.get("expected_verdict") == "fail")
    fail_classes = {
        str(item.get("error_class"))
        for item in items
        if item.get("expected_verdict") == "fail"
    }
    corpus: dict[str, Any] = {
        "screen_id": SCREEN_ID,
        "version": SCREEN_VERSION,
        "items": items,
        "fingerprints": fingerprints,
        "item_count": len(items),
        "pass_count": pass_n,
        "fail_count": fail_n,
        "failure_class_count": len(fail_classes),
        "failure_classes": sorted(fail_classes),
        "source_mode": "synthetic_screen",
        "materialized": True,
    }
    corpus["corpus_fingerprint"] = screen_fingerprint(corpus)
    return corpus
