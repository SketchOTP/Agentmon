# D-118 Production Release Convergence Plan

> **For agentic workers:** Use subagent-driven-development or executing-plans task-by-task. Steps use checkbox syntax.

**Goal:** Qualify AgentMon `v1.0.0-rc.1` with evidence-backed Master Brief dispositions; tag `v1.0.0` only after D-117 terminal disposition and all P0/P1 gates.

**Architecture:** Deterministic `ProductionReleaseReadinessService` aggregates a frozen release contract, evidence records, and blocker register. No model decides release readiness. D-117 deployment `erpd-d048060bd00daaadff54ebd3` must not be replaced, duplicated, extended, or fake-validated.

**Tech Stack:** FastAPI, SQLite, Kuzu, Next.js, Playwright, pytest, pathlib packaging.

## Global Constraints

- Source checkpoint before D-118: `632eff7`
- Do not disturb active D-117 deployment/authorization
- Permanent exact-response authority remains unauthorized until Path A
- Path D (still active) → final tag blocked (`AGENTMON_V1_BLOCKED_D117_PENDING`); RC may qualify
- Never commit `.agent/*`, `.architect/*`, savepoints, sqlite, credentials
- Evidence over file existence; no silent deferrals

---

## Task 1: Freeze release contract + models

**Files:**
- Create: `.agent/AGENTMON_V1_RELEASE_CONTRACT.md`
- Create: `backend/app/production_release/{__init__,models,contract,readiness}.py`
- Create: `backend/app/schemas/production_release.py`
- Test: `backend/tests/test_production_release_readiness.py`

- [ ] Seed `ReleaseRequirement@1` inventory from Master Brief §1–33
- [ ] Define ReleaseEvidence/Blocker/Disposition/Candidate/Decision models
- [ ] Load contract deterministically; refuse validated-from-path-alone
- [ ] Commit message: `D-118 add release contract and coverage audit`

## Task 2: Master-brief coverage audit + blockers

**Files:**
- Create: `.architect/d118_master_brief_coverage.{json,md}` (uncommitted)
- Create: `.architect/d118_release_audit/` package (uncommitted)
- Update: readiness service blocker aggregation

- [ ] Classify each requirement: validated / implemented_unvalidated / partial / missing / …
- [ ] Register P0/P1/P2/P3 blockers; no severity downgrade for green decision

## Task 3: Close P0 backup/restore + recovery drill

**Files:**
- Create: `backend/app/services/backup_restore_service.py`
- Create: `backend/app/api/backup.py` + UI `/backup-restore`
- Create: `scripts/run_backup_restore_release_drill.py`
- Test: `backend/tests/test_backup_restore.py`

- [ ] Create backup with manifest+checksums (exclude secrets)
- [ ] Restore to new data dir; verify identity/XP/skills/avatar
- [ ] Failed restore = P0

## Task 4: Core E2E + provider + brain gates

**Files:**
- Create: `scripts/run_agentmon_v1_end_to_end.py`
- Create: `scripts/run_provider_release_matrix.py`
- Create: `scripts/run_brain_integrity_gate.py`

- [ ] Ordinary lifecycle proofs without inserting final fixture state
- [ ] Provider degradation matrix fail-closed
- [ ] SQLite authoritative; Kuzu repairable

## Task 5: Packaging, clean install, docs, UI completion

**Files:**
- Create: `scripts/build_release_artifacts.py`, `scripts/run_clean_install_smoke.py`
- Create: `docs/INSTALL_*.md`, `QUICK_START`, `USER_GUIDE`, …, `RELEASE_NOTES_v1.0.0.md`
- Replace placeholder pages for required routes

- [ ] Windows + Linux clean install smoke
- [ ] Docs match product; no fake features

## Task 6: Readiness UI + soak + human acceptance + RC

**Files:**
- Create: Production Readiness panel + API routes under `/api/agent/production-release-*`
- Create: `scripts/run_agentmon_release_soak.py` (8h)
- Create: human acceptance checklist evidence

- [ ] Full pytest; stability 50/50; full Playwright retries=0
- [ ] Qualify `v1.0.0-rc.1`; tag `v1.0.0` only after D-117 disposition + all gates
