# Schema change scope (core tables & §10.2 SQLite)

Any directive or PR that touches **core tables** (`agents`, `tasks`, `skills`, `provider_configs`) or **§10.2 SQLite columns** must derive its file scope from the audit artifacts — not from a manually shortened `filesLikelyInvolved` list alone.

## Authoritative sources

| Source | Role |
|--------|------|
| `backend/docs/SECTION_10_2_CONSUMER_AUDIT.md` | Full enforced consumer inventory, per-table column refs, mismatch summary |
| `backend/tests/sqlite_consumer_audit_helpers.py` → `CORE_TABLE_SERVICE_MANIFEST` | Minimum verified raw-SQL consumers per core table |
| `backend/tests/sqlite_consumer_audit_helpers.py` → `MUST_INCLUDE_CONSUMER_PATHS` | Delegate / easy-to-miss paths unioned into enforcement |
| `backend/app/schemas/sqlite_ddl.py` → `SECTION_10_2_TABLE_SPECS` | Canonical column dictionary |

For core-table work, start with **Core table service consumers** in `SECTION_10_2_CONSUMER_AUDIT.md` and cross-check `CORE_TABLE_SERVICE_MANIFEST`. For broader §10.2 column changes, use the full per-table consumer map in the same artifact.

## How the audit artifact is produced

1. **Helpers:** `backend/tests/sqlite_consumer_audit_helpers.py` AST-walks `backend/app/` and `backend/tests/` for SQL string literals, auto-discovers consumers (`discover_raw_sql_consumers()`), and validates column tokens against `SECTION_10_2_TABLE_SPECS` + live extensions.
2. **Regression gate:** `backend/tests/test_sqlite_consumer_column_audit.py` — fails on column mismatches, missing must-include paths, undocumented enforced consumers, or manifest paths absent from discovery.
3. **Regenerate doc:** After inventory or manifest changes, refresh `SECTION_10_2_CONSUMER_AUDIT.md` from audit output (run the test module, copy enforced inventory / per-table maps / mismatch counts) and commit the updated artifact so `test_enforced_inventory_is_documented_in_audit_artifact` stays green.

```bash
cd backend && .venv/bin/python -m pytest tests/test_sqlite_consumer_column_audit.py -q
```

**Residual risk:** dynamically built SQL strings are not statically scannable; treat manifest + audit as necessary but not sufficient for those call sites.
