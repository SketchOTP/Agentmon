# D-096 Adaptive Remediation Design

## Goal

Diagnose the evaluator-shaped D-095 responses, isolate Main Agent response contracts from evaluator instructions, and extend the existing Golden Eval remediation campaign through governed foundation, transfer, and target-holdout waves.

## Confirmed Baseline

- Repository HEAD is D-095 commit `1a7aa48`.
- The authoritative database is `backend/data/agentmon.sqlite`.
- The four D-095 probes resolve to:
  - `98f864c1-a6c1-4073-9292-e08c7675a21b`
  - `2542d8b1-20f6-40ef-986a-8f89973a5a52`
  - `24c9881c-b03d-4309-ba7e-886eadbbcd4d`
  - `44756675-5db4-4f98-a903-0c4c29f4b758`
- All four retrieved the expected category lesson and produced the same evaluator-shaped JSON.
- Canonical remediation tasks persist `expected_output_contract_json`, but the campaign executor sends only prompt, domain, and difficulty to `AgentLoopService`.
- Main Agent prompt construction currently contains base governance, learned constraints, selected moves, and the user task. It does not receive the persisted task response contract.
- The live provider on port 1234 is a long-running Python stub advertising `stub-model`. Main-role, user-only, and native JSON-mode probes all returned the same evaluator/truth/unknown payload. It ignores message content and output mode.

## Chosen Architecture

Extend the existing remediation campaign vertically. Do not add a second campaign system or encode all adaptive state in opaque outcome payloads.

### Response Contract Boundary

Add `main_agent_response_contract_service.py` with typed task-authoritative input and deterministic compilation.

Accepted inputs are limited to:

- expected output mode;
- required and optional fields;
- forbidden fields;
- extra-prose policy;
- task schema identity;
- content type;
- maximum response length.

Evaluator schemas, rubrics, hidden expected answers, Golden Eval answers, and evaluator examples are rejected as inputs.

The compiler returns bounded rendered text plus a stable fingerprint. It never repairs model output.

### Prompt Contract Audit

Add read-only `main_agent_prompt_contract_audit_service.py`.

The service consumes structured prompt components, role metadata, provider output mode, selected lessons, selected moves, and task contract metadata. It returns fingerprints, component roles, classifications, conflicts, and a decision without returning or persisting raw hidden system prompts.

It supports all D-096 classifications. Critical classification precedence is:

1. evaluator or Truth Auditor leakage;
2. message-role confusion;
3. missing, ambiguous, or conflicting response contract;
4. move or learned-constraint conflict;
5. output-mode mismatch;
6. isolated;
7. limited only after campaign evidence satisfies the provider-capability prerequisites.

Historical D-095 audits reconstruct deterministic prompt components from persisted task, agent, retrieval, move, provider, evaluation, and learning evidence. Any unavailable historical field is marked unavailable rather than invented.

### Context Ordering and Invocation

`AgentLoopService.submit_task` receives an optional typed response contract. Existing callers remain compatible.

The Main Agent logical order becomes:

1. immutable identity and governance;
2. task response contract;
3. relevant learned constraints;
4. selected moves;
5. user task.

The contract outranks lessons and moves. Governance remains immutable. Any critical contradiction blocks before provider invocation.

The exact Main Agent output is persisted, evaluated, truth-audited, measured, and learned from. No extraction, field deletion, JSON repair, insertion, or factual rewrite is allowed.

## Adaptive Campaign

Reuse `GoldenEvalRemediationCampaignService`, the current campaign and task tables, taxonomy generation, AgentLoop execution, Task Evaluator, Truth Auditor, PECE, lesson retrieval, and D-091 Golden Eval execution.

### Persistence

Forward-migrate existing campaign rows with:

- current wave;
- prompt-contract status;
- response-contract fingerprint;
- category metrics JSON;
- behavior delta JSON;
- provider-capability decision.

Forward-migrate existing task rows with:

- wave;
- bounded context provenance JSON;
- behavior metrics JSON.

The provenance payload records eligible/retrieved lesson IDs, retrieval event IDs, response-contract and context fingerprints, selected move IDs, provider/model identity, raw response fingerprint, and Task Evaluator/Truth Auditor PECE references.

Existing evaluation and truth tables remain authoritative.

### Typed Policy

Add `adaptive-remediation-v1` to the existing policy registry.

