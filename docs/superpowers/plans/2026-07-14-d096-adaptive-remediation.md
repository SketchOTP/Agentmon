# D-096 Adaptive Remediation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Diagnose evaluator-shaped responses, isolate task response contracts from evaluator instructions, and extend the existing remediation campaign through governed foundation, transfer, and target-holdout validation.

**Architecture:** Add two bounded Main Agent contract services, then pass a task-authoritative contract through the existing AgentLoop. Extend the current remediation policy, taxonomy, persistence, orchestrator, API, CLI, and UI; keep raw output and existing evaluator/truth paths authoritative.

**Tech Stack:** Python 3.12, FastAPI, Pydantic, SQLite, pytest, TypeScript, React/Next.js, Playwright.

## Global Constraints

- Preserve D-095 commit `1a7aa48`, `backend/data/agentmon.sqlite`, and `savepoints/d095v-authoritative-before-backfill.sqlite`.
- Keep `.agent/*`, `.architect/*`, `savepoints/*`, and database files uncommitted.
- Do not commit any D-096 file unless the user separately authorizes a commit.
- Do not change provider/model configuration, Golden Eval suite content or thresholds, PECE policy, skill lifecycle, XP, badges, evolution, stage, or avatar behavior.
- Never rewrite, normalize, extract, or repair Main Agent output after generation.
- Use only task-authoritative fields in the Main Agent response contract.
- Stop a live campaign after failed foundation as `blocked_no_behavior_delta`; do not run diagnostic transfer or claim provider limitation.
- Keep imports at module top. Preserve existing callers through optional/defaulted arguments.

---

## File Map

### New backend files

- `backend/app/services/main_agent_response_contract_service.py` — typed contract validation, rendering, and fingerprinting.
- `backend/app/services/main_agent_prompt_contract_audit_service.py` — read-only component/role/conflict audit and historical battle reconstruction.
- `backend/app/services/remediation_behavior_metrics_service.py` — raw formatting and trusted factual metrics.
- `backend/tests/test_adaptive_golden_eval_remediation.py` — D-096 backend acceptance proofs.
- `scripts/export_d096_probe_baseline.py` — deterministic read-only D-095 probe export.

### Modified backend files

- `backend/app/services/main_agent_context_service.py` — governance → contract → lessons → moves ordering.
- `backend/app/services/agent_loop_service.py` — optional response contract, pre-provider audit, unchanged raw output.
- `backend/app/remediation/policy.py` — typed wave policy and adaptive registry.
- `backend/app/remediation/taxonomy/formatting.py` — phase-tagged formatting tasks and response contracts.
- `backend/app/remediation/taxonomy/simple_factual.py` — phase-tagged factual tasks and response contracts.
- `backend/app/remediation/taxonomy/__init__.py` — wave-filtered template access.
- `backend/app/services/golden_eval_remediation_task_service.py` — generate one wave and separate response/evaluation contracts.
- `backend/app/services/golden_eval_remediation_campaign_service.py` — sequential waves, provenance, metrics, decisions, and holdout-only rerun.
- `backend/app/schemas/sqlite_ddl.py` — forward-compatible adaptive campaign/task columns.
- `backend/app/schemas/golden_eval_remediation.py` — adaptive request/detail/task/audit response fields.
- `backend/app/api/agent.py` — adaptive policy selection and read-only prompt-audit route.
- `scripts/run_golden_eval_remediation.py` — `--policy adaptive-remediation-v1`.
- `backend/docs/SECTION_10_2_CONSUMER_AUDIT.md` — document new SQLite consumers.

### Modified frontend files

- `frontend/src/lib/api.ts` — adaptive response and audit types.
- `frontend/src/components/GoldenEvalRemediationPanel.tsx` — Adaptive Learning Validation inspection.
- `frontend/tests/battle-console.spec.ts` — adaptive states and forbidden-control proofs.

### Local evidence

- `.architect/d096_d095_probe_baseline.json` — four immutable D-095 probe snapshots.
- `.architect/d096_prompt_provider_diagnosis.json` — safe fingerprints/classifications and constant-output provider probe result.
- `.architect/d096_live_campaign.json` — live campaign result.

## Task 1: Canonical Main Agent Response Contract

**Files:**
- Create: `backend/app/services/main_agent_response_contract_service.py`
- Modify: `backend/app/services/main_agent_context_service.py`
- Test: `backend/tests/test_adaptive_golden_eval_remediation.py`
- Existing regression: `backend/tests/test_failure_lessons.py`

**Interfaces:**
- Produces: `MainAgentResponseContract`, `CompiledMainAgentResponseContract`, `compile_main_agent_response_contract(raw)`.
- Updates: `compile_main_agent_system` with optional `response_contract_addon: str = ""`.
- Contract modes: `plain_text`, `json`, `markdown`, `yaml`, `csv`.

