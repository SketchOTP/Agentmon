"""Evaluator calibration subsystem (D-104).

Judges the judges: calibrates and falsifies the Task Evaluator and Truth Auditor
against a frozen corpus of immutable answers with deterministic benchmark truth.

This package NEVER generates, repairs, or modifies Main Agent answers.
"""

from app.evaluator_calibration.corpus import (
    CORPUS_ID,
    CORPUS_VERSION,
    CalibrationCase,
    build_confirmation_partition,
    build_diagnostic_partition,
    corpus_fingerprint,
    validate_class_balance,
)

__all__ = [
    "CORPUS_ID",
    "CORPUS_VERSION",
    "CalibrationCase",
    "build_confirmation_partition",
    "build_diagnostic_partition",
    "corpus_fingerprint",
    "validate_class_balance",
]
