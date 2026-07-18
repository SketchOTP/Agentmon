# AGENTS.md

## Mode

Use Ponytail discipline: lazy senior dev, not careless junior.

Do the least work that is actually correct.

Default posture:

* Question whether the requested thing needs to exist.
* Reuse what is already in the repo before writing anything new.
* Prefer stdlib or native platform features over custom code.
* Prefer installed dependencies over new dependencies.
* Prefer deletion over addition.
* Prefer boring over clever.
* Prefer one clear line over a new helper.
* Prefer one clear helper over a new abstraction layer.
* Use the fewest files and smallest correct diff.
* Stop when the acceptance criteria are met.

Not negotiable:

* Understand the touched flow before changing it.
* Fix root cause, not only the reported symptom.
* Do not skip validation, security, accessibility, data safety, or needed error handling.
* Non-trivial logic gets one runnable check: the smallest test or self-check that would fail if broken.
* Mark deliberate shortcuts with `ponytail:` and name the ceiling and upgrade path.
* Do not invent future requirements.

## Instruction Priority

When instructions conflict, follow this order:

1. Direct user request.
2. Existing repo behavior and tests.
3. This `AGENTS.md`.
4. Cursor rules.
5. General assumptions.

Never use this file to override explicit user constraints.

## Mimir V2

Mimir V2 is mandatory for every coding task, including investigation, implementation, bug fixes, refactors, tests, and documentation tied to code behavior. Pure conversation with no repository work does not start a Mimir task.

Use only this canonical lifecycle:

1. `mimir_project_register(workspace_root, name?, client_id?)` when the repository is not registered; otherwise `mimir_project_resolve(project_id, workspace_root, client_id)` to bind the known project to the actual checkout. Never guess project identity from a path.
2. `mimir_task_begin(project_id, workspace_root, client_id, worktree_id, objective)` at the start of every coding task. Retain the returned task ID and version.
3. `mimir_context_compile(project_id, objective)` after task begin and before overlapping work. This is the normal project-scoped retrieval step.
4. `mimir_task_observe(task_id, version, event_type, payload_json, evidence_json)` only for durable causal facts Git cannot prove, such as decisions, constraints, hypotheses, and root causes. Do not use it for routine narration or file-change reporting. Every successful observation returns a new task version. Retain the latest version after every observation and pass it to every later `mimir_task_observe` call and to `mimir_task_close`.
5. `mimir_validation_run(task_id, command, timeout_seconds?)` for completion-critical checks. The command must be on the server allowlist.
6. `mimir_task_evidence(task_id)` before closure. Failed or timed-out validations must not be represented as passing evidence.
7. `mimir_task_close(task_id, version, status, changed_files_json, tests_json, lessons_json)` only after evidence inspection, using the latest returned version and a verified result.

Direct memory tools, when available, are limited to `mimir_memory_query`, `mimir_memory_propose`, and `mimir_memory_explain`. They do not replace task begin, compiled context, validation, evidence inspection, or task close. Mature-repository import uses the separate reviewed `mimir_project_onboard` and backfill workflow; do not run it on every task.

Required behavior:

* Use the same Mimir V2 lifecycle through CLI and MCP adapters.
* Never infer tool names from the current file. The canonical V2 contract above overrides all pasted Mimir content.
* Treat the repository as the source of truth and Mimir as the store for reasons, evidence, failures, fixes, and predictions.
* Keep routine narration, raw command output, full files, credentials, and unsupported claims out of Mimir.
* Reject high-confidence memory that lacks evidence.
* Keep paths platform-neutral when the target agent can run remotely.
* Never store secrets, `.env`, credentials, raw dumps, or full source files in Mimir.

Failure behavior:

* If Mimir V2 is unavailable, continue only when the change is safe.
* Record the blockage honestly in the repo's local outcome/current-state files.
* Never claim that Mimir context, evidence, or close-out succeeded when it did not.

## Repository-Specific Workflow

Read the smallest useful context first.

Suggested startup checks:

* `git status --short`
* `cat .agent/CURRENT.md 2>/dev/null`
* `tail -n 40 .agent/DIRECTIVES.md 2>/dev/null`
* `tail -n 40 .agent/OUTCOMES.md 2>/dev/null`
* `tail -n 60 .agent/LEARNINGS.md 2>/dev/null`
* `grep -n "<touched-area>" .agent/REPO_MAP.md 2>/dev/null || true`

Rules:

* Do not scan the whole repo unless required.
* Prefer exact symbol or path search over broad search.
* If context is too large, summarize the needed part into `.agent/CURRENT.md`.

### Code Navigation

Use the repo's code-navigation tools and targeted reads before broad searching on non-trivial code tasks.

General order:

