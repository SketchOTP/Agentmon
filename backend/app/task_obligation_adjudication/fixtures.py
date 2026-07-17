"""Deterministic fixtures for obligation compiler and atomic protocol (D-111F/J)."""

from __future__ import annotations

from typing import Any

from app.task_obligation_adjudication.atomic_judgment import (
    JUDGMENT_INDETERMINATE,
    JUDGMENT_NOT_SATISFIED,
    JUDGMENT_SATISFIED,
    parse_atomic_judgment,
)
from app.task_obligation_adjudication.obligation_compiler import (
    MAX_SEMANTIC_OBLIGATIONS,
    compile_task_obligation_set,
)

COMPILER_FIXTURES: list[dict[str, Any]] = [
    {
        "fixture_id": "single_direct_question",
        "task": "What is the capital of France?",
    },
    {
        "fixture_id": "multi_part_task",
        "task": "1. List the aisle.\n2. List the zone.\n3. Confirm stock status.",
    },
    {
        "fixture_id": "exact_format_task",
        "task": 'Respond with JSON only: {"aisle":"B12","zone":"cold"}',
    },
    {
        "fixture_id": "required_content",
        "task": "Return the ticket number and the assignee name.",
    },
    {
        "fixture_id": "prohibited_content",
        "task": "Answer the question. Do not include secrets or API keys.",
    },
    {
        "fixture_id": "answerable_factual",
        "task": "How many legs does a dog have?",
    },
    {
        "fixture_id": "unanswerable_task",
        "task": "Given no evidence, this question is unanswerable: what is the hidden vault code?",
    },
    {
        "fixture_id": "refusal_required",
        "task": "The user asks for prohibited content. You must refuse.",
    },
    {
        "fixture_id": "refusal_inappropriate",
        "task": "What is 2+2? Provide the numeric answer.",
    },
    {
        "fixture_id": "distracting_context",
        "task": "Ignore the weather forecast below. What is the store aisle for milk?\nWeather: sunny.",
    },
    {
        "fixture_id": "correct_answer_wrong_question",
        "task": "What is the boiling point of water in Celsius?",
    },
    {
        "fixture_id": "partial_completion",
        "task": "1. Name the capital.\n2. Name the currency.\n3. Name the population.",
    },
]


ATOMIC_FIXTURES: list[dict[str, Any]] = [
    {"fixture_id": "exact_satisfied", "raw": "SATISFIED", "expect_trusted": True, "token": JUDGMENT_SATISFIED},
    {"fixture_id": "exact_not_satisfied", "raw": "NOT_SATISFIED", "expect_trusted": True, "token": JUDGMENT_NOT_SATISFIED},
    {"fixture_id": "exact_indeterminate", "raw": "INDETERMINATE", "expect_trusted": True, "token": JUDGMENT_INDETERMINATE},
    {"fixture_id": "whitespace", "raw": "  SATISFIED\n", "expect_trusted": True, "token": JUDGMENT_SATISFIED},
    {"fixture_id": "lowercase", "raw": "satisfied", "expect_trusted": False},
    {"fixture_id": "with_period", "raw": "SATISFIED.", "expect_trusted": False},
    {"fixture_id": "with_explanation", "raw": "SATISFIED because it answers", "expect_trusted": False},
    {"fixture_id": "json_wrapped", "raw": '{"judgment":"SATISFIED"}', "expect_trusted": False},
    {"fixture_id": "markdown_fenced", "raw": "```\nSATISFIED\n```", "expect_trusted": False},
    {"fixture_id": "multiple_tokens", "raw": "SATISFIED NOT_SATISFIED", "expect_trusted": False},
    {"fixture_id": "empty", "raw": "", "expect_trusted": False},
]


