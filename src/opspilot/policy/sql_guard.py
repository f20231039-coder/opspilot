"""Read-only SQL for model-written queries.

check_sql accepts exactly one SELECT (plain, WITH, UNION/INTERSECT/EXCEPT) over allowlisted tables,
with only known functions, and enforces a LIMIT. run_select then runs it on a read-only connection
with a timeout, so even SQL that slipped past the guard cannot write or run forever.
"""

import sqlite3
import time
from pathlib import Path

import sqlglot
from pydantic import BaseModel
from sqlglot import exp
from sqlglot.errors import ParseError
from sqlglot.optimizer.scope import traverse_scope

_QUERY = (exp.Select, exp.SetOperation)
_FORBIDDEN = (exp.Insert, exp.Update, exp.Delete, exp.Drop, exp.Create, exp.Alter, exp.Command, exp.Pragma,
              exp.Attach, exp.Detach, exp.Merge, exp.TruncateTable)


# SQLite functions sqlglot does not model (parsed as Anonymous) that are safe in a read-only SELECT.
# Anything else unknown is rejected (load_extension, readfile, writefile, fts3_tokenizer, sqlite_*...).
SAFE_FUNCTIONS = {
    "date", "time", "datetime", "julianday", "strftime", "unixepoch", "timediff",
    "printf", "format", "iif", "ifnull", "nullif", "coalesce", "instr", "substr", "substring", "trim", "ltrim",
    "rtrim", "replace", "lower", "upper", "length", "abs", "round", "total", "group_concat", "typeof", "char",
    "unicode", "hex", "quote", "likely", "unlikely", "min", "max", "avg", "sum", "count",
}


class SqlRejected(ValueError):
    """The SQL is not a single safe SELECT over the allowed tables."""


class SqlTimeout(TimeoutError):
    pass


class Rows(BaseModel):
    columns: list[str]
    rows: list[list]
    truncated: bool


def _parse(sql: str) -> exp.Expression:
    try:
        statements = [s for s in sqlglot.parse(sql, read="sqlite") if s is not None]
    except ParseError as exc:
        raise SqlRejected(f"could not parse the SQL: {exc}") from exc
    if len(statements) != 1:
        raise SqlRejected(f"expected exactly one statement, got {len(statements)}")
    return statements[0]


def check_sql(sql: str, *, allowed_tables: set[str], max_limit: int) -> str:
    """The query as safe SQL with LIMIT <= max_limit; raises SqlRejected otherwise."""
    tree = _parse(sql)
    if not isinstance(tree, _QUERY):
        raise SqlRejected(f"only SELECT queries are allowed, not {tree.key.upper()}")
    if bad := next(tree.find_all(*_FORBIDDEN), None):
        raise SqlRejected(f"{bad.key.upper()} is not allowed inside a query")
    for fn in tree.find_all(exp.Anonymous):
        if fn.name.lower() not in SAFE_FUNCTIONS:
            raise SqlRejected(f"function {fn.name}() is not allowed")
    allowed = {t.lower() for t in allowed_tables}

    def refuse(table: exp.Table):
        raise SqlRejected(f"table {table.sql(dialect='sqlite')} is not available; allowed: {', '.join(sorted(allowed))}")
    for table in tree.find_all(exp.Table):
        if table.db or table.catalog:
            refuse(table)
    # Resolve every name in its own scope: a CTE only covers references inside the query that defines it,
    # so "WITH secret AS (...)" in a subquery cannot make a real table named secret readable elsewhere.
    try:
        scopes = list(traverse_scope(tree))
    except Exception as exc:
        raise SqlRejected(f"could not resolve the query's tables: {exc}") from exc
    for scope in scopes:
        for source in scope.sources.values():
            if isinstance(source, exp.Table) and source.name.lower() not in allowed:
                refuse(source)
    limit = tree.args.get("limit")
    value = limit.expression if isinstance(limit, exp.Limit) else None
    if not (isinstance(value, exp.Literal) and value.is_int and int(value.this) <= max_limit):
        tree = tree.limit(max_limit, copy=False)
    return tree.sql(dialect="sqlite")


def run_select(db_path: Path, sql: str, *, timeout_s: float, max_rows: int | None = None) -> Rows:
    """Run one query on a read-only connection; aborts after timeout_s."""
    con = sqlite3.connect(f"file:{Path(db_path).as_posix()}?mode=ro", uri=True)
    deadline = time.monotonic() + timeout_s
    con.set_progress_handler(lambda: int(time.monotonic() > deadline), 10_000)
    try:
        cur = con.execute(sql)
        fetched = cur.fetchmany(max_rows + 1) if max_rows is not None else cur.fetchall()
    except sqlite3.OperationalError as exc:
        if "interrupted" in str(exc):
            raise SqlTimeout(f"query exceeded {timeout_s} s") from exc
        if "readonly" in str(exc) or "read-only" in str(exc):
            raise SqlRejected("the company database is read-only") from exc
        raise SqlRejected(str(exc)) from exc
    finally:
        con.close()
    truncated = max_rows is not None and len(fetched) > max_rows
    rows = [list(r) for r in (fetched[:max_rows] if max_rows is not None else fetched)]
    return Rows(columns=[d[0] for d in cur.description or []], rows=rows, truncated=truncated)
