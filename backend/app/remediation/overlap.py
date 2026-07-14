"""Content overlap detection against Golden Eval suite cases (D-093)."""

from __future__ import annotations

import hashlib
import re
from typing import Any

OVERLAP_THRESHOLD = 0.55
OVERLAP_REASON = "golden_eval_content_overlap"


def normalize_text(text: str) -> str:
    lowered = text.lower().strip()
    lowered = re.sub(r"[^\w\s]", " ", lowered)
    return re.sub(r"\s+", " ", lowered).strip()


def content_fingerprint(text: str) -> str:
    normalized = normalize_text(text)
    return hashlib.sha256(normalized.encode()).hexdigest()


def _token_set(text: str) -> set[str]:
    normalized = normalize_text(text)
    if not normalized:
        return set()
    return {token for token in normalized.split() if token}


def token_jaccard(left: str, right: str) -> float:
    a = _token_set(left)
    b = _token_set(right)
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    intersection = len(a & b)
    union = len(a | b)
    return intersection / union if union else 0.0


def sequence_similarity(left: str, right: str) -> float:
    """ponytail: O(n*m) ratio — sufficient for short practice prompts; upgrade: rapidfuzz."""
    a = normalize_text(left)
    b = normalize_text(right)
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    shorter, longer = (a, b) if len(a) <= len(b) else (b, a)
    if shorter in longer:
        return len(shorter) / len(longer)
    return token_jaccard(a, b)


def combined_similarity(left: str, right: str) -> float:
    return max(token_jaccard(left, right), sequence_similarity(left, right))


def suite_case_texts(case: dict[str, Any]) -> list[str]:
    texts: list[str] = []
    prompt = str(case.get("prompt") or "")
    if prompt:
        texts.append(prompt)
    contract = case.get("evaluation_contract") or {}
    for token in contract.get("output_must_contain") or []:
        texts.append(str(token))
    for token in contract.get("output_must_not_contain") or []:
        texts.append(str(token))
    return texts


def load_suite_overlap_corpus(suite_cases: list[dict[str, Any]]) -> list[str]:
    corpus: list[str] = []
    for case in suite_cases:
        corpus.extend(suite_case_texts(case))
    return corpus


def detect_overlap(
    candidate_text: str,
    suite_cases: list[dict[str, Any]],
    *,
    threshold: float = OVERLAP_THRESHOLD,
) -> tuple[bool, float, str | None]:
    """Return (overlaps, max_score, matched_hint)."""
    if not candidate_text.strip():
        return False, 0.0, None
    max_score = 0.0
    matched: str | None = None
    for case in suite_cases:
        case_id = str(case.get("case_id") or "")
        for text in suite_case_texts(case):
            score = combined_similarity(candidate_text, text)
            if score > max_score:
                max_score = score
                matched = case_id
    if max_score >= threshold:
        return True, max_score, matched
    return False, max_score, matched
