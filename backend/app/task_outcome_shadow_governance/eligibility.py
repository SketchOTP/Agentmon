"""Shadow verification eligibility assessment (D-113)."""

from __future__ import annotations

from app.task_outcome_shadow_governance.models import (
    ALREADY_VERIFIED,
    ELIGIBLE,
    ENVIRONMENT_BLOCKED,
    MISSING_ATTEMPT,
    MISSING_RESPONSE,
    MISSING_TASK_METADATA,
    PERMISSION_BLOCKED,
    UNSUPPORTED_TASK,
)


def _has_task_metadata(task_metadata: dict | None) -> bool:
    if not isinstance(task_metadata, dict) or not task_metadata:
        return False
    return bool(task_metadata.get("task_id") or task_metadata.get("domain"))


def assess_eligibility(
    *,
    attempt: dict | None,
    raw_response: str | None,
    task_metadata: dict | None,
    is_terminal: bool,
    already_verified: bool,
    permission_ok: bool = True,
    environment_ok: bool = True,
) -> str:
    """Return the first matching eligibility decision in priority order."""
    if attempt is None:
        return MISSING_ATTEMPT

    if raw_response is None or raw_response == "":
        return MISSING_RESPONSE

    if not _has_task_metadata(task_metadata):
        return MISSING_TASK_METADATA

    if already_verified:
        return ALREADY_VERIFIED

    if not is_terminal:
        return UNSUPPORTED_TASK

    if not permission_ok:
        return PERMISSION_BLOCKED

    if not environment_ok:
        return ENVIRONMENT_BLOCKED

    return ELIGIBLE