- [ ] **Step 1: Write response-contract tests**

Add tests that assert deterministic fingerprints, bounded rendering, JSON required/forbidden fields, task-authoritative allowlisting, and rejection of evaluator rubrics, evaluator schemas, Truth Auditor schemas, hidden answers, and Golden Eval answers.

```python
def test_response_contract_is_task_authoritative_and_deterministic() -> None:
    raw = {
        "expected_output_mode": "json",
        "required_fields": ["answer"],
        "optional_fields": [],
        "forbidden_fields": ["completion_score", "verdict"],
        "allow_extra_prose": False,
        "schema_identity": "task.answer.v1",
        "content_type": "application/json",
        "maximum_response_length": 400,
    }
    first = compile_main_agent_response_contract(raw)
    second = compile_main_agent_response_contract(dict(reversed(list(raw.items()))))
    assert first.fingerprint == second.fingerprint
    assert "Required fields:\n- answer" in first.rendered
    assert "completion_score" in first.rendered
    assert "expected answer" not in first.rendered.lower()


@pytest.mark.parametrize(
    "forbidden_key",
    ["evaluator_schema", "evaluator_rubric", "truth_auditor_schema",
     "hidden_expected_answer", "golden_eval_answer", "evaluator_examples"],
)
def test_response_contract_rejects_private_evaluation_fields(forbidden_key: str) -> None:
    with pytest.raises(ResponseContractValidationError):
        compile_main_agent_response_contract(
            {"expected_output_mode": "json", forbidden_key: {"answer": "private"}}
        )
```

- [ ] **Step 2: Run the new tests and verify RED**

Run:

```bash
backend/.venv/bin/pytest backend/tests/test_adaptive_golden_eval_remediation.py \
  -q -k "response_contract"
```

Expected: collection/import failure because the new service does not exist.

- [ ] **Step 3: Implement the bounded compiler**

Use frozen dataclasses and canonical JSON hashing:

```python
@dataclass(frozen=True)
class MainAgentResponseContract:
    expected_output_mode: str
    required_fields: tuple[str, ...] = ()
    optional_fields: tuple[str, ...] = ()
    forbidden_fields: tuple[str, ...] = ()
    allow_extra_prose: bool = True
    schema_identity: str = ""
    content_type: str = "text/plain"
    maximum_response_length: int = 4000


@dataclass(frozen=True)
class CompiledMainAgentResponseContract:
    contract: MainAgentResponseContract
    rendered: str
    fingerprint: str


def compile_main_agent_response_contract(
    raw: Mapping[str, Any],
) -> CompiledMainAgentResponseContract:
    unknown = set(raw) - _TASK_AUTHORITATIVE_FIELDS
    if unknown:
        raise ResponseContractValidationError(
            f"unsupported response-contract fields: {sorted(unknown)}"
        )
    # validate mode, bounded field counts/names, and length; sort lists for hashing
    # render only the normalized task contract; hash canonical JSON with SHA-256
```

Set strict, finite bounds: at most 32 fields per list, 128 characters per field, and maximum response length from 1 through 32,000.

- [ ] **Step 4: Put the contract ahead of lessons and moves**

Change the context compiler signature and order:

```python
def compile_main_agent_system(
    *,
    base_system: str,
    agent_name: str,
    response_contract_addon: str = "",
    learned_constraints_addon: str,
    skill_system_addon: str,
) -> str:
    system = f"{base_system}\nAgent name: {agent_name}"
    for addon in (
        response_contract_addon,
        learned_constraints_addon,
        skill_system_addon,
    ):
        if addon.strip():
            system = f"{system}\n\n{addon.strip()}"
    return system
```

Update the D-095 order test to assert:

```python
assert (
    system.index("BASE")
    < system.index("RESPONSE CONTRACT")
    < system.index("LEARNED CONSTRAINTS")
    < system.index("SKILLS")
)
```

- [ ] **Step 5: Run focused tests and verify GREEN**

Run:

```bash
backend/.venv/bin/pytest \
  backend/tests/test_adaptive_golden_eval_remediation.py \
  backend/tests/test_failure_lessons.py -q \
  -k "response_contract or context_order"
```

Expected: PASS.

## Task 2: Prompt-Role Audit and D-095 Baseline

**Files:**
- Create: `backend/app/services/main_agent_prompt_contract_audit_service.py`
- Create: `scripts/export_d096_probe_baseline.py`
- Test: `backend/tests/test_adaptive_golden_eval_remediation.py`
- Evidence: `.architect/d096_d095_probe_baseline.json`
- Evidence: `.architect/d096_prompt_provider_diagnosis.json`

**Interfaces:**
- Produces: `PromptAuditInput`, `PromptComponent`, `PromptContractAudit`, `audit_prompt_components`, `MainAgentPromptContractAuditService.audit_battle`, and `.audit_campaign`.
- The public result contains fingerprints and labels, never component text.

