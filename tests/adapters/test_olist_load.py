import sqlite3
import zipfile

import pytest

from opspilot.ingest.adapters.olist.load import OLIST_FILES, OlistMissing, load_olist, locate_olist

ROWS = {
    "olist_customers_dataset.csv": ['"customer_id","customer_unique_id","customer_zip_code_prefix","customer_city","customer_state"',
                                    '"c1","u1","01001","sao paulo","SP"', '"c2","u2","20000","rio de janeiro","RJ"'],
    "olist_geolocation_dataset.csv": ['"geolocation_zip_code_prefix","geolocation_lat","geolocation_lng","geolocation_city","geolocation_state"',
                                      '"01001",-23.5,-46.6,"sao paulo","SP"'],
    "olist_order_items_dataset.csv": ['"order_id","order_item_id","product_id","seller_id","shipping_limit_date","price","freight_value"',
                                      '"o1",1,"p1","s1","2018-08-30 10:00:00",58.90,13.29'],
    "olist_order_payments_dataset.csv": ['"order_id","payment_sequential","payment_type","payment_installments","payment_value"',
                                         '"o1",1,"credit_card",2,72.19'],
    "olist_order_reviews_dataset.csv": ['"review_id","order_id","review_score","review_comment_title","review_comment_message","review_creation_date","review_answer_timestamp"',
                                        '"r1","o1",4,,"good, thanks","2018-09-01 00:00:00","2018-09-02 10:00:00"'],
    "olist_orders_dataset.csv": ['"order_id","customer_id","order_status","order_purchase_timestamp","order_approved_at","order_delivered_carrier_date","order_delivered_customer_date","order_estimated_delivery_date"',
                                 '"o1","c1","delivered","2018-08-29 15:00:00","2018-08-29 15:20:00","2018-08-30 12:00:00","2018-09-03 18:00:00","2018-09-10 00:00:00"',
                                 '"o2","c2","canceled","2018-10-17 17:30:00",,,,"2018-11-01 00:00:00"'],
    "olist_products_dataset.csv": ['"product_id","product_category_name","product_name_lenght","product_description_lenght","product_photos_qty","product_weight_g","product_length_cm","product_height_cm","product_width_cm"',
                                   '"p1","perfumaria",40,287,1,225,16,10,14'],
    "olist_sellers_dataset.csv": ['"seller_id","seller_zip_code_prefix","seller_city","seller_state"', '"s1","13023","campinas","SP"'],
    "product_category_name_translation.csv": ["﻿product_category_name,product_category_name_english", "perfumaria,perfumery"],
}


def write_csvs(folder):
    folder.mkdir(parents=True, exist_ok=True)
    for name, lines in ROWS.items():
        (folder / name).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return folder


def test_locate_finds_the_csvs_in_the_folder(tmp_path):
    write_csvs(tmp_path)
    assert locate_olist(tmp_path) == tmp_path


def test_locate_unzips_a_downloaded_zip(tmp_path):
    src = write_csvs(tmp_path / "src")
    raw = tmp_path / "raw"
    raw.mkdir()
    with zipfile.ZipFile(raw / "archive.zip", "w") as z:
        for f in src.iterdir():
            z.write(f, f.name)
    found = locate_olist(raw)
    assert all((found / f).exists() for f in OLIST_FILES.values())


def test_missing_files_name_the_download_page_and_folder(tmp_path):
    with pytest.raises(OlistMissing) as exc:
        locate_olist(tmp_path)
    assert "kaggle.com" in str(exc.value) and str(tmp_path) in str(exc.value)


def test_load_creates_typed_tables_with_counts_and_no_geolocation(tmp_path):
    db = tmp_path / "company.sqlite"
    counts = load_olist(write_csvs(tmp_path / "csv"), db)
    assert counts == {"customers": 2, "orders": 2, "order_items": 1, "order_payments": 1, "order_reviews": 1,
                      "products": 1, "sellers": 1, "product_category_translation": 1}
    con = sqlite3.connect(db)
    assert "geolocation" not in {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
    price, installments = con.execute("select i.price, p.payment_installments from order_items i "
                                      "join order_payments p using (order_id)").fetchone()
    assert price == 58.9 and installments == 2
    assert con.execute("select order_approved_at from orders where order_id='o2'").fetchone() == (None,)
    assert con.execute("select product_category_name from product_category_translation").fetchone() == ("perfumaria",)
    assert con.execute("select review_comment_message from order_reviews").fetchone() == ("good, thanks",)
    indexed = {r[0] for r in con.execute("select tbl_name from sqlite_master where type='index'")}
    assert {"orders", "order_items", "order_payments", "order_reviews"} <= indexed


def test_reloading_replaces_rather_than_duplicates(tmp_path):
    db = tmp_path / "company.sqlite"
    csv = write_csvs(tmp_path / "csv")
    load_olist(csv, db)
    assert load_olist(csv, db)["orders"] == 2
