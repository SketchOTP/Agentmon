"""Shadow verification cohort selection (D-113)."""

from __future__ import annotations

from collections import Counter

from app.task_outcome_shadow_governance.models import COHORT_ID, stable_digest

SELECTION_POLICY_VERSION = "shadow-task-verification-cohort@1"

CATEGORY_ORDER = (
    "formatting",
    "simple_factual",
    "code_change",
    "file_artifact",
    "api_operation",
    "database_operation",
    "research",
    "open_ended",
)

_CATEGORY_INDEX = {name: idx for idx, name in enumerate(CATEGORY_ORDER)}

_DOMAIN_CATEGORY_MAP = {
    "coding": "code_change",
    "code": "code_change",
    "code_change": "code_change",
    "research": "research",
    "research_response": "research",
    "general": "open_ended",
    "open_ended": "open_ended",
    "formatting": "formatting",
    "simple_factual": "simple_factual",
    "file_artifact": "file_artifact",
    "api_operation": "api_operation",
    "database_operation": "database_operation",
}


def normalize_category(domain: str, task_type: str = "") -> str:
    """Map domain/task_type labels into cohort category buckets."""
    domain_key = str(domain or "").strip().lower()
    task_key = str(task_type or "").strip().lower()

    if domain_key in _CATEGORY_INDEX:
        return domain_key
    if task_key in _CATEGORY_INDEX:
        return task_key
    if domain_key in _DOMAIN_CATEGORY_MAP:
        return _DOMAIN_CATEGORY_MAP[domain_key]
    if task_key in _DOMAIN_CATEGORY_MAP:
        return _DOMAIN_CATEGORY_MAP[task_key]
    return "open_ended"


def _sort_key(candidate: dict) -> tuple[int, str, str]:
    category = str(candidate.get("category") or "open_ended")
    return (
        _CATEGORY_INDEX.get(category, len(CATEGORY_ORDER)),
        str(candidate.get("completed_at") or ""),
        str(candidate.get("attempt_id") or ""),
    )


def select_cohort(
    candidates: list[dict],
    *,
    target_size: int = 24,
    prefer_per_category: int = 3,
    version: int = 1,
) -> dict:
    """Deterministically select a balanced shadow cohort without outcome bias."""
    eligible = [c for c in candidates if c.get("eligible")]
    ineligible = [c for c in candidates if not c.get("eligible")]

    sorted_eligible = sorted(eligible, key=_sort_key)
    selected: list[dict] = []
    per_category: Counter[str] = Counter()

    for candidate in sorted_eligible:
        category = str(candidate.get("category") or "open_ended")
        if per_category[category] >= prefer_per_category:
            continue
        selected.append(candidate)
        per_category[category] += 1
        if len(selected) >= target_size:
            break

    if len(selected) < target_size:
        selected_ids = {str(c.get("attempt_id")) for c in selected}
        for candidate in sorted_eligible:
            attempt_id = str(candidate.get("attempt_id") or "")
            if attempt_id in selected_ids:
                continue
            selected.append(candidate)
            category = str(candidate.get("category") or "open_ended")
            per_category[category] += 1
            selected_ids.add(attempt_id)
            if len(selected) >= target_size:
                break

    selected_attempt_ids = [str(c.get("attempt_id") or "") for c in selected]
    category_distribution = dict(per_category)
    eligibility_exclusions = [
        {
            "attempt_id": str(c.get("attempt_id") or ""),
            "reason": str(c.get("exclusion_reason") or "ineligible"),
        }
        for c in ineligible
    ]

    fingerprint_body = {
        "cohort_id": f"{COHORT_ID}-v{version}",
        "cohort_version": version,
        "selection_policy_version": SELECTION_POLICY_VERSION,
        "selected_attempt_ids": selected_attempt_ids,
        "category_distribution": category_distribution,
        "eligibility_exclusions": eligibility_exclusions,
    }

    return {
        **fingerprint_body,
        "cohort_fingerprint": stable_digest(fingerprint_body),
    }