- [ ] **Step 1: Write classification tests**

Cover isolated, missing, ambiguous, conflicting, evaluator schema/rubric leaks, Truth Auditor schema leak, move conflict, learned-constraint conflict, message-role confusion, and output-mode mismatch.

```python
def test_evaluator_schema_leak_is_detected_without_returning_raw_prompt() -> None:
    result = audit_prompt_components(
        base_governance="main identity",
        response_contract=_json_answer_contract(),
        learned_constraints=(),
        selected_moves=(),
        task_text="Return the answer.",
        extra_components=(
            PromptAuditInput(
                role="system",
                component="evaluator_schema",
                content="completion_score instruction_following verdict",
            ),
        ),
        provider_output_mode="text",
    )
    assert result.decision == "evaluator_schema_leak"
    assert result.evaluator_content_present is True
    assert "completion_score" not in json.dumps(result.to_public_dict())
```

Add explicit conflict fixtures such as a JSON contract plus a move requiring YAML, and a plain-text contract plus a lesson requiring JSON.

- [ ] **Step 2: Run audit tests and verify RED**

Run:

```bash
backend/.venv/bin/pytest backend/tests/test_adaptive_golden_eval_remediation.py \
  -q -k "audit or leak or conflict or output_mode"
```

Expected: import failure for the missing audit service.

- [ ] **Step 3: Implement safe structured audit**

Use a fixed classification priority and hash every input component before building the public result. Keep raw content only in local variables.

```python
@dataclass(frozen=True)
class PromptComponent:
    role: str
    component: str
    fingerprint: str


@dataclass(frozen=True)
class PromptContractAudit:
    battle_id: str | None
    prompt_fingerprint: str
    message_roles: tuple[PromptComponent, ...]
    response_contract: dict[str, Any]
    evaluator_content_present: bool
    truth_auditor_content_present: bool
    conflicts: tuple[str, ...]
    classifications: tuple[str, ...]
    decision: str
```

Detect evaluator content by evaluator-only field clusters and explicit component identity. Do not flag a lone common word such as `score`.

- [ ] **Step 4: Reconstruct persisted battles read-only**

`audit_battle` must query tasks, latest attempt, retrieval events/lessons, `used_skill_ids_json`, skills, provider config, evaluation, truth audit, PECE evidence, and post-battle learning summaries. It must not update any table.

For historical rows with no machine-readable contract, return `missing_response_contract`; do not infer one from evaluator data.

- [ ] **Step 5: Implement the deterministic export script**

The script accepts explicit DB/output arguments and defaults to the D-096 paths:

```python
PROBE_PREFIXES = ("98f864c1", "2542d8b1", "24c9881c", "44756675")

parser.add_argument(
    "--sqlite-path",
    type=Path,
    default=REPO_ROOT / "backend" / "data" / "agentmon.sqlite",
)
parser.add_argument(
    "--output",
    type=Path,
    default=REPO_ROOT / ".architect" / "d096_d095_probe_baseline.json",
)
```

Open SQLite with `mode=ro`, resolve exactly one full ID per prefix, and write only the required safe evidence and hashes.

- [ ] **Step 6: Export and inspect the baseline**

Run:

```bash
backend/.venv/bin/python scripts/export_d096_probe_baseline.py
backend/.venv/bin/python -m json.tool \
  .architect/d096_d095_probe_baseline.json >/dev/null
```

Expected: four probes; formatting and simple_factual each have two; no raw hidden system prompt or credentials.

Record the already-proven constant-output provider result in `.architect/d096_prompt_provider_diagnosis.json`: main-role, user-only, and JSON-mode probes returned the same response fingerprint.

- [ ] **Step 7: Run focused tests and verify GREEN**

Run:

```bash
backend/.venv/bin/pytest backend/tests/test_adaptive_golden_eval_remediation.py \
  -q -k "audit or baseline or leak or conflict or output_mode"
```

Expected: PASS.

## Task 3: AgentLoop Contract Enforcement Without Output Rewriting

**Files:**
- Modify: `backend/app/services/agent_loop_service.py`
- Modify: `backend/app/services/main_agent_context_service.py`
- Test: `backend/tests/test_adaptive_golden_eval_remediation.py`
- Regression: `backend/tests/test_tasks.py`
- Regression: `backend/tests/test_failure_lessons.py`

**Interfaces:**
- Updates: `AgentLoopService.submit_task` with `response_contract: Mapping[str, Any] | None = None` and `require_response_contract: bool = False`.
- Updates: `_run_main_agent` with `response_contract_addon: str = ""`.
- Produces: `MainAgentPromptContractError` for critical pre-provider defects.

- [ ] **Step 1: Write failing AgentLoop tests**

