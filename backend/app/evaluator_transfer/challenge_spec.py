"""Future evaluator-transfer-challenge@1 specification (D-107P).

Define and freeze the challenge corpus metadata. Do not evaluate candidates
against it in D-107 unless a later directive authorizes a transfer challenge.
"""

from __future__ import annotations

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
    """Return materialized challenge corpus metadata (delegates to challenge_corpus)."""
    from app.evaluator_transfer.challenge_corpus import build_challenge_corpus

    corpus = build_challenge_corpus()
    spec = {
        "challenge_id": corpus["challenge_id"],
        "version": corpus["version"],
        "case_count": corpus["item_count"],
        "items": corpus["items"],
        "fingerprints": corpus["fingerprints"],
        "te": corpus["te"],
        "ta": corpus["ta"],
        "distribution_metrics": corpus["distribution_metrics"],
        "representativeness": corpus["representativeness"],
        "spec_fingerprint": corpus["corpus_fingerprint"],
        "corpus_fingerprint": corpus["corpus_fingerprint"],
        "creation_commit": creation_commit,
        "materialized": True,
        "source_mode": corpus["source_mode"],
        "evaluation_authorized": False,
        "notice": (
            "Challenge corpus materialized for D-108. "
            "Evaluation requires explicit D-108 authorization."
        ),
    }
    return spec
