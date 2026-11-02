# Iteration 21: Upload History 'Date Range' (order_date_min/max) + backfill
import os
import io
import sys
import asyncio
import base64
from datetime import datetime, timezone

import pytest
import requests
import pandas as pd
from pymongo import MongoClient
from dotenv import load_dotenv

sys.path.insert(0, "/app/backend")
load_dotenv("/app/backend/.env")
load_dotenv("/app/frontend/.env")

BASE = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
ADMIN = ("amazon.marketplace@ambiance-sticker.com", "Stickers2026!")

CREATED = []  # upload ids to undo


@pytest.fixture(scope="module")
def H():
    r = requests.post(f"{BASE}/api/auth/login", json={"email": ADMIN[0], "password": ADMIN[1]}, timeout=15)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture(scope="module")
def mongo():
    c = MongoClient(os.environ["MONGO_URL"])
    return c[os.environ["DB_NAME"]]


@pytest.fixture(scope="module", autouse=True)
def cleanup(H, mongo):
    yield
    if os.environ.get("KEEP_I21"):
        return
    for uid in CREATED:
        requests.delete(f"{BASE}/api/uploads/{uid}", headers=H, timeout=20)
    mongo.uploads.delete_many({"filename": {"$regex": "^TEST_I21"}})
    mongo.orders.delete_many({"order_id": {"$regex": "^TEST_I21"}})


def _xlsx(df):
    b = io.BytesIO()
    df.to_excel(b, index=False, engine="openpyxl")
    return b.getvalue()


def ce_csv(dates):
    s = "Order.ChannelOrderNo;Line.MerchantProductNo;Line.LineTotalInclVat;Line.Quantity;Order.ChannelName;Order.OrderDate\n"
    for i, d in enumerate(dates):
        s += f"TEST_I21_CE_{i}_{d.replace(' ', '').replace(':', '')};TEST_I21_SKU;10.00;1;BOL.COM;{d}\n"
    return s.encode()


def beezup_xlsx(dates):
    return _xlsx(pd.DataFrame([{
        "MarketPlace": "CDiscount", "Order_MarketPlaceOrderId": f"TEST_I21_BZ_{i}",
        "OrderItem_MerchantProductId": "TEST_I21_SKU", "OrderItem_TotalPrice": 10,
        "OrderItem_Quantity": 1, "Order_PurchaseUtcDate": d, "Order_CurrencyCode": "EUR",
    } for i, d in enumerate(dates)]))


def aweb_xlsx(dates):
    return _xlsx(pd.DataFrame([{
        "Numéro commande": f"TEST_I21_AW_{i}", "Date": d, "Statut": "Livré",
        "Méthode de paiement": "Carte", "Produit : référence": "TEST_I21_SKU",
        "Produit : quantité": 1, "Produit : total prix TTC": 10,
    } for i, d in enumerate(dates)]))


def aedit_xlsx(dates):
    return _xlsx(pd.DataFrame([{
        "PO": f"TEST_I21_AE_{i}", "ASIN": f"B0TESTI21{i}", "Model Number": "TEST_I21_SKU",
        "Window start": d, "Window end": d, "Expected date": d,
        "Quantity Requested": 1, "Expected Quantity": 1, "Unit Cost": 5, "Currency": "EUR",
    } for i, d in enumerate(dates)]))


def upload(H, fname, content, source):
    r = requests.post(f"{BASE}/api/uploads/orders", headers=H, files={"file": (fname, content)},
                      data={"source": source}, timeout=60)
    assert r.status_code == 200, r.text
    hist = requests.get(f"{BASE}/api/uploads/history", headers=H, timeout=15).json()
    me = [x for x in hist if x["filename"] == fname]
    assert me
    CREATED.append(me[0]["id"])
    return me[0], r.json()