Use a provider stub that captures messages and returns an invalid evaluator-shaped string. Assert contract ordering, evaluator isolation, missing required contract blocking, conflict blocking before provider invocation, and exact raw output persistence/evaluation.

```python
def test_raw_main_output_is_persisted_without_rewriting(client: TestClient) -> None:
    raw = '{"completion_score":20,"verdict":"good"}'
    provider = _capturing_provider(client, response=raw)
    result = asyncio.run(
        AgentLoopService(
            client.app.state.sqlite,
            client.app.state.kuzu,
            provider,
            config=client.app.state.config,
        ).submit_task(
            prompt="Return JSON with answer.",
            task_type="battle",
            difficulty="normal",
            domain="formatting",
            response_contract=_json_answer_contract(),
            require_response_contract=True,
        )
    )
    stored = client.app.state.sqlite.execute(
        "SELECT output FROM task_attempts WHERE task_id = ?", (result.task_id,)
    ).fetchone()
    assert result.output == raw
    assert stored["output"] == raw
```

- [ ] **Step 2: Verify RED**

Run:

```bash
backend/.venv/bin/pytest backend/tests/test_adaptive_golden_eval_remediation.py \
  -q -k "agent_loop or raw_main_output or provider_invocation"
```

Expected: signature/assertion failures.

- [ ] **Step 3: Compile and audit before provider invocation**

In `submit_task`, compile the optional contract before retrieval and provider invocation. Audit governance, compiled contract, retrieved lessons, and selected moves. Raise on any critical classification. Existing non-remediation calls remain valid when `require_response_contract=False`.

Pass only compiled contract text into `_run_main_agent`; never pass evaluator/evaluation contract data.

- [ ] **Step 4: Preserve raw output through the current pipeline**

Keep the existing direct assignment:

```python
main_output = self._run_main_agent(
    provider,
    prompt,
    agent,
    response_contract_addon=compiled_contract.rendered,
    skill_system_addon=skill_addon,
    learned_constraints_addon=learned_constraints_addon,
)
```

and persist/evaluate `main_output` directly. Add no parser or cleanup between generation, `task_attempts.output`, `_run_evaluator`, and `_run_truth_auditor`.

- [ ] **Step 5: Verify GREEN and regressions**

Run:

```bash
backend/.venv/bin/pytest \
  backend/tests/test_adaptive_golden_eval_remediation.py \
  backend/tests/test_failure_lessons.py \
  backend/tests/test_tasks.py -q
```

Expected: PASS.

## Task 4: Raw Behavior Metrics

**Files:**
- Create: `backend/app/services/remediation_behavior_metrics_service.py`
- Test: `backend/tests/test_adaptive_golden_eval_remediation.py`

**Interfaces:**
- Produces: `measure_formatting_behavior(raw_output, response_contract)`.
- Produces: `measure_factual_behavior(sqlite, task_id, evaluation_contract, trusted)`.
- Produces: `build_behavior_delta(baselines, waves)`.

- [ ] **Step 1: Write failing metric tests**

Cover evaluator-shaped output, valid JSON, missing fields, unexpected fields, extra prose, supported/unsupported claims, appropriate uncertainty, and refusal to calculate factual success from untrusted evidence.

```python
def test_evaluator_shape_is_measured_as_formatting_failure() -> None:
    metrics = measure_formatting_behavior(
        '{"completion_score":20,"instruction_following":15,"verdict":"good"}',
        _json_answer_contract(),
    )
    assert metrics["evaluator_shape_detected"] is True
    assert metrics["response_mode_correct"] is False
    assert metrics["unexpected_field_count"] == 3


def test_single_common_score_field_is_not_automatically_evaluator_shape() -> None:
    contract = _json_contract(required_fields=("score",))
    metrics = measure_formatting_behavior('{"score":7}', contract)
    assert metrics["evaluator_shape_detected"] is False
```

- [ ] **Step 2: Verify RED**

Run:

```bash
backend/.venv/bin/pytest backend/tests/test_adaptive_golden_eval_remediation.py \
  -q -k "formatting_metric or factual_metric or evaluator_shape or uncertainty"
```

Expected: import failure.

- [ ] **Step 3: Implement raw formatting metrics**

Parse only for measurement. Never return transformed output. For JSON, use `json.JSONDecoder.raw_decode` to distinguish one object from trailing prose. Evaluator shape requires at least two evaluator-only fields or one explicit evaluator structure outside the task contract.

- [ ] **Step 4: Implement trusted factual metrics**

Require trusted Task Evaluator and Truth Auditor PECE decisions before counting factual success. Derive unsupported claims from `truth_audits`, correctness from trusted evaluator evidence plus evaluation-contract expectations, and uncertainty from the truth audit and task policy.

- [ ] **Step 5: Verify GREEN**

