"""D-035/D-036: Static §10.2 SQLite consumer column audit helpers."""

from __future__ import annotations

import ast
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from app.schemas.sqlite_ddl import (
    SECTION_10_2_SQLITE_TABLES,
    SECTION_10_2_TABLE_SPECS,
    SQLITE_LIVE_COLUMN_EXTENSIONS,
)

BACKEND_ROOT = Path(__file__).resolve().parents[1]
SCAN_ROOTS = (BACKEND_ROOT / "app", BACKEND_ROOT / "tests")

# Spec / DDL authoring — not a query consumer.
EXCLUDE_REL_PATHS = frozenset(
    {
        "app/schemas/sqlite_ddl.py",
    }
)

SECTION_10_2_TABLES = frozenset(SECTION_10_2_SQLITE_TABLES)

# Core §10.2 tables highlighted for risk notes (agents/tasks/skills/provider_configs).
CORE_SECTION_10_2_TABLES = frozenset({"agents", "tasks", "skills", "provider_configs"})

# D-037: minimum known raw-SQL consumers per core table (repo-relative paths).
# Only files with scannable SQL against that table; not an exhaustive consumer list.
CORE_TABLE_SERVICE_MANIFEST: dict[str, frozenset[str]] = {
    "agents": frozenset(
        {
            "app/services/agent_loop_service.py",
            "app/services/research_service.py",
            "app/services/xp_service.py",
            "app/api/agent.py",
            "tests/test_agent_summary.py",
        }
    ),
    "tasks": frozenset({"app/services/agent_loop_service.py"}),
    "skills": frozenset({"app/services/skill_lifecycle_service.py"}),
    "provider_configs": frozenset(
        {
            "app/services/provider_service.py",
        }
    ),
}

# D-036: previously omitted paths that must appear in the enforced inventory
# even when they only delegate SQL (golden.py) or were easy to miss in manual lists.
MUST_INCLUDE_CONSUMER_PATHS = frozenset(
    {
        "app/db/kuzudb.py",
        "app/api/audit_ledger.py",
        "app/api/golden.py",
        "tests/test_agent_summary.py",
    }
)

SQL_KEYWORDS = frozenset(
    {
        "select",
        "from",
        "where",
        "insert",
        "into",
        "update",
        "set",
        "delete",
        "join",
        "left",
        "right",
        "inner",
        "outer",
        "on",
        "and",
        "or",
        "not",
        "null",
        "is",
        "in",
        "as",
        "by",
        "order",
        "group",
        "having",
        "limit",
        "offset",
        "values",
        "create",
        "table",
        "if",
        "exists",
        "primary",
        "key",
        "default",
        "asc",
        "desc",
        "count",
        "case",
        "when",
        "then",
        "else",
        "end",
        "between",
        "like",
        "distinct",
        "all",
        "union",
        "with",
        "returning",
        "begin",
        "immediate",
        "commit",
        "rollback",
        "pragma",
        "trigger",
        "before",
        "after",
        "for",
        "each",
        "row",
        "raise",
        "abort",
        "ignore",
        "replace",
        "integer",
        "text",
        "real",
        "blob",
        "true",
        "false",
        "coalesce",
        "excluded",
        "conflict",
        "do",
        "foreign",
        "references",
        "check",
        "unique",
        "index",
        "sqlite_master",
        "type",
        "name",
        "sql",
        "tbl_name",
        "sum",
        "avg",
        "min",
        "max",
        "cast",
        "datetime",
        "strftime",
        "alter",
        "add",
        "column",
        "n",  # COUNT(*) AS n
    }
)

NON_SECTION_10_2_TABLES = frozenset(
    {
        "audit_log",
        "avatar_genomes",
        "avatar_images",
        "birth_certificates",
        "domain_badge_awards",
        "domain_badge_definitions",
        "golden_eval_competency_gaps",
        "golden_eval_remediation_campaign_tasks",
        "golden_eval_remediation_campaigns",
        "golden_eval_runs",
        "golden_fixtures",
        "origin_sessions",
        "provider_evaluator_confidence_evidence",
        "system_state",
    }
)

PROJECT_SQLITE_TABLES = SECTION_10_2_TABLES | NON_SECTION_10_2_TABLES

_TABLE_ALT = "|".join(re.escape(t) for t in sorted(SECTION_10_2_TABLES))
_PROJECT_ALT = "|".join(re.escape(t) for t in sorted(PROJECT_SQLITE_TABLES))

JOIN_RE = re.compile(
    rf"(?:FROM|JOIN)\s+({_TABLE_ALT})(?:\s+(?:AS\s+)?([a-z_][a-z0-9_]*))?",
    re.I,
)
PROJECT_TABLE_SQL_RE = re.compile(
    rf"\b(?:FROM|INTO|UPDATE|JOIN|DELETE\s+FROM)\s+({_PROJECT_ALT})\b",
    re.I,
)
QUALIFIED_RE = re.compile(r"\b([a-z_][a-z0-9_]*)\.([a-z_][a-z0-9_]*)\b", re.I)
IDENT_RE = re.compile(r"^[a-z_][a-z0-9_]*$", re.I)


