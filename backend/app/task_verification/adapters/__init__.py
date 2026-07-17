"""Adapter registry for task verification (D-112)."""

from __future__ import annotations

from typing import Any

from app.task_verification.adapters.api_probe import ApiProbeAdapter
from app.task_verification.adapters.artifact_content import ArtifactContentAdapter
from app.task_verification.adapters.artifact_presence import ArtifactPresenceAdapter
from app.task_verification.adapters.database_query import DatabaseQueryAdapter
from app.task_verification.adapters.evidence_grounding import EvidenceGroundingAdapter
from app.task_verification.adapters.file_diff import FileDiffAdapter
from app.task_verification.adapters.response_contract import ResponseContractAdapter
from app.task_verification.adapters.static_analysis import StaticAnalysisAdapter
from app.task_verification.adapters.test_execution import TestExecutionAdapter

ADAPTER_VERSIONS: dict[str, str] = {
    "response-contract-verifier-v1": "1",
    "artifact-presence-verifier-v1": "1",
    "artifact-content-verifier-v1": "1",
    "file-diff-verifier-v1": "1",
    "test-execution-verifier-v1": "1",
    "api-probe-verifier-v1": "1",
    "database-query-verifier-v1": "1",
    "static-analysis-verifier-v1": "1",
    "evidence-grounding-verifier-v1": "1",
}

_INSTANCES: list[Any] = [
    ResponseContractAdapter(),
    ArtifactPresenceAdapter(),
    ArtifactContentAdapter(),
    FileDiffAdapter(),
    TestExecutionAdapter(),
    ApiProbeAdapter(),
    DatabaseQueryAdapter(),
    StaticAnalysisAdapter(),
    EvidenceGroundingAdapter(),
]

_MODE_REGISTRY: dict[str, Any] = {}
for _adapter in _INSTANCES:
    for _mode in _adapter.supported_modes:
        _MODE_REGISTRY[_mode] = _adapter


def get_adapter(mode: str) -> Any | None:
    return _MODE_REGISTRY.get(mode)


__all__ = ["ADAPTER_VERSIONS", "get_adapter"]