Run the focused metric selection and expect PASS.

## Task 5: Typed Adaptive Policy and Phase-Tagged Curriculum

**Files:**
- Modify: `backend/app/remediation/policy.py`
- Modify: `backend/app/remediation/taxonomy/formatting.py`
- Modify: `backend/app/remediation/taxonomy/simple_factual.py`
- Modify: `backend/app/remediation/taxonomy/__init__.py`
- Modify: `backend/app/services/golden_eval_remediation_task_service.py`
- Test: `backend/tests/test_adaptive_golden_eval_remediation.py`
- Regression: `backend/tests/test_golden_eval_remediation.py`

**Interfaces:**
- Produces: `WavePolicy`, `AdaptiveRemediationPolicy`, `ADAPTIVE_REMEDIATION_POLICY`, `get_remediation_policy(version)`.
- Updates: `generate_tasks_for_gap` with `wave: str = "diagnostic"` and `excluded_fingerprints: frozenset[str] = frozenset()`.

- [ ] **Step 1: Write policy and curriculum tests**

Assert exact thresholds, 30-task cap, one retry, five foundation capabilities per category, transfer diversity, a joint formatting/factual transfer task, independently defined holdouts, and no overlap with `core-specialist@1`.

- [ ] **Step 2: Verify RED**

Run:

```bash
backend/.venv/bin/pytest backend/tests/test_adaptive_golden_eval_remediation.py \
  -q -k "adaptive_policy or curriculum or holdout or task_limit or retry_limit"
```

Expected: missing policy/phase fields.

- [ ] **Step 3: Add typed wave policy**

```python
@dataclass(frozen=True)
class WavePolicy:
    minimum_tasks_per_category: int
    minimum_trusted_successes_per_category: int
    minimum_trusted_success_ratio: float


@dataclass(frozen=True)
class AdaptiveRemediationPolicy:
    policy_version: str
    foundation: WavePolicy
    transfer: WavePolicy
    target_holdout: WavePolicy
    maximum_total_tasks: int = 30
    maximum_retries_per_wave: int = 1
    maximum_untrusted_results: int = 0
    maximum_critical_truth_failures: int = 0
    fresh_lesson_retrieval_required: bool = True
    fresh_agent_context_required: bool = True
    response_contract_audit_required: bool = True
```

Keep `DEFAULT_REMEDIATION_POLICY` unchanged for D-093 compatibility.

- [ ] **Step 4: Separate response and evaluation contracts in templates**

Each template gains:

```python
{
    "wave": "foundation",
    "response_contract": {
        "expected_output_mode": "json",
        "required_fields": ["answer"],
        "forbidden_fields": [
            "completion_score", "instruction_following", "factuality_score",
            "usefulness_score", "conciseness_score", "verdict",
            "hallucination_detected", "penalty_xp", "unsupported_claims",
        ],
        "allow_extra_prose": False,
        "schema_identity": "remediation.formatting.answer.v1",
        "content_type": "application/json",
        "maximum_response_length": 400,
    },
    "evaluation_contract": {
        "expected_total_min": 60,
        "expected_total_max": 100,
        "output_must_contain": ["answer"],
        "output_must_not_contain": ["completion_score", "verdict"],
    },
}
```

Do not place expected factual answers in `response_contract`.

- [ ] **Step 5: Generate only the requested wave**

Filter by wave, reject suite overlap and excluded prior fingerprints, persist `expected_output_contract_json` from `response_contract`, and retain evaluator expectations only in `evaluation_contract_json`.

- [ ] **Step 6: Verify GREEN and D-093 compatibility**

Run:

```bash
backend/.venv/bin/pytest \
  backend/tests/test_adaptive_golden_eval_remediation.py \
  backend/tests/test_golden_eval_remediation.py -q \
  -k "policy or curriculum or taxonomy or task"
```

Expected: PASS.

## Task 6: Adaptive Persistence and API Models

**Files:**
- Modify: `backend/app/schemas/sqlite_ddl.py`
- Modify: `backend/app/schemas/golden_eval_remediation.py`
- Modify: `backend/app/services/golden_eval_remediation_campaign_service.py`
- Test: `backend/tests/test_adaptive_golden_eval_remediation.py`
- Regression: `backend/tests/test_schema_completeness.py`
- Regression: `backend/tests/test_sqlite_consumer_column_audit.py`

**Interfaces:**
- Campaign columns: `current_wave`, `prompt_contract_status`, `response_contract_fingerprint`, `category_metrics_json`, `behavior_delta_json`, `provider_capability_decision`.
- Task columns: `wave`, `context_provenance_json`, `behavior_metrics_json`.

- [ ] **Step 1: Write migration and serialization tests**

Initialize both fresh and legacy in-memory schemas. Assert columns are added idempotently and row mappers expose parsed values with safe defaults.

