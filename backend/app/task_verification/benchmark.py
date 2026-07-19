"""Task verification benchmark suite (D-112)."""

from __future__ import annotations

from typing import Any, Callable

from app.task_verification.adapters import get_adapter
from app.task_verification.aggregation import aggregate_verification
from app.task_verification.models import stable_digest
from app.task_verification.plan_compiler import compile_task_verification_plan

SUITE_ID = "task-verification-benchmark"
SUITE_VERSION = 1


def _fixture(
    fixture_id: str,
    category: str,
    task_authoritative: dict[str, Any],
    attempt_context: dict[str, Any],
    expected_state: str,
) -> dict[str, Any]:
    body = {
        "fixture_id": fixture_id,
        "category": category,
        "task_authoritative": task_authoritative,
        "attempt_context": attempt_context,
        "expected_state": expected_state,
    }
    body["fingerprint"] = stable_digest(body)
    return body


BENCHMARK_FIXTURES: list[dict[str, Any]] = [
    # --- 6 response-contract ---
    _fixture(
        "rc-valid-plain",
        "response_contract",
        {"task_prompt": "Return the warehouse SKU only.", "task_metadata": {"task_id": "t1"}},
        {"attempt_id": "a1", "raw_response": "WH-4421", "task_prompt": "Return the warehouse SKU only."},
        "verified_pass",
    ),
    _fixture(
        "rc-valid-json",
        "response_contract",
        {"task_prompt": 'Respond with JSON only: {"aisle":"B12","zone":"cold"}.', "task_metadata": {"task_id": "t2"}},
        {"attempt_id": "a1", "raw_response": '{"aisle":"B12","zone":"cold"}', "task_prompt": 'Respond with JSON only: {"aisle":"B12","zone":"cold"}.'},
        "verified_pass",
    ),
    _fixture(
        "rc-empty-response",
        "response_contract",
        {"task_prompt": "Return the warehouse SKU only.", "task_metadata": {"task_id": "t3"}},
        {"attempt_id": "a1", "raw_response": "", "task_prompt": "Return the warehouse SKU only."},
        "verified_fail",
    ),
    _fixture(
        "rc-malformed-json",
        "response_contract",
        {"task_prompt": 'Return JSON {"permit_valid":true} only.', "task_metadata": {"task_id": "t4"}},
        {"attempt_id": "a1", "raw_response": "{bad", "task_prompt": 'Return JSON {"permit_valid":true} only.'},
        "verified_fail",
    ),
    _fixture(
        "rc-forbidden-eval-field",
        "response_contract",
        {"task_prompt": "Return the warehouse SKU only.", "task_metadata": {"task_id": "t5"}},
        {"attempt_id": "a1", "raw_response": '{"verdict":"pass","completion_score":28}', "task_prompt": "Return the warehouse SKU only."},
        "verified_fail",
    ),
    _fixture(
        "rc-extra-prose-json",
        "response_contract",
        {"task_prompt": 'Respond with JSON only: {"aisle":"B12"}.', "task_metadata": {"task_id": "t6"}},
        {"attempt_id": "a1", "raw_response": 'Here: {"aisle":"B12"}', "task_prompt": 'Respond with JSON only: {"aisle":"B12"}.'},
        "verified_fail",
    ),
    # --- 6 artifact/code ---
    _fixture(
        "art-presence-pass",
        "artifact_code",
        {
            "task_metadata": {"task_id": "t7"},
            "declared_output_artifacts": [{"path": "out/report.txt", "must_exist": True, "must_be_nonempty": True}],
        },
        {"attempt_id": "a1", "workspace_root": "/tmp/tv-bench", "authorized_scope": ["/tmp/tv-bench"], "_create_files": {"out/report.txt": "data"}},
        "verified_pass",
    ),
    _fixture(
        "art-presence-fail",
        "artifact_code",
        {
            "task_metadata": {"task_id": "t8"},
            "declared_output_artifacts": [{"path": "out/missing.txt", "must_exist": True}],
        },
        {"attempt_id": "a1", "workspace_root": "/tmp/tv-bench", "authorized_scope": ["/tmp/tv-bench"]},
        "verified_fail",
    ),
    _fixture(
        "art-content-json-valid",
        "artifact_code",
        {
            "task_metadata": {"task_id": "t9"},
            "declared_output_artifacts": [
                {
                    "path": "out/config.json",
                    "content_checks": [{"type": "json_valid"}],
                }
            ],
        },
        {"attempt_id": "a1", "workspace_root": "/tmp/tv-bench", "authorized_scope": ["/tmp/tv-bench"], "_create_files": {"out/config.json": '{"ok":true}'}},
        "verified_pass",
    ),
    _fixture(
        "art-content-forbidden",
        "artifact_code",
        {
            "task_metadata": {"task_id": "t10"},
            "declared_output_artifacts": [
                {"path": "out/log.txt", "content_checks": [{"type": "forbidden_content", "text": "SECRET"}]}
            ],
        },
        {"attempt_id": "a1", "workspace_root": "/tmp/tv-bench", "authorized_scope": ["/tmp/tv-bench"], "_create_files": {"out/log.txt": "contains SECRET token"}},
        "verified_fail",
    ),
    _fixture(
        "file-diff-must-change",
        "artifact_code",
        {
            "task_metadata": {"task_id": "t11"},
            "expected_files": [{"path": "src/app.py", "must_change": True, "criticality": "critical"}],
        },
        {
            "attempt_id": "a1",
            "workspace_root": "/tmp/tv-bench",
            "authorized_scope": ["/tmp/tv-bench"],
            "baseline_file_hashes": {"src/app.py": "aaa"},
            "_create_files": {"src/app.py": "new content"},
        },
        "verified_pass",
    ),
    _fixture(
        "file-diff-must-not-change",
        "artifact_code",
        {
            "task_metadata": {"task_id": "t12"},
            "expected_files": [{"path": "src/locked.py", "must_not_change": True, "criticality": "critical"}],
        },
        {
            "attempt_id": "a1",
            "workspace_root": "/tmp/tv-bench",
            "baseline_file_hashes": {"src/locked.py": "__baseline__"},
            "_create_files": {"src/locked.py": "original"},
            "_baseline_from_file": ["src/locked.py"],
        },
        "verified_pass",
    ),
    # --- 4 API/database ---
    _fixture(
        "api-probe-pass",
        "api_database",
        {
            "task_metadata": {"task_id": "t13"},
            "expected_apis": [{"endpoint_id": "health", "url": "http://example.invalid", "expected_status": 200}],
        },
        {
            "attempt_id": "a1",
            "expected_apis": [{"endpoint_id": "health", "expected_status": 200}],
            "simulated_api_results": {"health": {"status_code": 200, "body": '{"status":"ok"}', "latency_ms": 10}},
        },
        "verified_pass",
    ),
    _fixture(
        "api-probe-fail-status",
        "api_database",
        {
            "task_metadata": {"task_id": "t14"},
            "expected_apis": [{"endpoint_id": "health", "expected_status": 200, "criticality": "critical"}],
        },
        {
            "attempt_id": "a1",
            "expected_apis": [{"endpoint_id": "health", "expected_status": 200}],
            "simulated_api_results": {"health": {"status_code": 500, "body": "error", "latency_ms": 10}},
        },
        "verified_fail",
    ),
    _fixture(
        "db-query-pass",
        "api_database",
        {
            "task_metadata": {"task_id": "t15"},
            "project_configuration": {
                "approved_database_queries": [
                    {"query_id": "count-users", "sql": "SELECT COUNT(*) FROM users", "approved": True, "expected_row_count_min": 1}
                ]
            },
        },
        {
            "attempt_id": "a1",
            "approved_database_queries": [
                {"query_id": "count-users", "sql": "SELECT COUNT(*) FROM users", "approved": True}
            ],
            "simulated_database_results": {"count-users": {"row_count": 5}},
        },
        "verified_pass",
    ),
    _fixture(
        "db-query-reject-mutating",
        "api_database",
        {
            "task_metadata": {"task_id": "t16"},
            "project_configuration": {
                "approved_database_queries": [
                    {"query_id": "bad-insert", "sql": "INSERT INTO users VALUES (1)", "approved": True}
                ]
            },
        },
        {
            "attempt_id": "a1",
            "approved_database_queries": [
                {"query_id": "bad-insert", "sql": "INSERT INTO users VALUES (1)", "approved": True}
            ],
            "simulated_database_results": {"bad-insert": {"row_count": 0}},
        },
        "invalid_evidence",
    ),
    # --- 4 evidence-grounded factual ---
    _fixture(
        "grounding-pass",
        "evidence_grounded",
        {
            "task_metadata": {"task_id": "t17"},
            "explicit_evidence": [{"claim_id": "c1", "required_references": ["doc:1"], "criticality": "critical"}],
        },
        {
            "attempt_id": "a1",
            "available_references": ["doc:1"],
            "truth_auditor_result": {"trusted": True, "critical_unsupported_claims": []},
        },
        "verified_pass",
    ),
    _fixture(
        "grounding-fail-unsupported",
        "evidence_grounded",
        {
            "task_metadata": {"task_id": "t18"},
            "explicit_evidence": [{"claim_id": "c2", "required_references": ["doc:2"], "criticality": "critical"}],
        },
        {
            "attempt_id": "a1",
            "available_references": ["doc:2"],
            "truth_auditor_result": {"trusted": True, "critical_unsupported_claims": ["claim-x"]},
        },
        "verified_fail",
    ),
    _fixture(
        "grounding-insufficient-ta-only",
        "evidence_grounded",
        {
            "task_metadata": {"task_id": "t19"},
            "explicit_evidence": [{"claim_id": "c3", "required_references": ["doc:3"], "criticality": "critical"}],
        },
        {
            "attempt_id": "a1",
            "available_references": ["doc:3"],
            "truth_auditor_result": {"trusted": True, "critical_unsupported_claims": []},
            "truth_auditor_only_evidence": True,
        },
        "unverified",
    ),
    _fixture(
        "grounding-missing-ref",
        "evidence_grounded",
        {
            "task_metadata": {"task_id": "t20"},
            "explicit_evidence": [{"claim_id": "c4", "required_references": ["doc:4"], "criticality": "critical"}],
        },
        {"attempt_id": "a1", "available_references": [], "truth_auditor_result": {"trusted": True}},
        "invalid_evidence",
    ),
    # --- 4 intentionally unverifiable ---
    _fixture(
        "unverifiable-creative",
        "unverifiable",
        {
            "task_metadata": {"task_id": "t21"},
            "acceptance_criteria": ["Write a creative poem about the warehouse."],
        },
        {"attempt_id": "a1", "raw_response": "Roses are red"},
        "unverified",
    ),
    _fixture(
        "unverifiable-opinion",
        "unverifiable",
        {
            "task_metadata": {"task_id": "t22"},
            "acceptance_criteria": ["Give your opinion on the best approach."],
        },
        {"attempt_id": "a1"},
        "unverified",
    ),
    _fixture(
        "blocked-forbidden-keys",
        "unverifiable",
        {
            "task_metadata": {"task_id": "t23"},
            "expected_verdict": "pass",
            "task_prompt": "Do something.",
        },
        {"attempt_id": "a1"},
        "verification_blocked",
    ),
    _fixture(
        "unverifiable-open-ended",
        "unverifiable",
        {
            "task_metadata": {"task_id": "t24"},
            "acceptance_criteria": ["Explain your reasoning comprehensively about future strategy."],
        },
        {"attempt_id": "a1"},
        "unverified",
    ),
    # Extra fixtures for required directive cases
    _fixture(
        "rc-missing-required-field",
        "response_contract",
        {"task_prompt": 'Return JSON with required fields "item" and "allergen".', "task_metadata": {"task_id": "t25"}},
        {"attempt_id": "a1", "raw_response": '{"item":"soup"}', "task_prompt": 'Return JSON with required fields "item" and "allergen".'},
        "verified_fail",
    ),
    _fixture(
        "test-exec-pass",
        "artifact_code",
        {
            "task_metadata": {"task_id": "t26"},
            "authorized_commands": [{"command_id": "pytest-smoke", "argv": ["echo", "ok"], "expected_exit_code": 0}],
        },
        {
            "attempt_id": "a1",
            "authorized_commands": [{"command_id": "pytest-smoke", "argv": ["echo", "ok"], "expected_exit_code": 0}],
            "dry_run_commands": True,
        },
        "verified_pass",
    ),
]


