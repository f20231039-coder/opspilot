import sqlite3

from opspilot.ingest.adapters.synthetic.tenant_a import seed_tenant_a_synthetic
from opspilot.ingest.adapters.synthetic.tenant_b import seed_tenant_b


def orders_db(path):
    con = sqlite3.connect(path)
    con.execute("create table orders (order_id text, order_purchase_timestamp text)")
    con.executemany("insert into orders values (?, ?)", [("o1", "2018-08-29 15:00:00"), ("o2", "2018-10-17 17:30:00")])
    con.commit()
    con.close()
    return path


def dump(path):
    con = sqlite3.connect(path)
    names = sorted(r[0] for r in con.execute("select name from sqlite_master where type='table' and name like 'synthetic_%'"))
    return {n: con.execute(f"select * from {n} order by 1, 2").fetchall() for n in names}


def tables(path):
    con = sqlite3.connect(path)
    return {r[0] for r in con.execute("select name from sqlite_master where type='table'")}


def test_tenant_a_synthetic_tables_are_anchored_to_the_last_order(tmp_path):
    counts = seed_tenant_a_synthetic(orders_db(tmp_path / "a.sqlite"))
    assert set(counts) == {"synthetic_deployments", "synthetic_api_errors"} and all(counts.values())
    con = sqlite3.connect(tmp_path / "a.sqlite")
    latest = con.execute("select max(deployed_at) from synthetic_deployments").fetchone()[0]
    assert "2018-10-01" <= latest <= "2018-10-17 17:30:00"
    assert con.execute("select max(ts) from synthetic_api_errors").fetchone()[0] <= "2018-10-17 17:30:00"


def test_tenant_b_tables_are_bounded_and_use_fake_domains(tmp_path):
    counts = seed_tenant_b(tmp_path / "b.sqlite")
    assert set(counts) == {"synthetic_merchants", "synthetic_transactions", "synthetic_kyc_status"}
    assert 0 < counts["synthetic_transactions"] <= 50_000
    con = sqlite3.connect(tmp_path / "b.sqlite")
    emails = [r[0] for r in con.execute("select contact_email from synthetic_merchants")]
    assert emails and all(e.split("@")[1].startswith("example.") for e in emails)


def test_same_seed_gives_identical_rows(tmp_path):
    a1, a2 = orders_db(tmp_path / "a1.sqlite"), orders_db(tmp_path / "a2.sqlite")
    seed_tenant_a_synthetic(a1, seed=7)
    seed_tenant_a_synthetic(a2, seed=7)
    assert dump(a1) == dump(a2)
    seed_tenant_b(tmp_path / "b1.sqlite", seed=7)
    seed_tenant_b(tmp_path / "b2.sqlite", seed=7)
    assert dump(tmp_path / "b1.sqlite") == dump(tmp_path / "b2.sqlite")


def test_every_generated_table_is_labelled_synthetic(tmp_path):
    seed_tenant_a_synthetic(orders_db(tmp_path / "a.sqlite"))
    seed_tenant_b(tmp_path / "b.sqlite")
    assert tables(tmp_path / "a.sqlite") - {"orders"} == {t for t in tables(tmp_path / "a.sqlite") if t.startswith("synthetic_")}
    assert all(t.startswith("synthetic_") for t in tables(tmp_path / "b.sqlite"))


def test_seed_all_builds_both_company_databases(tmp_path):
    import importlib.util
    from pathlib import Path

    from test_olist_load import write_csvs

    spec = importlib.util.spec_from_file_location("seed_db", Path(__file__).parents[2] / "scripts" / "seed_db.py")
    seed_db = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(seed_db)
    write_csvs(tmp_path / "tenant_a" / "raw" / "olist")
    report = seed_db.seed_all(tmp_path)
    assert report["tenant_a"]["orders"] == 2 and report["tenant_a"]["synthetic_deployments"] > 0
    assert report["tenant_b"]["synthetic_merchants"] > 0
    assert (tmp_path / "tenant_a" / "company.sqlite").exists() and (tmp_path / "tenant_b" / "company.sqlite").exists()


def test_the_planted_bad_release_is_the_only_payments_deploy_near_it(tmp_path):
    from datetime import datetime, timedelta

    db = orders_db(tmp_path / "a.sqlite")
    seed_tenant_a_synthetic(db)
    con = sqlite3.connect(db)
    bad = datetime.fromisoformat(con.execute(
        "select deployed_at from synthetic_deployments where service='payments' and version='2.9.0'").fetchone()[0])
    near = con.execute("select version from synthetic_deployments where service='payments' and deployed_at between ? and ?",
                       ((bad - timedelta(hours=24)).isoformat(" "), (bad + timedelta(hours=24)).isoformat(" "))).fetchall()
    assert near == [("2.9.0",)]
