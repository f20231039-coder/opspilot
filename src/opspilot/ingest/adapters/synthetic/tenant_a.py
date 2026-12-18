"""Orbit Labs' synthetic engineering data next to the Olist tables: deployments and API errors.

Anchored to DEMO_NOW = the latest Olist order timestamp, so "the last two weeks" means the same thing
in both. One planted incident: a payments deploy followed by a 5xx spike on its checkout endpoint.
"""

import random
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

SERVICES = {
    "checkout": ["/cart", "/checkout"],
    "payments": ["/payments/authorize", "/payments/capture"],
    "catalog": ["/products", "/search"],
    "shipping": ["/quotes", "/tracking"],
    "reviews": ["/reviews"],
}
DEPLOYERS = ["ana.souza", "bruno.lima", "carla.mendes", "diego.rocha", "elisa.prado"]
ERROR_TYPES = {400: "validation_error", 404: "not_found", 429: "rate_limited", 500: "internal_error",
               502: "bad_gateway", 503: "unavailable", 504: "timeout"}
FMT = "%Y-%m-%d %H:%M:%S"


def demo_now(con: sqlite3.Connection) -> datetime:
    return datetime.strptime(con.execute("SELECT max(order_purchase_timestamp) FROM orders").fetchone()[0], FMT)


def seed_tenant_a_synthetic(db_path: Path, *, seed: int = 42) -> dict[str, int]:
    rng = random.Random(seed)
    con = sqlite3.connect(db_path)
    try:
        now = demo_now(con).replace(minute=0, second=0)
        con.execute("DROP TABLE IF EXISTS synthetic_deployments")
        con.execute("DROP TABLE IF EXISTS synthetic_api_errors")
        con.execute("CREATE TABLE synthetic_deployments (deploy_id TEXT PRIMARY KEY, service TEXT, version TEXT, "
                    "deployed_at TEXT, deployer TEXT)")
        con.execute("CREATE TABLE synthetic_api_errors (ts TEXT, service TEXT, endpoint TEXT, status_code INTEGER, "
                    "error_type TEXT, count INTEGER)")
        incident_at = now - timedelta(days=3, hours=4)
        quiet = (incident_at - timedelta(hours=24), incident_at + timedelta(hours=24))
        deploys = []
        for service in SERVICES:
            minor, patch = rng.randint(1, 4), 0
            t = now - timedelta(days=60)
            while True:
                t += timedelta(hours=rng.randint(30, 120))
                if t >= now - timedelta(hours=6):
                    break
                if service == "payments" and quiet[0] <= t <= quiet[1]:
                    continue  # keep the bad release the only payments deploy near the incident
                patch += 1
                deploys.append((service, f"2.{minor}.{patch}", t, rng.choice(DEPLOYERS)))
        deploys.append(("payments", "2.9.0", incident_at, "diego.rocha"))  # the planted bad release
        deploys.sort(key=lambda d: (d[2], d[0]))
        con.executemany("INSERT INTO synthetic_deployments VALUES (?, ?, ?, ?, ?)",
                        [(f"dep-{i:04d}", s, v, t.strftime(FMT), who) for i, (s, v, t, who) in enumerate(deploys, 1)])
        errors = []
        for h in range(14 * 24):
            ts = now - timedelta(hours=14 * 24 - h)
            for service, endpoints in SERVICES.items():
                for endpoint in endpoints:
                    for code in (400, 404, 429, 500, 502, 503, 504):
                        base = {400: 6, 404: 3, 429: 1}.get(code, 0.4)
                        n = sum(rng.random() < base / 8 for _ in range(8)) if base < 8 else rng.randint(2, 10)
                        spike = service == "payments" and endpoint == "/payments/authorize" and code in (500, 502)
                        if spike and incident_at <= ts <= incident_at + timedelta(hours=20):
                            n += rng.randint(40, 90)
                        if n:
                            errors.append((ts.strftime(FMT), service, endpoint, code, ERROR_TYPES[code], n))
        con.executemany("INSERT INTO synthetic_api_errors VALUES (?, ?, ?, ?, ?, ?)", errors)
        con.execute("CREATE INDEX IF NOT EXISTS ix_synthetic_api_errors_ts ON synthetic_api_errors (ts)")
        con.commit()
        return {"synthetic_deployments": len(deploys), "synthetic_api_errors": len(errors)}
    finally:
        con.close()