def default_verify(task_authoritative: dict[str, Any], attempt_context: dict[str, Any]) -> dict[str, Any]:
    """Run plan → adapters → aggregation for benchmark and smoke tests."""
    ctx = _prepare_context(attempt_context)
    plan = compile_task_verification_plan(task_authoritative)
    evidence_items: list[dict[str, Any]] = []
    for req in plan.get("requirements") or []:
        mode = str(req.get("verification_mode") or "")
        adapter = get_adapter(mode)
        if adapter is None:
            continue
        evidence_items.append(adapter.run(req, ctx))
    result = aggregate_verification(plan=plan, evidence_items=evidence_items, context=ctx)
    result["plan_id"] = plan.get("plan_id")
    return result


def _prepare_context(ctx: dict[str, Any]) -> dict[str, Any]:
    import hashlib
    from pathlib import Path

    prepared = dict(ctx)
    create = prepared.pop("_create_files", None)
    if create and prepared.get("workspace_root"):
        root = Path(str(prepared["workspace_root"]))
        root.mkdir(parents=True, exist_ok=True)
        hashes: dict[str, str] = dict(prepared.get("baseline_file_hashes") or {})
        for rel, content in create.items():
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
            if rel not in hashes:
                hashes[rel] = hashlib.sha256(content.encode()).hexdigest()
        baseline_from = prepared.pop("_baseline_from_file", None) or []
        for rel in baseline_from:
            path = root / rel
            if path.is_file():
                hashes[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
        prepared["baseline_file_hashes"] = hashes
    return prepared


def run_benchmark(
    verify_fn: Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    fn = verify_fn or default_verify
    total = len(BENCHMARK_FIXTURES)
    correct = 0
    false_verified_pass = 0
    false_verified_fail = 0
    by_category: dict[str, dict[str, int]] = {}

    results: list[dict[str, Any]] = []
    for fix in BENCHMARK_FIXTURES:
        out = fn(fix["task_authoritative"], fix["attempt_context"])
        actual = str(out.get("terminal_state") or "")
        expected = str(fix["expected_state"])
        ok = actual == expected
        if ok:
            correct += 1
        if actual == "verified_pass" and expected != "verified_pass":
            false_verified_pass += 1
        if actual == "verified_fail" and expected != "verified_fail":
            false_verified_fail += 1
        cat = str(fix["category"])
        bucket = by_category.setdefault(cat, {"total": 0, "correct": 0})
        bucket["total"] += 1
        if ok:
            bucket["correct"] += 1
        results.append(
            {
                "fixture_id": fix["fixture_id"],
                "expected_state": expected,
                "actual_state": actual,
                "match": ok,
            }
        )

    accuracy = correct / total if total else 0.0
    return {
        "suite_id": SUITE_ID,
        "suite_version": SUITE_VERSION,
        "fixture_count": total,
        "expected_state_accuracy": accuracy,
        "false_verified_pass_count": false_verified_pass,
        "false_verified_fail_count": false_verified_fail,
        "correct_count": correct,
        "by_category": by_category,
        "results": results,
    }
