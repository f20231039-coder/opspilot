"""Load the Olist CSVs into a tenant's SQLite company database.

The dataset is downloaded by hand from Kaggle (no Kaggle token) into data/<tenant>/raw/olist/;
a zip there is unpacked on first use. Geolocation is left out (large and not needed).
"""

import csv
import sqlite3
import zipfile
from pathlib import Path

OLIST_URL = "https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce"

OLIST_FILES = {
    "customers": "olist_customers_dataset.csv",
    "geolocation": "olist_geolocation_dataset.csv",
    "order_items": "olist_order_items_dataset.csv",
    "order_payments": "olist_order_payments_dataset.csv",
    "order_reviews": "olist_order_reviews_dataset.csv",
    "orders": "olist_orders_dataset.csv",
    "products": "olist_products_dataset.csv",
    "sellers": "olist_sellers_dataset.csv",
    "product_category_translation": "product_category_name_translation.csv",
}

# Column types; every other column is TEXT. Timestamps stay ISO text ("YYYY-MM-DD HH:MM:SS").
_TYPES = {
    "order_item_id": "INTEGER", "price": "REAL", "freight_value": "REAL",
    "payment_sequential": "INTEGER", "payment_installments": "INTEGER", "payment_value": "REAL",
    "review_score": "INTEGER",
    "product_name_lenght": "INTEGER", "product_description_lenght": "INTEGER", "product_photos_qty": "INTEGER",
    "product_weight_g": "REAL", "product_length_cm": "REAL", "product_height_cm": "REAL", "product_width_cm": "REAL",
}
_INDEXES = {
    "customers": ["customer_id"], "orders": ["order_id", "customer_id", "order_purchase_timestamp"],
    "order_items": ["order_id", "product_id", "seller_id"], "order_payments": ["order_id"],
    "order_reviews": ["order_id"], "products": ["product_id"], "sellers": ["seller_id"],
    "product_category_translation": ["product_category_name"],
}
LOADED = [t for t in OLIST_FILES if t != "geolocation"]


class OlistMissing(FileNotFoundError):
    pass


def locate_olist(raw_dir: Path) -> Path:
    """The folder holding all Olist CSVs: raw_dir itself, or a zip in it unpacked to raw_dir/csv."""
    raw_dir = Path(raw_dir)
    needed = set(OLIST_FILES.values())
    for folder in (raw_dir, raw_dir / "csv"):
        if folder.is_dir() and needed <= {p.name for p in folder.iterdir()}:
            return folder
    for archive in sorted(raw_dir.glob("*.zip")):
        with zipfile.ZipFile(archive) as z:
            members = [m for m in z.namelist() if Path(m).name in needed]
            if {Path(m).name for m in members} == needed:
                target = raw_dir / "csv"
                target.mkdir(exist_ok=True)
                for m in members:
                    (target / Path(m).name).write_bytes(z.read(m))
                return target
    missing = sorted(needed - ({p.name for p in raw_dir.iterdir()} if raw_dir.is_dir() else set()))
    raise OlistMissing(f"Olist CSVs not found in {raw_dir} (missing: {', '.join(missing)}). Download the dataset "
                       f"zip from {OLIST_URL} by hand and put it in {raw_dir}.")


def _value(raw: str, kind: str):
    if raw == "":
        return None
    if kind == "INTEGER":
        return int(float(raw))
    if kind == "REAL":
        return float(raw)
    return raw


def load_olist(csv_dir: Path, db_path: Path) -> dict[str, int]:
    """(Re)create the Olist tables in db_path; returns row counts per table."""
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db_path)
    counts = {}
    try:
        for table in LOADED:
            with open(Path(csv_dir) / OLIST_FILES[table], encoding="utf-8-sig", newline="") as f:
                reader = csv.reader(f)
                header = next(reader)
                kinds = [_TYPES.get(c, "TEXT") for c in header]
                con.execute(f'DROP TABLE IF EXISTS "{table}"')
                con.execute(f'CREATE TABLE "{table}" ({", ".join(f"{c} {k}" for c, k in zip(header, kinds))})')
                insert = f'INSERT INTO "{table}" VALUES ({", ".join("?" * len(header))})'
                n = 0
                batch = []
                for row in reader:
                    batch.append([_value(v, k) for v, k in zip(row, kinds)])
                    if len(batch) == 5000:
                        con.executemany(insert, batch)
                        n += len(batch)
                        batch = []
                con.executemany(insert, batch)
                counts[table] = n + len(batch)
            for col in _INDEXES.get(table, []):
                con.execute(f'CREATE INDEX IF NOT EXISTS "ix_{table}_{col}" ON "{table}" ({col})')
        con.commit()
    finally:
        con.close()
    return counts
