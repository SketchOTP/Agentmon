"""Evaluator transfer validity, challenge corpus, and retest helpers (D-107/D-108).

D-107 reconstructs holdout/transfer evidence without calling evaluators.
D-108 adds materialized challenge/holdout corpora and fail-closed field maps.
"""

from app.evaluator_transfer.challenge_corpus import (
    CHALLENGE_ID,
    build_challenge_corpus,
)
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
from app.evaluator_transfer.field_mapping import (
    FIELD_MAPPING_VERSION,
    map_for_role,
    run_field_mapping_fixtures,
)
from app.evaluator_transfer.holdout_corpus import (
    HOLDOUT_ID,
    assert_no_overlap,
    build_holdout_corpus,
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
    "CHALLENGE_ID",
    "FIELD_MAPPING_VERSION",
    "HOLDOUT_ID",
    "SHARED_TAXONOMY_CLASSES",
    "TRANSFER_CHALLENGE_ID",
    "assert_no_overlap",
    "audit_field_mapping",
    "audit_input_builder_parity",
    "audit_structured_transport_parity",
    "build_challenge_corpus",
    "build_coverage_matrix",
    "build_holdout_corpus",
    "build_transfer_challenge_spec",
    "classify_pair_transfer_status",
    "classify_representativeness",
    "classify_task_evaluator_transfer",
    "classify_truth_auditor_transfer",
    "compute_distribution_metrics",
    "decide_terminal",
    "map_for_role",
    "map_holdout_class_to_taxonomy",
    "map_transfer_errors_to_taxonomy",
    "parse_evaluator_json_exact",
    "run_field_mapping_fixtures",
]
