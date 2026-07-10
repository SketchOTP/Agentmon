# CURRENT.md

## Active directive
- ID: D-20260708-2105-origin-avatar-dual-write
- Project directive: D-040
- Goal: avatar_images dual-write in origin completion with SQLite+Kuzu transactional integrity
- Status: done
- Acceptance: met
- Touched files: origin_service.py, birth_certificate_service.py, kuzudb.py, test_origin.py
- Next action: none

## Repo facts needed now
- Mimir slug: agentmon
- Origin completion uses BEGIN IMMEDIATE + deferred birth cert commit + single Kuzu transaction
- Reusable helper: dual_write_avatar_image in kuzudb.py

## Last validation
- Command: .venv/bin/python -m pytest -q
- Result: 206 PASS

## Open blockers
- none