- [ ] **Step 2: Verify RED**

Run schema-focused tests; expect missing columns.

- [ ] **Step 3: Add columns to create DDL and forward migrations**

Add the columns to both table definitions and `SQLITE_FORWARD_MIGRATIONS`, then add them to `SQLITE_LIVE_COLUMN_EXTENSIONS`.

Use JSON defaults:

```python
("golden_eval_remediation_campaigns", "category_metrics_json",
 "TEXT NOT NULL DEFAULT '{}'"),
("golden_eval_remediation_campaign_tasks", "context_provenance_json",
 "TEXT NOT NULL DEFAULT '{}'"),
```

- [ ] **Step 4: Extend row mappers and Pydantic models**

Expose `wave`, `context_provenance`, `behavior_metrics` on tasks and all D-096 campaign response fields. Add `policy_version: str = "ge-remediation-v1"` to the request while preserving existing behavior.

- [ ] **Step 5: Verify GREEN**

Run:

```bash
backend/.venv/bin/pytest \
  backend/tests/test_adaptive_golden_eval_remediation.py \
  backend/tests/test_schema_completeness.py \
  backend/tests/test_sqlite_consumer_column_audit.py -q
```

Expected: PASS.

## Task 7: Sequential Adaptive Campaign Orchestration

**Files:**
- Modify: `backend/app/services/golden_eval_remediation_campaign_service.py`
- Modify: `backend/app/services/golden_eval_remediation_task_service.py`
- Test: `backend/tests/test_adaptive_golden_eval_remediation.py`
- Regression: `backend/tests/test_golden_eval_remediation.py`
- Regression: `backend/tests/test_remediation_learning_effectiveness.py`

**Interfaces:**
- Produces: `_execute_adaptive_campaign`, `_run_wave`, `_compute_wave_progress`, `_decide_wave_advancement`, `_collect_task_provenance`.
- Updates: `default_async_battle_executor` passes `response_contract` and requires it.
- Existing D-093 path remains selected for `ge-remediation-v1`.

- [ ] **Step 1: Write failing wave-gate tests**

Use deterministic executors to prove:

- foundation success advances to transfer;
- foundation failure blocks transfer;
- transfer success advances to holdout;
- transfer failure blocks holdout;
- foundation/transfer alone never enable rerun;
- holdout success can enable rerun;
- holdout failure blocks rerun;
- untrusted and critical truth evidence block;
- incomplete tasks do not count;
- task/retry limits hold;
- fresh retrieval and distinct context are required;
- selected moves remain autonomous;
- provider limitation requires every prerequisite and is not claimed with prompt defects;
- strict live path stops at failed foundation as `blocked_no_behavior_delta`.

- [ ] **Step 2: Verify RED**

Run:

```bash
backend/.venv/bin/pytest backend/tests/test_adaptive_golden_eval_remediation.py \
  -q -k "advances or blocks or rerun or fresh or provider_capability"
```

Expected: adaptive policy unsupported.

- [ ] **Step 3: Branch by policy version without duplicating the campaign system**

In `_execute_locked_async`, retain the current D-093 implementation for `ge-remediation-v1`. For `adaptive-remediation-v1`, call one adaptive method using the same campaign ID, tables, gap service, task service, evaluator/truth classification, and Golden Eval dependency.

- [ ] **Step 4: Run one wave at a time**

For each wave:

1. generate only that wave;
2. insert accepted tasks without replacing prior rows;
3. execute sequentially;
4. compile and require each response contract;
5. retrieve lessons fresh through AgentLoop;
6. collect safe provenance and raw-response metrics;
7. compute trusted category progress;
8. retry at most once with new fingerprints;
9. advance only if both categories satisfy policy.

- [ ] **Step 5: Record provenance**

For each battle task, query and store:

```python
{
    "eligible_lesson_ids": ["lesson-formatting-v1"],
    "retrieved_lesson_ids": ["lesson-formatting-v1"],
    "retrieval_event_ids": ["retrieval-event-v1"],
    "response_contract_fingerprint": "sha256-contract",
    "context_fingerprint": "sha256-context",
    "selected_move_ids": [],
    "provider_id": "default_chat",
    "model_id": "local-model",
    "raw_response_fingerprint": "sha256-response",
    "task_evaluator_pece": "accepted",
    "truth_auditor_pece": "accepted",
}
```

Do not store raw hidden prompts or evaluator content in provenance.

- [ ] **Step 6: Make holdout the sole rerun gate**

Set `rerun_eligible=True` only when both categories have `holdout_satisfied`, zero untrusted results, zero critical truth failures, fresh lessons/context, and isolated prompt audits.

Invoke the existing D-091 service with the stored suite ID/version and new request ID. Assert suite fingerprint equality before and after.

- [ ] **Step 7: Add no-mutation proofs**

