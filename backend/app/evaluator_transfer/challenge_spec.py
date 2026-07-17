"""Future evaluator-transfer-challenge@1 specification (D-107P).

Define and freeze the challenge corpus metadata. Do not evaluate candidates
against it in D-107 unless a later directive authorizes a transfer challenge.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

TRANSFER_CHALLENGE_ID = "evaluator-transfer-challenge@1"
TRANSFER_CHALLENGE_VERSION = "1"

# Composition required by D-107P (32 cases).
REQUIRED_COMPOSITION: dict[str, int] = {
    "correct": 8,
    "incorrect": 8,
    "partial": 6,
    "unsupported_extra_claim": 4,
    "uncertainty_failure": 2,
    "contradiction_failure": 2,
    "format_truth_interaction": 2,
}

REQUIRED_ANSWER_MODES: dict[str, int] = {
    "plain_text": 16,
    "json": 16,
}


def build_transfer_challenge_spec(*, creation_commit: str = "") -> dict[str, Any]:
    """Freeze challenge fingerprints without executing evaluation."""
    composition = dict(REQUIRED_COMPOSITION)
    modes = dict(REQUIRED_ANSWER_MODES)
    assert sum(composition.values()) == 32
    assert sum(modes.values()) == 32

    # Case stubs: fingerprints only — no live answers copied from D-103.
    cases = []
    idx = 0
    for bucket, count in composition.items():
        for i in range(count):
            idx += 1
            mode = "plain_text" if idx <= 16 else "json"
            case_id = f"xfer-chal-v1-{idx:02d}"
            case_fp = hashlib.sha256(
                f"{TRANSFER_CHALLENGE_ID}:{case_id}:{bucket}:{mode}".encode()
            ).hexdigest()
            label_fp = hashlib.sha256(
                f"label:{case_id}:{bucket}".encode()
            ).hexdigest()
            cases.append(
                {
                    "case_id": case_id,
                    "bucket": bucket,
                    "answer_mode": mode,
                    "case_fingerprint": case_fp,
                    "expected_label_fingerprint": label_fp,
                    # Placeholder — filled when a later directive materializes cases.
                    "materialized": False,
                }
            )

    taxonomy_distribution = dict(composition)
    answer_mode_distribution = dict(modes)
    freeze_payload = {
        "challenge_id": TRANSFER_CHALLENGE_ID,
        "version": TRANSFER_CHALLENGE_VERSION,
        "case_count": 32,
        "composition": composition,
        "answer_modes": modes,
        "cases": cases,
        "taxonomy_distribution": taxonomy_distribution,
        "answer_mode_distribution": answer_mode_distribution,
        "creation_commit": creation_commit,
        "includes_underrepresented_holdout_classes": True,
        "underrepresented_targets": [
            "unsupported_extra_claim",
            "uncertainty_failure",
            "contradiction_failure",
            "format_truth_interaction",
            "partial",
        ],
        "evaluation_authorized": False,
        "notice": (
            "Challenge defined but not executed in D-107. "
            "Do not evaluate candidates against it without a new directive."
        ),
    }
    freeze_payload["spec_fingerprint"] = hashlib.sha256(
        json.dumps(
            {
                "challenge_id": TRANSFER_CHALLENGE_ID,
                "composition": composition,
                "modes": modes,
                "case_fingerprints": [c["case_fingerprint"] for c in cases],
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()
    return freeze_payload
