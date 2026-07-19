"""Shadow run fingerprinting and rerun decisions (D-113)."""

from __future__ import annotations

from app.task_outcome_shadow_governance.models import stable_digest

RERUN_EXISTING_RESULT = "existing_result"
RERUN_STALE_REQUIRES_NEW = "stale_result_requires_new_run"
RERUN_NEW_ENVIRONMENT = "new_environment_requires_new_run"
RERUN_NEW_ARTIFACT = "new_artifact_state_requires_new_run"


def shadow_run_fingerprint(
    attempt_id: str,
    architecture_version: str,
    plan_fingerprint: str,
    artifact_state_fingerprint: str,
    environment_fingerprint: str,
) -> str:
    """Stable fingerprint for a shadow verification run."""
    return stable_digest(
        {
            "attempt_id": attempt_id,
            "architecture_version": architecture_version,
            "plan_fingerprint": plan_fingerprint,
            "artifact_state_fingerprint": artifact_state_fingerprint,
            "environment_fingerprint": environment_fingerprint,
        }
    )


def decide_rerun(
    *,
    existing_fingerprint: str,
    new_fingerprint: str,
    existing_env: str,
    new_env: str,
    existing_artifact: str,
    new_artifact: str,
) -> str:
    """Decide whether an existing shadow result may be reused."""
    if existing_env != new_env:
        return RERUN_NEW_ENVIRONMENT
    if existing_artifact != new_artifact:
        return RERUN_NEW_ARTIFACT
    if existing_fingerprint == new_fingerprint:
        return RERUN_EXISTING_RESULT
    return RERUN_STALE_REQUIRES_NEW