- Foundation: minimum 4 tasks, 3 trusted successes, ratio 0.75 per category.
- Transfer: minimum 4 tasks, 3 trusted successes, ratio 0.75 per category.
- Target holdout: minimum 5 tasks, 4 trusted successes, ratio 0.80 per category.
- Maximum 30 total tasks.
- Maximum one retry per wave.
- Zero untrusted results.
- Zero critical truth failures.
- Fresh lesson retrieval, fresh context, and response-contract audit are mandatory.

Policy values are not lowered after failures.

### Wave Execution

Generate and execute foundation tasks sequentially. Generate transfer only after both category foundation gates pass. Generate target holdout only after both transfer gates pass.

Retries may add independent variants within the task limit; they cannot replace or erase prior outcomes.

The selected strict policy interpretation resolves the provider-proof contradiction:

- if foundation fails under the current constant-output provider, stop at `blocked_no_behavior_delta`;
- do not run transfer diagnostically;
- do not claim `blocked_provider_capability`;
- do not execute Golden Eval.

Provider capability remains reachable only in a future execution where foundation advances and all listed prerequisites, including transfer attempts and unsatisfied holdout, are present.

### Curriculum

Extend the existing taxonomy with phase-tagged, deterministic, non-overlapping templates.

Formatting foundation covers exact text, exact JSON, required fields, prohibited prose, and mode distinction. Factual foundation covers supplied-evidence extraction, unsupported-claim rejection, required uncertainty, contradiction resolution, and concise answers.

Transfer uses new fields, structures, wording, distracting context, unfamiliar domains, mixed support, contradictions, partial evidence, and at least one joint factual-plus-formatting task.

Holdout templates are independently defined, unseen before execution, target difficulty, differently worded, cross-domain, and overlap-checked against `core-specialist@1` and prior campaign tasks.

## Metrics and Decisions

Formatting metrics are computed from raw response plus task contract:

- response mode correct;
- evaluator metadata absent;
- valid JSON;
- required-field coverage;
- unexpected-field count;
- extra-prose count;
- formatting-error count;
- evaluator-shape detected.

Evaluator shape detection uses contract context and evaluator-only field clusters; a common field name alone is not sufficient.

Factual metrics derive only from trusted evaluation and truth evidence:

- supported, unsupported, correct, and incorrect claim counts;
- uncertainty used when required;
- direct answer present;
- truth-audit severity.

Behavior delta compares D-093, D-095, foundation, transfer, and holdout using behavioral metrics only. XP, lesson count, retrieval count, token count, and response length are provenance, not improvement.

Wave decisions use the D-096 vocabulary. Incomplete or untrusted tasks never count. Prompt defects, untrusted evidence, and critical truth failures block advancement.

Only both-category target-holdout success sets rerun eligibility and invokes unchanged `core-specialist@1` with request ID `d096-remediation-rerun-1`. The original score-50 run and suite fingerprint remain preserved. No badge, special XP, skill transition, evolution event, stage change, or avatar mutation occurs.

## API and UI

Extend existing campaign responses and add:

`GET /api/agent/golden-eval-remediation-campaigns/{campaign_id}/prompt-contract-audit`

The endpoint is read-only and redacts raw hidden prompt and evaluator content.

Extend `GoldenEvalRemediationPanel` with Adaptive Learning Validation showing wave progress, retrieval, contract status, evaluator-shape detection, formatting/factual trends, prompt conflicts, provider decision, and rerun eligibility.

The UI distinguishes lesson consumption, contract following, behavior improvement, and holdout success. It provides no controls to rewrite, override, skip, force, award, evolve, or change provider.

## Validation

Use test-first development for prompt classification, contract compilation, raw-output preservation, metrics, wave gates, provenance, capability prerequisites, unchanged rerun semantics, and prohibited mutations.

Add focused frontend assertions for the adaptive panel and forbidden controls.

Run:

- focused red/green tests during implementation;
- full backend tests;
- frontend production build;
- navigation health and its tests;
- D-089 stability 20/20;
- fresh production frontend on port 3023;
- required Playwright files;
- live adaptive campaign;
- read-only API inspections;
- forbidden-control and prohibited-write scans.

The expected live result with the current stub is `blocked_no_behavior_delta` at foundation, with no provider-limitation claim and no Golden Eval rerun.

## Scope Guard

Do not change provider/model configuration, benchmark suites or thresholds, PECE policy, skill lifecycle, memory directly, XP policy, badges, evolution, stages, or avatars. Preserve the D-095 database and backup. Keep `.agent`, `.architect`, savepoints, and databases uncommitted.
