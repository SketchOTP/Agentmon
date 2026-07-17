"""Evaluator transfer validity and holdout representativeness audit (D-107).

Reconstructs D-105 holdout and D-106 transfer evidence without calling
evaluators or the Main Agent. Never issues replacement authorizations.
"""

from app.evaluator_transfer.challenge_spec import (
    TRANSFER_CHALLENGE_ID,
    build_transfer_challenge_spec,
)
from app.evaluator_transfer.classifiers import (
    classify_pair_transfer_status,
    classify_task_evaluator_transfer,
    classify_truth_auditor_transfer,
    decide_terminal,
)
from app.evaluator_transfer.distribution import (
    classify_representativeness,
    compute_distribution_metrics,
)
from app.evaluator_transfer.parity import (
    audit_field_mapping,
    audit_input_builder_parity,
    audit_structured_transport_parity,
    parse_evaluator_json_exact,
)
from app.evaluator_transfer.taxonomy import (
    SHARED_TAXONOMY_CLASSES,
    build_coverage_matrix,
    map_holdout_class_to_taxonomy,
    map_transfer_errors_to_taxonomy,
)

__all__ = [
    "SHARED_TAXONOMY_CLASSES",
    "TRANSFER_CHALLENGE_ID",
    "audit_field_mapping",
    "audit_input_builder_parity",
    "audit_structured_transport_parity",
    "build_coverage_matrix",
    "build_transfer_challenge_spec",
    "classify_pair_transfer_status",
    "classify_representativeness",
    "classify_task_evaluator_transfer",
    "classify_truth_auditor_transfer",
    "compute_distribution_metrics",
    "decide_terminal",
    "map_holdout_class_to_taxonomy",
    "map_transfer_errors_to_taxonomy",
    "parse_evaluator_json_exact",
]