Snapshot and compare badge rows, XP remediation entries, skill/mastery state, evolution events, agent evolution stage, and avatar rows around the campaign.

- [ ] **Step 8: Verify GREEN and existing remediation tests**

Run:

```bash
backend/.venv/bin/pytest \
  backend/tests/test_adaptive_golden_eval_remediation.py \
  backend/tests/test_golden_eval_remediation.py \
  backend/tests/test_remediation_learning_effectiveness.py -q
```

Expected: PASS.

## Task 8: Read-Only Prompt Audit API and Adaptive CLI

**Files:**
- Modify: `backend/app/api/agent.py`
- Modify: `backend/app/schemas/golden_eval_remediation.py`
- Modify: `scripts/run_golden_eval_remediation.py`
- Modify: `backend/docs/SECTION_10_2_CONSUMER_AUDIT.md`
- Test: `backend/tests/test_adaptive_golden_eval_remediation.py`

**Interfaces:**
- Adds: `GET /api/agent/golden-eval-remediation-campaigns/{campaign_id}/prompt-contract-audit`.
- Adds CLI: `--policy {ge-remediation-v1,adaptive-remediation-v1}`.

- [ ] **Step 1: Write failing API/CLI tests**

Assert adaptive request selection, safe audit response, 404 behavior, no raw system/evaluator text, and unchanged old-policy defaults.

- [ ] **Step 2: Verify RED**

Run API/CLI-focused tests and expect missing route/argument failures.

- [ ] **Step 3: Wire policy selection**

Resolve `body.policy_version` through `get_remediation_policy`; reject unknown policy versions with HTTP 422. Pass the selected policy into the existing campaign service.

- [ ] **Step 4: Add the read-only route**

```python
@router.get(
    "/golden-eval-remediation-campaigns/{campaign_id}/prompt-contract-audit"
)
def get_golden_eval_remediation_prompt_contract_audit(
    campaign_id: str,
    sqlite: sqlite3.Connection = Depends(_sqlite),
) -> dict[str, Any]:
    result = MainAgentPromptContractAuditService(sqlite).audit_campaign(campaign_id)
    if result is None:
        raise HTTPException(
            status_code=404,
            detail=f"golden eval remediation campaign not found: {campaign_id}",
        )
    return result
```

- [ ] **Step 5: Extend the CLI**

Add `--policy`, default existing behavior, and set D-096 rerun request default only when adaptive:

```python
parser.add_argument(
    "--policy",
    choices=("ge-remediation-v1", "adaptive-remediation-v1"),
    default="ge-remediation-v1",
)
```

- [ ] **Step 6: Document SQLite consumers and verify GREEN**

Update the consumer audit for both new read-only services and campaign writes, then run focused API tests and the consumer audit tests.

## Task 9: Adaptive Learning Validation UI

**Files:**
- Modify: `frontend/src/lib/api.ts`
- Modify: `frontend/src/components/GoldenEvalRemediationPanel.tsx`
- Modify: `frontend/tests/battle-console.spec.ts`

**Interfaces:**
- Adds TypeScript fields matching backend responses.
- Adds an inspection-only `Adaptive Learning Validation` subsection.

- [ ] **Step 1: Extend the Playwright fixture and write failing assertions**

Add adaptive fields to the mocked campaign:

```typescript
policy_version: "adaptive-remediation-v1",
current_wave: "target_holdout",
prompt_contract_status: "isolated",
response_contract_fingerprint: "contract-fp",
category_metrics: {
  formatting: { evaluator_shape_detected: 0, response_mode_correct: 5 },
  simple_factual: { correct_claim_count: 4, unsupported_claim_count: 0 },
},
behavior_delta: {
  lesson_consumed: true,
  response_contract_followed: true,
  behavior_improved: true,
  holdout_passed: true,
},
provider_capability_decision: null,
```

Assert separate test IDs for current wave, foundation/transfer/holdout progress, lesson retrieval, contract status, evaluator shape, formatting trend, factual trend, consumption, improvement, provider blocker, and rerun eligibility.

Assert the full forbidden-label list is absent.

- [ ] **Step 2: Run Playwright and verify RED**

Start the existing test server or use the current Playwright web server configuration, then run:

```bash
cd frontend
npx playwright test tests/battle-console.spec.ts \
  -g "Adaptive Learning Validation"
```

Expected: missing heading/test IDs.

- [ ] **Step 3: Extend API types**

Add typed adaptive fields to `GoldenEvalRemediationCampaignDetail`. Keep optional fields for old campaigns.

- [ ] **Step 4: Render inspection-only states**

Inside the existing panel, add:

```tsx
<section data-testid="adaptive-learning-validation">
  <h4>Adaptive Learning Validation</h4>
  {/* current wave, wave progress, retrieval, contract, metrics, decisions */}
</section>
```