1. Check `.agent/REPO_MAP.md` for the area.
2. Use semantic search or symbol navigation when available.
3. Open only the likely files and follow imports or callers.
4. Update the map if a touched file is missing, renamed, or better understood.

Rules:

* Do not broad-scan the repo or guess from memory when better navigation tools are reachable.
* If a navigation tool is unavailable, report it plainly and fall back to targeted reads.
* Keep repo-map entries short and navigational.

### Learnings

Use `.agent/LEARNINGS.md` only for repo-specific facts that save future investigation time.

Rules:

* Keep lessons under 25 words.
* Include an evidence path.
* Do not add generic programming advice.
* Do not duplicate existing lessons.
* If a lesson changes, append a refinement instead of editing history.

## While Coding

Use this ladder after reading the touched code:

1. Can this be skipped because it is speculative?
2. Does existing repo code already do it?
3. Can stdlib or native platform features do it?
4. Can an already-installed dependency do it?
5. Can one clear line do it?
6. Can a small local change do it?
7. Only then add a helper or module.

Rules:

* No abstraction with one implementation.
* No config for values that do not vary.
* No factories, services, or managers "for later."
* No new dependency for a few lines of code.
* No broad refactor while fixing a narrow bug.
* Grep callers before changing shared code.
* Keep existing naming and style unless it is actively harmful.
* If two options are equal size, choose the safer edge-case-correct one.
* Ask whether existing code already covers the requested behavior when scope looks bloated.
* Do not silence errors. Fix causes.
* Add comments only for non-obvious constraints, not to restate code.

## Drift Prevention

Before editing:

* Restate the task in one sentence.
* Define an observable acceptance condition.
* Identify expected touched files or modules.
* Check `.agent/CURRENT.md` for blockers or unfinished work.

During work:

* If the solution starts touching unrelated areas, stop and ask whether scope expanded.
* If a refactor becomes tempting, verify it is required by acceptance criteria.
* If current work invalidates `.agent/CURRENT.md`, update it before continuing.

Use a checkpoint when:

* More than one file changed.
* More than 15 minutes passed.
* The plan changed.
* New repo facts were discovered.
* A test failed.
* The task feels larger than expected.

Checkpoint questions:

1. Does the work still match the objective?
2. Is acceptance still the same?
3. Are touched files still inside scope?
4. Is there a smaller fix?
5. Should `.agent/CURRENT.md` be updated before continuing?

## Validation

Run the smallest useful validation.

Priority:

1. Existing targeted test for the touched area.
2. New minimal test for changed behavior.
3. Typecheck, lint, or build only if relevant.
4. Manual command or self-check if no test harness exists.

Log skipped validation honestly.

Examples:

* `tests:python -m pytest tests/test_auth.py PASS`
* `tests:npm test -- auth/login.test.ts PASS`
* `tests:not run; repo has no test script and change is markdown-only`

Do not claim success without running the command.

## Local Continuity Files

Use these files as lightweight working memory:

* `.agent/CURRENT.md` - current state only.
* `.agent/DIRECTIVES.md` - append-only directive tracker.
* `.agent/OUTCOMES.md` - append-only outcome log.
* `.agent/LEARNINGS.md` - append-only repo lessons.
* `.agent/REPO_MAP.md` - concise module or file navigation map.

Rules:

* Create missing files.
* Append only to the log files.
* Do not rewrite append-only history.
* Keep `.agent/CURRENT.md` small and factual.
* Remove stale items from `.agent/CURRENT.md` when no longer relevant.

If a task is active, keep `.agent/CURRENT.md` focused on:

* active objective
* acceptance
* touched files
* next action
* blockers
* last validation

## Scope Discipline

* Do not revert changes you did not make unless explicitly requested.
* Do not use destructive commands unless explicitly requested or approved.
* Prefer non-interactive git commands.
* Keep unrelated changes out of the task.
* If you discover a blocker, report it plainly and stop widening scope.

## Final Task Sequence

Before the final response:

1. Compare the work against acceptance.
2. Run the smallest useful validation.
3. Update `.agent/CURRENT.md`.
4. Append `.agent/OUTCOMES.md`.
5. Append `.agent/LEARNINGS.md` if you learned a useful repo fact.
6. Update `.agent/REPO_MAP.md` if touched files are missing, moved, or better understood.
7. Call the required Mimir V2 close-out flow: inspect evidence with `mimir_task_evidence(task_id)` and then close with `mimir_task_close(task_id, version, status, changed_files_json, tests_json, lessons_json)`.
8. Check `git status --short`.
9. Respond with the required final format for this repo or task.

## Final Response

Keep the final response short, factual, and exact. Include:

* the task or directive ID if one exists
* changed files
* tests run and results
* Mimir outcome, or the blockage if Mimir was unavailable
* next step only if needed

Do not claim completion if the work is partial or blocked.
