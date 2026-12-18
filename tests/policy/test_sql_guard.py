import sqlite3

import pytest

from opspilot.policy.sql_guard import Rows, SqlRejected, SqlTimeout, check_sql, run_select

ALLOWED = {"orders", "order_items"}


def ok(sql, limit=200):
    return check_sql(sql, allowed_tables=ALLOWED, max_limit=limit)


def rejected(sql):
    with pytest.raises(SqlRejected) as exc:
        ok(sql)
    return str(exc.value)


@pytest.mark.parametrize("sql", [
    "INSERT INTO orders VALUES (1)",
    "UPDATE orders SET order_status = 'x'",
    "DELETE FROM orders",
    "DROP TABLE orders",
    "CREATE TABLE t (a)",
    "ALTER TABLE orders ADD COLUMN x",
    "REPLACE INTO orders VALUES (1)",
])
def test_writes_and_ddl_are_rejected(sql):
    rejected(sql)


def test_stacked_statements_are_rejected():
    assert "one" in rejected("SELECT 1; DROP TABLE orders").lower()


def test_a_second_statement_hidden_after_a_comment_is_rejected():
    rejected("SELECT * FROM orders -- harmless\n; DELETE FROM orders")
    rejected("SELECT * FROM orders /* ; */ ; DROP TABLE orders")


@pytest.mark.parametrize("sql", [
    "PRAGMA table_info(orders)",
    "ATTACH DATABASE 'x.db' AS x",
    "SELECT load_extension('evil')",
    "SELECT * FROM orders WHERE load_extension('evil') IS NULL",
    "VACUUM",
])
def test_pragma_attach_and_extensions_are_rejected(sql):
    rejected(sql)


@pytest.mark.parametrize("sql", [
    "SELECT * FROM customers",
    "SELECT * FROM sqlite_master",
    "SELECT * FROM orders WHERE customer_id IN (SELECT customer_id FROM customers)",
    "WITH c AS (SELECT * FROM customers) SELECT * FROM c",
    "SELECT * FROM orders o JOIN customers c ON o.customer_id = c.customer_id",
    "SELECT * FROM main.customers",
])
def test_tables_outside_the_allowlist_are_rejected_anywhere(sql):
    assert "customers" in rejected(sql) or "sqlite_master" in rejected(sql)


def test_a_cte_over_allowed_tables_is_allowed():
    out = ok("WITH t AS (SELECT order_id FROM orders) SELECT * FROM t")
    assert out.upper().startswith("WITH") and "LIMIT 200" in out.upper()


def test_missing_limit_is_added_and_big_limits_are_capped():
    assert ok("SELECT * FROM orders").upper().endswith("LIMIT 200")
    assert "LIMIT 200" in ok("SELECT * FROM orders LIMIT 10000").upper()
    assert "LIMIT 5" in ok("SELECT * FROM orders LIMIT 5").upper()
    assert "LIMIT 200" in ok("SELECT order_id FROM orders UNION SELECT order_id FROM order_items").upper()


def test_unparseable_sql_is_rejected():
    rejected("SELEC * FORM orders")
    rejected("")


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "c.sqlite"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE orders (order_id TEXT, n INTEGER)")
    con.executemany("INSERT INTO orders VALUES (?, ?)", [(f"o{i}", i) for i in range(10)])
    con.commit()
    con.close()
    return path


def test_run_select_returns_columns_rows_and_truncation(db):
    r = run_select(db, "SELECT order_id, n FROM orders ORDER BY n", timeout_s=5, max_rows=3)
    assert isinstance(r, Rows) and r.columns == ["order_id", "n"]
    assert r.rows == [["o0", 0], ["o1", 1], ["o2", 2]] and r.truncated


def test_a_pathological_query_times_out(db):
    slow = ("WITH RECURSIVE r(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM r) "
            "SELECT count(*) FROM r")
    with pytest.raises(SqlTimeout):
        run_select(db, slow, timeout_s=0.5)


def test_the_connection_is_read_only_even_if_the_guard_is_bypassed(db):
    with pytest.raises(SqlRejected):
        run_select(db, "DELETE FROM orders", timeout_s=5)
    assert run_select(db, "SELECT count(*) FROM orders", timeout_s=5).rows == [[10]]


def test_sqlite_date_and_text_functions_are_allowed():
    for sql in ("SELECT datetime(order_id, '+24 hours') FROM orders",
                "SELECT julianday('now') - julianday(order_id) FROM orders",
                "SELECT strftime('%Y-%m', order_id), printf('%d', 1), iif(1, 2, 3), ifnull(NULL, 1) FROM orders",
                "SELECT group_concat(order_id, ',') FROM orders"):
        assert ok(sql)


@pytest.mark.parametrize("fn", ["load_extension('x')", "readfile('/etc/passwd')", "writefile('x', 'y')",
                                "fts3_tokenizer('simple')", "sqlite_offset(order_id)"])
def test_dangerous_or_unknown_functions_stay_rejected(fn):
    assert "not allowed" in rejected(f"SELECT {fn} FROM orders")