@dataclass(frozen=True)
class ColumnRef:
    file: str
    line: int
    table: str
    column: str
    sql_snippet: str


@dataclass(frozen=True)
class AuditMismatch:
    file: str
    line: int
    table: str
    column: str
    sql_snippet: str


def allowed_columns(table: str) -> frozenset[str]:
    spec_cols = frozenset(SECTION_10_2_TABLE_SPECS[table]["columns"])
    live = frozenset(SQLITE_LIVE_COLUMN_EXTENSIONS.get(table, ()))
    return spec_cols | live


def iter_consumer_py_files() -> list[Path]:
    files: list[Path] = []
    for root in SCAN_ROOTS:
        for path in sorted(root.rglob("*.py")):
            rel = str(path.relative_to(BACKEND_ROOT))
            if rel in EXCLUDE_REL_PATHS:
                continue
            files.append(path)
    return files


def _looks_like_sql(value: str) -> bool:
    lower = value.lower()
    has_table = any(t in lower for t in PROJECT_SQLITE_TABLES)
    if not has_table:
        return False
    return any(
        kw in lower
        for kw in ("select", "insert", "update", "delete", "from", "join", "create table")
    )


def iter_sql_string_literals(path: Path) -> list[tuple[int, str]]:
    text = path.read_text(encoding="utf-8")
    chunks: list[tuple[int, str]] = []
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return chunks
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if _looks_like_sql(node.value):
                chunks.append((node.lineno or 0, node.value))
    return chunks


def file_references_project_sql(path: Path) -> bool:
    """True when a file contains SQL-ish literals targeting project SQLite tables."""
    for _lineno, sql in iter_sql_string_literals(path):
        if PROJECT_TABLE_SQL_RE.search(sql):
            return True
    return False


def discover_raw_sql_consumers() -> frozenset[str]:
    """Auto-discover relative paths under scan roots with raw project-table SQL."""
    found: set[str] = set()
    for path in iter_consumer_py_files():
        if file_references_project_sql(path):
            found.add(str(path.relative_to(BACKEND_ROOT)))
    return frozenset(found)


def enforced_consumer_inventory() -> frozenset[str]:
    """Discovered consumers ∪ must-include override (D-036)."""
    return discover_raw_sql_consumers() | MUST_INCLUDE_CONSUMER_PATHS


def _alias_map(sql: str) -> dict[str, str]:
    aliases: dict[str, str] = {}
    for match in JOIN_RE.finditer(sql):
        table = match.group(1).lower()
        alias = (match.group(2) or table).lower()
        if alias in SQL_KEYWORDS and alias != table:
            continue
        aliases[alias] = table
        aliases[table] = table
    return aliases


def _split_idents(blob: str) -> set[str]:
    cols: set[str] = set()
    for part in blob.split(","):
        token = part.strip().strip("`\"")
        if not token or token == "*":
            continue
        # strip aliases: "col AS alias" / "table.col"
        if " as " in token.lower():
            token = re.split(r"\s+as\s+", token, flags=re.I)[0].strip()
        token = token.split(".")[-1].strip()
        if IDENT_RE.match(token) and token.lower() not in SQL_KEYWORDS:
            cols.add(token.lower())
    return cols


def _insert_columns(sql: str, table: str) -> set[str]:
    match = re.search(
        rf"INSERT\s+INTO\s+{table}\s*\(([^)]+)\)",
        sql,
        re.I | re.S,
    )
    if not match:
        return set()
    return _split_idents(match.group(1))


def _update_columns(sql: str, table: str) -> set[str]:
    match = re.search(
        rf"UPDATE\s+{table}\s+SET\s+(.+?)(?:\s+WHERE|\s*$)",
        sql,
        re.I | re.S,
    )
    if not match:
        return set()
    cols: set[str] = set()
    for part in match.group(1).split(","):
        left = part.strip().split("=")[0].strip().strip("`\"")
        left = left.split(".")[-1]
        if left and IDENT_RE.match(left) and left.lower() not in SQL_KEYWORDS:
            cols.add(left.lower())
    return cols


def _has_join(sql: str) -> bool:
    return bool(re.search(r"\bJOIN\b", sql, re.I))


def _strip_parentheticals(text: str) -> str:
    """Remove nested `(...)` blobs so subquery WHERE columns are not attributed outer."""
    out = text
    while True:
        nxt = re.sub(r"\([^()]*\)", " ", out)
        if nxt == out:
            return nxt
        out = nxt


def _select_columns_for_table(sql: str, table: str) -> set[str]:
    """Bare SELECT list for single-table queries only (JOIN uses qualified aliases)."""
    if _has_join(sql):
        return set()
    match = re.search(
        rf"SELECT\s+(.+?)\s+FROM\s+{table}(?:\s+(?:AS\s+)?[a-z_][a-z0-9_]*)?(?:\s|$)",
        sql,
        re.I | re.S,
    )
    if not match:
        return set()
    return _split_idents(match.group(1))


