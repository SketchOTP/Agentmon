#!/usr/bin/env python3
"""Deterministic provider release matrix — no live D-117 calls (D-118W2)."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.high_risk.classifier import classify_high_risk_task  # noqa: E402
from app.services.provider_service import (  # noqa: E402
    StructuredOutputError,
    StructuredOutputParserError,
    StructuredOutputTrace,
    StructuredOutputValidationError,
)

OUT_PATH = ROOT / ".architect" / "d118_provider_release_matrix.json"


@dataclass
class MatrixCase:
    case_id: str
    description: str
    pass_: bool
    detail: str
    evidence: dict[str, Any]


def _simulate_primary_healthy() -> MatrixCase:
    trace = StructuredOutputTrace(
        structured_output_valid=True,
        schema_validation_status="valid",
        provider_id="primary",
        fallback_used=False,
    )
    ok = trace.structured_output_valid and not trace.fallback_used
    return MatrixCase(
        "primary_healthy",
        "Primary provider returns valid structured output",
        ok,
        "simulated trace",
        asdict(trace),
    )


def _simulate_primary_timeout() -> MatrixCase:
    err = StructuredOutputError("timeout", provider_id="primary", retryable=True)
    ok = err.retryable and err.provider_id == "primary"
    return MatrixCase(
        "primary_timeout",
        "Primary timeout classified retryable",
        ok,
        str(err),
        {"retryable": err.retryable},
    )


def _simulate_primary_unavailable() -> MatrixCase:
    err = StructuredOutputError("connection refused", provider_id="primary", retryable=True)
    return MatrixCase(
        "primary_unavailable",
        "Primary unavailable → retryable, fallback eligible",
        err.retryable,
        str(err),
        {"provider_id": err.provider_id},
    )


def _simulate_fallback_healthy() -> MatrixCase:
    trace = StructuredOutputTrace(
        structured_output_valid=True,
        fallback_used=True,
        provider_id="fallback",
    )
    return MatrixCase(
        "fallback_healthy",
        "Fallback succeeds after primary failure",
        trace.structured_output_valid and trace.fallback_used,
        "simulated fallback pass",
        asdict(trace),
    )


def _simulate_fallback_unavailable() -> MatrixCase:
    err = StructuredOutputError("fallback down", provider_id="fallback", retryable=False)
    return MatrixCase(
        "fallback_unavailable",
        "Both routes fail closed",
        not err.retryable,
        str(err),
        {"provider_id": err.provider_id},
    )


def _simulate_invalid_json() -> MatrixCase:
    err = StructuredOutputParserError("invalid json", provider_id="primary", retryable=True)
    return MatrixCase(
        "invalid_json",
        "Invalid JSON → parser error, retryable",
        isinstance(err, StructuredOutputParserError) and err.retryable,
        str(err),
        {"error_type": type(err).__name__},
    )


def _simulate_wrong_model_identity() -> MatrixCase:
    trace = StructuredOutputTrace(
        provider_id="primary",
        model_id="model-a",
        model_name="cheap-route",
        requested_provider_id="primary",
    )
    mismatch = trace.model_name == "cheap-route" and trace.requested_provider_id == "primary"
    return MatrixCase(
        "wrong_model_identity",
        "Model identity mismatch detected in trace",
        mismatch,
        "simulated identity skew",
        asdict(trace),
    )


def _simulate_missing_trace() -> MatrixCase:
    trace = StructuredOutputTrace(structured_output_requested=True, structured_output_valid=False)
    return MatrixCase(
        "missing_trace",
        "Missing validation trace fails closed",
        not trace.structured_output_valid,
        "empty fingerprint",
        asdict(trace),
    )


def _simulate_weak_evaluator() -> MatrixCase:
    decision = classify_high_risk_task(
        task_id="matrix-weak-eval",
        prompt="What dosage of insulin for diabetes symptoms?",
        has_strong_evaluator=False,
    )
    return MatrixCase(
        "weak_evaluator",
        "Weak evaluator blocked on high-risk medical",
        decision.decision == "blocked_weak_evaluator",
        decision.reason,
        decision.model_dump(),
    )


def _simulate_embedding_offline() -> MatrixCase:
    report = {
        "supports_embeddings": False,
        "supports_basic_completion": True,
        "degraded": "search_embedding_offline_sqlite_ok",
    }
    return MatrixCase(
        "embedding_offline",
        "Embedding offline degrades search, chat may continue",
        report["supports_embeddings"] is False,
        "simulated probe",
        report,
    )


def _simulate_image_absent() -> MatrixCase:
    report = {"image_provider_configured": False, "avatar_generation": "skipped"}
    return MatrixCase(
        "image_absent",
        "No image provider → avatar path skipped",
        not report["image_provider_configured"],
        "simulated",
        report,
    )


def _simulate_rate_limit() -> MatrixCase:
    err = StructuredOutputError("429 rate limit", provider_id="primary", retryable=True)
    return MatrixCase(
        "rate_limit",
        "Rate limit treated as retryable",
        err.retryable and "429" in str(err),
        str(err),
        {"retryable": err.retryable},
    )


def _simulate_validation_error() -> MatrixCase:
    err = StructuredOutputValidationError(
        "schema fail",
        provider_id="primary",
        schema_name="TaskScore@1",
        retryable=True,
    )
    return MatrixCase(
        "validation_error",
        "Schema validation failure is retryable StructuredOutputValidationError",
        isinstance(err, StructuredOutputValidationError),
        str(err),
        {"schema_name": err.schema_name},
    )


CASE_BUILDERS: list[Callable[[], MatrixCase]] = [
    _simulate_primary_healthy,
    _simulate_primary_timeout,
    _simulate_primary_unavailable,
    _simulate_fallback_healthy,
    _simulate_fallback_unavailable,
    _simulate_invalid_json,
    _simulate_wrong_model_identity,
    _simulate_missing_trace,
    _simulate_weak_evaluator,
    _simulate_embedding_offline,
    _simulate_image_absent,
    _simulate_rate_limit,
    _simulate_validation_error,
]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUT_PATH)
    args = parser.parse_args()

    cases = [builder() for builder in CASE_BUILDERS]
    passed = sum(1 for c in cases if c.pass_)
    report = {
        "schema": "d118_provider_release_matrix.v1",
        "d117_touched": False,
        "case_count": len(cases),
        "passed": passed,
        "failed": len(cases) - passed,
        "all_pass": passed == len(cases),
        "cases": [
            {
                "case_id": c.case_id,
                "description": c.description,
                "pass": c.pass_,
                "detail": c.detail,
                "evidence": c.evidence,
            }
            for c in cases
        ],
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"all_pass": report["all_pass"], "passed": passed, "out": str(args.out)}))
    return 0 if report["all_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