# Upload stores order_date_min/max for each parser
@pytest.mark.parametrize("fname,builder,source,dates,exp", [
    ("TEST_I21_same_month.csv", ce_csv, "channelengine", ["2026-10-15", "2026-10-01", "2026-10-31"], ("2026-10-01", "2026-10-31")),
    ("TEST_I21_diff_month.xlsx", beezup_xlsx, "beezup", ["2026-09-15", "2026-10-10"], ("2026-09-15", "2026-10-10")),
    ("TEST_I21_diff_year.xlsx", aweb_xlsx, "ambiance_web", ["20/12/2025", "05/01/2026"], ("2025-12-20", "2026-01-05")),
    ("TEST_I21_single.xlsx", aedit_xlsx, "amazon_edit", ["2026-10-15", "2026-10-15"], ("2026-10-15", "2026-10-15")),
    ("TEST_I21_nodate.csv", ce_csv, "channelengine", ["garbage"], (None, None)),
    ("TEST_I21_auto.csv", ce_csv, "auto", ["2026-03-02 10:00:00", "2026-02-28 23:00:00"], ("2026-02-28", "2026-03-02")),
])
def test_upload_stores_date_range(H, mongo, fname, builder, source, dates, exp):
    h, res = upload(H, fname, builder(dates), source)
    assert res["rows_total"] == len(dates), res
    assert h.get("order_date_min") == exp[0], h
    assert h.get("order_date_max") == exp[1], h
    assert h["has_file"] is True
    assert "file_data_b64" not in h


def test_download_still_works(H):
    hist = requests.get(f"{BASE}/api/uploads/history", headers=H, timeout=15).json()
    me = [x for x in hist if x["filename"] == "TEST_I21_same_month.csv"][0]
    r = requests.get(f"{BASE}/api/uploads/{me['id']}/file", headers=H, timeout=15)
    assert r.status_code == 200
    assert r.content == ce_csv(["2026-10-15", "2026-10-01", "2026-10-31"])


def test_cost_uploads_null(H):
    hist = requests.get(f"{BASE}/api/uploads/history", headers=H, timeout=15).json()
    costs = [x for x in hist if x["source"] == "costs"]
    assert costs
    for c in costs:
        assert c.get("order_date_min") is None and c.get("order_date_max") is None


# Backfill: docs without the field get populated from stored file; no file -> null
def test_backfill(mongo, H):
    now = datetime.now(timezone.utc).isoformat()
    with_file = mongo.uploads.insert_one({
        "filename": "TEST_I21_bf_file.xlsx", "source": "beezup", "uploaded_at": now,
        "rows_total": 2, "inserted": 0, "updated": 0, "target_collection": "orders", "inserted_keys": [],
        "file_data_b64": base64.b64encode(beezup_xlsx(["2026-04-03", "2026-05-09"])).decode(),
    }).inserted_id
    no_file = mongo.uploads.insert_one({
        "filename": "TEST_I21_bf_nofile.csv", "source": "channelengine", "uploaded_at": now,
        "rows_total": 1, "inserted": 0, "updated": 0, "target_collection": "orders", "inserted_keys": [],
    }).inserted_id
    bad_file = mongo.uploads.insert_one({
        "filename": "TEST_I21_bf_bad.xlsx", "source": "beezup", "uploaded_at": now,
        "rows_total": 1, "inserted": 0, "updated": 0, "target_collection": "orders", "inserted_keys": [],
        "file_data_b64": base64.b64encode(b"not an excel").decode(),
    }).inserted_id
    from routes.uploads import backfill_upload_date_ranges
    asyncio.run(backfill_upload_date_ranges())
    a = mongo.uploads.find_one({"_id": with_file})
    b = mongo.uploads.find_one({"_id": no_file})
    c = mongo.uploads.find_one({"_id": bad_file})
    assert (a["order_date_min"], a["order_date_max"]) == ("2026-04-03", "2026-05-09")
    assert "order_date_min" in b and b["order_date_min"] is None and b["order_date_max"] is None
    assert "order_date_min" in c and c["order_date_min"] is None
    hist = requests.get(f"{BASE}/api/uploads/history", headers=H, timeout=15).json()
    ha = [x for x in hist if x["id"] == str(with_file)][0]
    assert ha["order_date_min"] == "2026-04-03"
