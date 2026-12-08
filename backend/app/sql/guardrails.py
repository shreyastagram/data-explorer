"""SQL guardrails (app layer). The read-only ClickHouse user + grants + profile constraints are the second layer.

`UnsafeQuery`  → blocked outright, never retried (writes, DDL, multi-statement, non-exposed tables, table functions).
`InvalidQuery` → syntax/unknown column; the agent may ask the model to repair once.
"""
from __future__ import annotations

import sqlglot
from sqlglot import exp

from .catalog import ALLOWED_COLUMNS, ALLOWED_TABLES

DIALECT = "clickhouse"

FORBIDDEN_NODES = tuple(getattr(exp, n) for n in (
    "Insert", "Delete", "Update", "Drop", "Create", "Alter", "Command", "Merge", "TruncateTable", "Into",
    "Set", "Use", "Grant", "Revoke", "Kill", "Pragma", "Copy", "LoadData", "Describe",
) if hasattr(exp, n))

# Functions that reach outside the exposed tables or burn resources.
DENIED_FUNCTIONS = {
    "file", "url", "s3", "s3cluster", "gcs", "azureblobstorage", "hdfs", "remote", "remotesecure", "cluster",
    "clusterallreplicas", "input", "jdbc", "odbc", "mysql", "postgresql", "mongodb", "redis", "sqlite", "executable",
    "dictionary", "merge", "numbers", "numbers_mt", "zeros", "generaterandom", "sleep", "sleepeachrow", "throwif",
    "currentuser", "user", "version", "hostname", "getsetting", "getmacro", "dictget", "joinget", "filesystemavailable",
}


class GuardrailError(Exception):
    code = "guardrail"


class UnsafeQuery(GuardrailError):
    code = "unsafe_query"


class InvalidQuery(GuardrailError):
    code = "invalid_query"


def _function_name(node: exp.Expression) -> str:
    if isinstance(node, exp.Anonymous):
        return str(node.this).lower()
    return (node.sql_name() if isinstance(node, exp.Func) else "").lower()


def validate_sql(sql: str, max_rows: int) -> str:
    """Return a safe, LIMIT-enforced SQL string or raise GuardrailError."""
    sql = (sql or "").strip().rstrip(";").strip()
    if not sql:
        raise InvalidQuery("Empty query.")
    try:
        statements = [s for s in sqlglot.parse(sql, read=DIALECT) if s is not None]
    except sqlglot.errors.ParseError as e:
        raise InvalidQuery(f"SQL syntax error: {str(e).splitlines()[0]}") from e
    if len(statements) != 1:
        raise UnsafeQuery("Exactly one statement is allowed.")
    tree = statements[0]

    if not isinstance(tree, (exp.Select, exp.SetOperation)):
        raise UnsafeQuery(f"Only SELECT queries are allowed (got {tree.key.upper()}).")
    for node in tree.walk():
        if isinstance(node, FORBIDDEN_NODES):
            raise UnsafeQuery(f"Forbidden clause: {node.key.upper()}.")
    if any(s.args.get("settings") or s.args.get("format") for s in tree.find_all(exp.Select)):
        raise UnsafeQuery("SETTINGS/FORMAT clauses are not allowed.")

    for node in tree.find_all(exp.Func):
        if _function_name(node) in DENIED_FUNCTIONS:
            raise UnsafeQuery(f"Function {_function_name(node)}() is not allowed.")

    cte_names = {cte.alias_or_name for cte in tree.find_all(exp.CTE)}
    for table in tree.find_all(exp.Table):
        if not isinstance(table.this, exp.Identifier):
            raise UnsafeQuery("Table functions are not allowed.")
        if table.name in cte_names and not table.db:
            continue
        if (table.db and table.db.lower() != "taxi") or table.name not in ALLOWED_TABLES:
            raise UnsafeQuery(f"Table '{table.sql(dialect=DIALECT)}' is not exposed. Allowed: {sorted(ALLOWED_TABLES)}.")

    aliases = {a.alias for a in tree.find_all(exp.Alias)} | cte_names
    aliases |= {t.alias for t in tree.find_all(exp.Table) if t.alias}
    aliases |= {s.alias for s in tree.find_all(exp.Subquery) if s.alias}
    for cte in tree.find_all(exp.CTE):
        aliases |= {c.name for c in cte.args.get("alias").columns} if cte.args.get("alias") else set()
    lambda_params = {p.name for lam in tree.find_all(exp.Lambda) for p in lam.expressions}
    for col in tree.find_all(exp.Column):
        if col.name and col.name not in ALLOWED_COLUMNS | aliases | lambda_params:
            raise InvalidQuery(f"Unknown column '{col.name}'.")

    return _enforce_limit(tree, max_rows).sql(dialect=DIALECT)


def _enforce_limit(tree: exp.Expression, max_rows: int) -> exp.Expression:
    if isinstance(tree, exp.SetOperation):
        return exp.select("*").from_(tree.subquery("u")).limit(max_rows)
    limit = tree.args.get("limit")
    current = limit.expression if limit is not None else None
    if not (isinstance(current, exp.Literal) and current.is_int and int(current.this) <= max_rows):
        tree = tree.limit(max_rows, copy=False)
    return tree