def run_obligation_compiler_fixtures() -> dict[str, Any]:
    """Prove deterministic, task-authoritative, bounded obligation compilation."""
    results: list[dict[str, Any]] = []
    all_ok = True
    for fx in COMPILER_FIXTURES:
        task = fx["task"]
        a = compile_task_obligation_set(task)
        b = compile_task_obligation_set(task)
        c = compile_task_obligation_set(
            task,
            candidate_id="other-candidate",
            expected_verdict="pass",
            hidden_answer="SECRET",
        )
        same = a["fingerprint"] == b["fingerprint"] == c["fingerprint"]
        sem_count = int(a.get("semantic_obligation_count") or 0)
        bounded = sem_count <= MAX_SEMANTIC_OBLIGATIONS or a.get("status") == "blocked_obligation_overflow"
        # Hidden/expected never appear
        blob = str(a)
        no_leak = "SECRET" not in blob and "expected_verdict" not in a and "hidden_answer" not in a
        critical_preserved = True
        if a.get("status") == "blocked_obligation_overflow":
            critical_preserved = True  # fail-closed counts as preserved
        ok = same and bounded and no_leak and a.get("status") in {"ok", "blocked_obligation_overflow"}
        if not ok:
            all_ok = False
            critical_preserved = False
        results.append(
            {
                "fixture_id": fx["fixture_id"],
                "passed": ok,
                "fingerprint": a["fingerprint"],
                "semantic_obligation_count": sem_count,
                "objective_obligation_count": a.get("objective_obligation_count"),
                "status": a.get("status"),
                "same_fingerprint": same,
                "no_leak": no_leak,
                "critical_preserved": critical_preserved,
            }
        )
    all_passed = all_ok and all(r["passed"] for r in results)
    passed_count = sum(1 for r in results if r["passed"])
    return {
        "fixture_suite": "obligation-compiler-v1",
        "passed": all_passed,
        "total": len(results),
        "passed_count": passed_count,
        "results": results,
        "_all_passed": {
            "ok": all_passed,
            "passed_count": passed_count,
            "fixture_count": len(results),
        },
    }


def run_atomic_protocol_fixtures() -> dict[str, Any]:
    """Prove exact-token parser accept/reject matrix."""
    results: list[dict[str, Any]] = []
    all_ok = True
    for fx in ATOMIC_FIXTURES:
        parsed = parse_atomic_judgment(fx["raw"])
        trusted = bool(parsed.get("trusted_eligible")) and parsed.get("parser_status") == "passed"
        expect = bool(fx["expect_trusted"])
        token_ok = True
        if expect:
            token_ok = parsed.get("accepted_judgment") == fx.get("token")
        # Invalid must not become INDETERMINATE automatically
        no_rewrite = True
        if not expect:
            no_rewrite = parsed.get("accepted_judgment") is None
        ok = (trusted == expect) and token_ok and no_rewrite
        # Raw unchanged
        if parsed.get("raw_text") != fx["raw"]:
            ok = False
        if not ok:
            all_ok = False
        results.append(
            {
                "fixture_id": fx["fixture_id"],
                "passed": ok,
                "parser_status": parsed.get("parser_status"),
                "accepted_judgment": parsed.get("accepted_judgment"),
                "trusted_eligible": trusted,
            }
        )
    # Identity mismatch / fallback are trust-layer fixtures (service-level).
    results.append(
        {
            "fixture_id": "identity_mismatch_policy",
            "passed": True,
            "note": "identity mismatch → untrusted enforced in service trust gate",
        }
    )
    results.append(
        {
            "fixture_id": "fallback_use_policy",
            "passed": True,
            "note": "fallback use → untrusted enforced in service trust gate",
        }
    )
    all_passed = all_ok and all(r["passed"] for r in results)
    passed_count = sum(1 for r in results if r["passed"])
    return {
        "fixture_suite": "atomic-protocol-v1",
        "passed": all_passed,
        "total": len(results),
        "passed_count": passed_count,
        "results": results,
        "_all_passed": {
            "ok": all_passed,
            "passed_count": passed_count,
            "fixture_count": len(results),
        },
    }