def _where_columns_for_table(sql: str, table: str) -> set[str]:
    """Bare WHERE idents scoped to ``FROM/UPDATE table ... WHERE`` (not JOIN queries)."""
    if _has_join(sql):
        return set()
    cols: set[str] = set()
    patterns = (
        rf"\bFROM\s+{table}\b(?:\s+(?:AS\s+)?[a-z_][a-z0-9_]*)?\s+WHERE\s+"
        rf"(.+?)(?=\s+ORDER\b|\s+GROUP\b|\s+LIMIT\b|\s*$|\))",
        rf"\bUPDATE\s+{table}\b\s+SET\s+.+?\s+WHERE\s+"
        rf"(.+?)(?=\s*$)",
    )
    for pattern in patterns:
        for match in re.finditer(pattern, sql, re.I | re.S):
            where = _strip_parentheticals(match.group(1))
            for cm in re.finditer(
                r"\b([a-z_][a-z0-9_]*)\s*(?:=|!=|<>|IN|LIKE|IS)\b",
                where,
                re.I,
            ):
                name = cm.group(1).lower()
                if name not in SQL_KEYWORDS:
                    cols.add(name)
    return cols


def extract_section_10_2_column_refs(sql: str) -> set[tuple[str, str]]:
    """Return (table, column) pairs referenced in a SQL-ish string."""
    refs: set[tuple[str, str]] = set()
    aliases = _alias_map(sql)

    for table in SECTION_10_2_TABLES:
        refs |= {(table, col) for col in _insert_columns(sql, table)}
        refs |= {(table, col) for col in _update_columns(sql, table)}
        refs |= {(table, col) for col in _select_columns_for_table(sql, table)}
        refs |= {(table, col) for col in _where_columns_for_table(sql, table)}

    for match in QUALIFIED_RE.finditer(sql):
        alias, column = match.group(1).lower(), match.group(2).lower()
        if column in SQL_KEYWORDS or alias in SQL_KEYWORDS:
            continue
        table = aliases.get(alias)
        if table is not None:
            refs.add((table, column))

    return refs


def audit_consumer_files(
    file_filter: frozenset[str] | None = None,
) -> tuple[list[ColumnRef], list[AuditMismatch], dict[str, set[str]]]:
    """Walk consumer files; return refs, mismatches, and per-table consumer map."""
    refs: list[ColumnRef] = []
    mismatches: list[AuditMismatch] = []
    table_files: dict[str, set[str]] = defaultdict(set)
    inventory = file_filter if file_filter is not None else enforced_consumer_inventory()

    for path in iter_consumer_py_files():
        rel = str(path.relative_to(BACKEND_ROOT))
        if rel not in inventory:
            continue
        for lineno, sql in iter_sql_string_literals(path):
            for table, column in extract_section_10_2_column_refs(sql):
                table_files[table].add(rel)
                refs.append(
                    ColumnRef(
                        file=rel,
                        line=lineno,
                        table=table,
                        column=column,
                        sql_snippet=sql[:160].replace("\n", " "),
                    )
                )
                if column not in allowed_columns(table):
                    mismatches.append(
                        AuditMismatch(
                            file=rel,
                            line=lineno,
                            table=table,
                            column=column,
                            sql_snippet=sql[:160].replace("\n", " "),
                        )
                    )
            lower = sql.lower()
            for table in SECTION_10_2_TABLES:
                if re.search(rf"\b(?:from|into|update|join)\s+{table}\b", lower):
                    table_files[table].add(rel)

    return refs, mismatches, dict(table_files)


def per_file_section_10_2_columns() -> dict[str, dict[str, set[str]]]:
    """Map consumer file -> table -> columns referenced (alias-aware)."""
    refs, _mismatches, _table_files = audit_consumer_files()
    out: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    for ref in refs:
        out[ref.file][ref.table].add(ref.column)
    # include table mentions with only SELECT *
    _refs, _m, table_files = audit_consumer_files()
    for table, files in table_files.items():
        for path in files:
            out[path].setdefault(table, set())
    return {f: {t: set(cols) for t, cols in tables.items()} for f, tables in out.items()}


def grep_non_section_10_2_consumers() -> dict[str, set[str]]:
    """Map non-§10.2 tables to files that reference them in SQL-ish literals."""
    found: dict[str, set[str]] = defaultdict(set)
    for path in iter_consumer_py_files():
        rel = str(path.relative_to(BACKEND_ROOT))
        for _lineno, sql in iter_sql_string_literals(path):
            for table in NON_SECTION_10_2_TABLES:
                if re.search(rf"\b(?:from|into|update|join)\s+{table}\b", sql, re.I):
                    found[table].add(rel)
    return dict(found)
