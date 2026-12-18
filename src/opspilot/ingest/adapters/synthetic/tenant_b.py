"""Kestrel Pay's synthetic company database: merchants, their KYC status and wallet transactions.

Every name and email is fake (Faker; email domains under example.*). Dates are relative to a fixed
anchor so the same seed always produces the same rows.
"""

import random
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

from faker import Faker

ANCHOR = datetime(2026, 11, 30, 23, 0, 0)
FMT = "%Y-%m-%d %H:%M:%S"
CATEGORIES = ["grocery", "electronics", "fuel", "pharmacy", "restaurants", "travel", "education", "utilities"]
DOMAINS = ["example.com", "example.org", "example.net"]
MERCHANTS = 400
TRANSACTIONS = 20_000


def seed_tenant_b(db_path: Path, *, seed: int = 42) -> dict[str, int]:
    rng = random.Random(seed)
    fake = Faker("en_IN")
    fake.seed_instance(seed)
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db_path)
    try:
        for t in ("synthetic_merchants", "synthetic_kyc_status", "synthetic_transactions"):
            con.execute(f"DROP TABLE IF EXISTS {t}")
        con.execute("CREATE TABLE synthetic_merchants (merchant_id TEXT PRIMARY KEY, name TEXT, category TEXT, "
                    "city TEXT, contact_email TEXT, onboarded_at TEXT, risk_tier TEXT)")
        con.execute("CREATE TABLE synthetic_kyc_status (merchant_id TEXT PRIMARY KEY, kyc_type TEXT, status TEXT, "
                    "last_reviewed TEXT, next_review_due TEXT)")
        con.execute("CREATE TABLE synthetic_transactions (txn_id TEXT PRIMARY KEY, merchant_id TEXT, ts TEXT, "
                    "amount_inr REAL, method TEXT, wallet_kyc TEXT, status TEXT)")
        merchants, kyc = [], []
        for i in range(1, MERCHANTS + 1):
            mid = f"M{i:05d}"
            onboarded = ANCHOR - timedelta(days=rng.randint(30, 900))
            name = fake.company()
            handle = "".join(ch for ch in name.lower() if ch.isalnum())[:16] or f"merchant{i}"
            merchants.append((mid, name, rng.choice(CATEGORIES), fake.city(), f"{handle}@{rng.choice(DOMAINS)}",
                              onboarded.strftime(FMT), rng.choices(["low", "medium", "high"], [6, 3, 1])[0]))
            reviewed = onboarded + timedelta(days=rng.randint(0, max(1, (ANCHOR - onboarded).days)))
            status = rng.choices(["verified", "pending", "expired", "rejected"], [75, 12, 10, 3])[0]
            kyc.append((mid, rng.choices(["full", "small"], [7, 3])[0], status, reviewed.strftime(FMT),
                        (reviewed + timedelta(days=365)).strftime(FMT)))
        con.executemany("INSERT INTO synthetic_merchants VALUES (?, ?, ?, ?, ?, ?, ?)", merchants)
        con.executemany("INSERT INTO synthetic_kyc_status VALUES (?, ?, ?, ?, ?)", kyc)
        txns = []
        for i in range(1, TRANSACTIONS + 1):
            m = merchants[rng.randrange(MERCHANTS)][0]
            ts = ANCHOR - timedelta(minutes=rng.randint(0, 90 * 24 * 60))
            wallet = rng.choices(["full", "small"], [6, 4])[0]
            amount = round(rng.lognormvariate(6.2, 1.0), 2)
            status = rng.choices(["success", "failed", "reversed"], [93, 5, 2])[0]
            txns.append((f"T{i:07d}", m, ts.strftime(FMT), amount, rng.choice(["wallet", "upi", "card"]), wallet, status))
        con.executemany("INSERT INTO synthetic_transactions VALUES (?, ?, ?, ?, ?, ?, ?)", txns)
        con.execute("CREATE INDEX IF NOT EXISTS ix_synthetic_transactions_merchant ON synthetic_transactions (merchant_id)")
        con.execute("CREATE INDEX IF NOT EXISTS ix_synthetic_transactions_ts ON synthetic_transactions (ts)")
        con.commit()
        return {"synthetic_merchants": len(merchants), "synthetic_transactions": len(txns),
                "synthetic_kyc_status": len(kyc)}
    finally:
        con.close()