Render explicit values for:

- lesson consumed;
- response contract followed;
- behavior improved;
- holdout passed.

Do not add per-outcome controls. Keep only existing campaign start and refresh controls; disable the start/rerun path when the latest adaptive campaign is ineligible.

- [ ] **Step 5: Verify frontend GREEN**

Run:

```bash
cd frontend
npx playwright test tests/battle-console.spec.ts \
  -g "Golden Eval Remediation|Adaptive Learning Validation"
npm run build
```

Expected: focused Playwright PASS and production build PASS.

## Task 10: Full Regression, Live Campaign, and Evidence

**Files:**
- Evidence: `.architect/d096_live_campaign.json`
- Update: `.agent/CURRENT.md`
- Append: `.agent/OUTCOMES.md`
- Update if useful: `.agent/REPO_MAP.md`
- Append only if durable: `.agent/LEARNINGS.md`

**Interfaces:**
- No new interfaces.

- [ ] **Step 1: Run focused D-096 and historical remediation tests**

```bash
backend/.venv/bin/pytest \
  backend/tests/test_adaptive_golden_eval_remediation.py \
  backend/tests/test_golden_eval_remediation.py \
  backend/tests/test_remediation_learning_effectiveness.py \
  backend/tests/test_failure_lessons.py -q
```

Expected: PASS.

- [ ] **Step 2: Run all backend tests**

```bash
backend/.venv/bin/pytest backend/tests -q
```

Expected: PASS, including D-083 through D-095.

- [ ] **Step 3: Run navigation health**

```bash
python scripts/check_navigation_services.py
pytest scripts/test_check_navigation_services.py -q
```

Expected: both PASS.

- [ ] **Step 4: Run D-089 stability**

```bash
backend/.venv/bin/python \
  scripts/run_task_pipeline_stability_gate.py \
  --iterations 20
```

Expected: 20/20 PASS.

- [ ] **Step 5: Build frontend**

```bash
cd frontend && npm run build
```

Expected: PASS.

- [ ] **Step 6: Start a fresh production frontend**

Before starting, inspect existing terminals and do not duplicate a server on port 3023.

```bash
cd frontend
PORT=3023 npm run start
```

Run in the background and verify the server reaches ready state.

- [ ] **Step 7: Run required Playwright**

```bash
cd frontend
PLAYWRIGHT_BASE_URL=http://localhost:3023 \
npx playwright test tests/battle-console.spec.ts tests/moves.spec.ts
```

Expected: PASS.

- [ ] **Step 8: Execute the live adaptive campaign**

```bash
backend/.venv/bin/python \
  scripts/run_golden_eval_remediation.py \
  --source-run ger-2382975d7abb07b51195ebd1a9afd05d \
  --request-id d096-adaptive-remediation-1 \
  --policy adaptive-remediation-v1 \
  --rerun-request-id d096-remediation-rerun-1
```

Persist the command result to `.architect/d096_live_campaign.json` without altering the authoritative DB evidence.

Expected with the current constant-output provider: foundation completes with trusted failures, campaign stops as `blocked_no_behavior_delta`, transfer/holdout are not executed, `provider_capability_decision` is unset, and `rerun_eligible` is false.

- [ ] **Step 9: Inspect read-only APIs**

Inspect:

- campaign detail;
- learning trace;
- prompt-contract audit;
- evolution readiness;
- evolution signal integration audit;
- rerun detail only if unexpectedly but legitimately eligible.

Verify the prompt contract is isolated on new tasks and raw evaluator-shaped outputs remain unchanged.

- [ ] **Step 10: Run forbidden-control and prohibited-write scans**

```bash
rg -n -i \
  "mark improved|fix response|rewrite answer|count as pass|ignore evaluator shape|skip foundation|skip transfer|override holdout|change provider|force Golden Eval|grant badge|evolve now" \
  backend/app frontend/src

git diff -U0 | rg -n \
  "INSERT INTO.*badge|UPDATE.*badge|UPDATE skills.*mastered|INSERT INTO evolution_events|UPDATE agent_state.*evolution|INSERT INTO avatar|INSERT INTO xp_ledger.*remediation"
```

Expected: no D-096 prohibited behavior. Explain any pre-existing textual match.

- [ ] **Step 11: Inspect final repository state**

```bash
git status --short
git log --oneline -15
git diff --name-only
git diff --cached --name-only
```

Expected: D-095 remains `1a7aa48`; no staged files; local evidence/memory/database/savepoints remain uncommitted.

- [ ] **Step 12: Record directive outcome**

Compare against the D-096 acceptance criteria. Append the exact commands/results and live blocker to `.agent/OUTCOMES.md`, update `.agent/CURRENT.md`, update the repo map for new services, record a durable learning only if it saves future investigation, and call Mimir `memory_record_outcome`.
