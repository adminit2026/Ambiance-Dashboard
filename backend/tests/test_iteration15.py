"""Iteration 15 - verify:
(A) /library/loss-makers returns `ean`, `recent_date`, `price_ttc`.
(B) /dashboard/returns `recent` array contains `ean` per row.
(C) /uploads/orders stores file bytes; /uploads/history returns has_file;
    GET /uploads/{id}/file returns bytes (admin), 403 for user, 410 if no bytes.
(D) EAN extraction - unit test each parser.

Seeds via pymongo; cleans up at end.
"""
import os
import io
import base64
import pytest
import requests
from datetime import datetime, timezone
from pymongo import MongoClient
from bson import ObjectId
from dotenv import dotenv_values
import pandas as pd
import sys
sys.path.insert(0, "/app/backend")

BASE = os.environ.get("REACT_APP_BACKEND_URL", "https://ambiance-seller-hub.preview.emergentagent.com").rstrip("/")
ADMIN = ("amazon.marketplace@ambiance-sticker.com", "Stickers2026!")
USER = ("info@ambiance-sticker.com", "Ambiance2026!")

ENV = dotenv_values("/app/backend/.env")
MK_FR = "Leroy Merlin - FR"
TEST_SKU = "TEST_EAN_SKU"


# -------------------- fixtures --------------------
@pytest.fixture(scope="module")
def mongo():
    c = MongoClient(ENV["MONGO_URL"])
    db = c[ENV["DB_NAME"]]
    yield db
    db.orders.delete_many({"_test_seed_i15": True})
    db.costs.delete_many({"sku": {"$in": [TEST_SKU]}})
    db.uploads.delete_many({"filename": {"$regex": "^TEST_I15_"}})
    c.close()


@pytest.fixture(scope="module")
def admin_token():
    r = requests.post(f"{BASE}/api/auth/login", json={"email": ADMIN[0], "password": ADMIN[1]}, timeout=10)
    assert r.status_code == 200, r.text
    return r.json()["token"]


@pytest.fixture(scope="module")
def user_token():
    r = requests.post(f"{BASE}/api/auth/login", json={"email": USER[0], "password": USER[1]}, timeout=10)
    assert r.status_code == 200, r.text
    return r.json()["token"]


@pytest.fixture(scope="module")
def auth_headers(admin_token):
    return {"Authorization": f"Bearer {admin_token}"}


@pytest.fixture(scope="module")
def user_headers(user_token):
    return {"Authorization": f"Bearer {user_token}"}


@pytest.fixture(scope="module", autouse=True)
def seed(mongo, admin_token):
    headers = {"Authorization": f"Bearer {admin_token}"}
    # VAT 20 commission 15 on MK_FR
    cur = requests.get(f"{BASE}/api/cost-constants", headers=headers, timeout=10).json()
    vat = dict(cur.get("vat_rate_by_marketplace") or {})
    comm = dict(cur.get("commission_by_marketplace") or {})
    vat[MK_FR] = 20.0
    comm[MK_FR] = 15.0
    payload = {
        "operational_cost_per_unit": cur.get("operational_cost_per_unit", 1.0),
        "production_shipping_by_marketplace": cur.get("production_shipping_by_marketplace", {}),
        "commission_by_marketplace": comm,
        "vat_rate_by_marketplace": vat,
    }
    assert requests.put(f"{BASE}/api/cost-constants", headers=headers, json=payload, timeout=10).status_code == 200

    mongo.orders.delete_many({"_test_seed_i15": True})
    # Order with ean + date → loss-maker (prod cost 200 > price 120)
    mongo.orders.insert_one({
        "order_id": "TEST_I15_LM1",
        "line_key": "TEST_I15_LM1::TEST_EAN_SKU",
        "sku": TEST_SKU,
        "product_name": "TEST I15 EAN Product",
        "marketplace": MK_FR,
        "quantity": 1,
        "unit_price": 120.0,
        "currency": "EUR",
        "line_total_eur": 120.0,
        "line_total": 120.0,
        "shipping_cost_eur": 0.0,
        "shipping_cost": 0.0,
        "ean": "1234567890128",
        "order_date_iso": "2026-02-10T00:00:00+00:00",
        "_test_seed_i15": True,
    })
    # Refund order with ean for /dashboard/returns
    mongo.orders.insert_one({
        "order_id": "TEST_I15_REF1",
        "line_key": "TEST_I15_REF1::TEST_EAN_SKU_RET",
        "sku": "TEST_EAN_SKU_RET",
        "product_name": "TEST I15 Refund",
        "marketplace": MK_FR,
        "quantity": 1,
        "unit_price": 50.0,
        "currency": "EUR",
        "line_total_eur": 50.0,
        "line_total": 50.0,
        "shipping_cost_eur": 0.0,
        "shipping_cost": 0.0,
        "ean": "8588888888",
        "status": "Refunded",
        "order_date_iso": "2026-02-11T00:00:00+00:00",
        "_test_seed_i15": True,
    })
    mongo.costs.delete_many({"sku": TEST_SKU})
    mongo.costs.insert_one({
        "sku": TEST_SKU,
        "product_name": "TEST I15 EAN Product",
        "cost_per_unit": 200.0,
        "shipping_cost": 0.0,
        "currency": "EUR",
    })
    yield


# -------------------- (A) Loss-makers ean/recent_date/price_ttc --------------------
def test_loss_makers_has_ean_recent_date_price_ttc(auth_headers):
    r = requests.get(
        f"{BASE}/api/library/loss-makers",
        headers=auth_headers,
        params={"marketplaces": MK_FR, "date_from": "2026-02-10", "date_to": "2026-02-10"},
        timeout=15,
    )
    assert r.status_code == 200
    rows = r.json()
    target = [x for x in rows if x["sku"] == TEST_SKU]
    assert target, f"expected TEST_EAN_SKU in loss-makers, got {rows}"
    row = target[0]
    assert "ean" in row and "recent_date" in row and "price_ttc" in row
    assert row["ean"] == "1234567890128", row
    assert row["recent_date"] == "2026-02-10", row
    assert row["price_ttc"] > 0, row


# -------------------- (B) returns `recent` has ean --------------------
def test_dashboard_returns_recent_includes_ean(auth_headers):
    r = requests.get(
        f"{BASE}/api/dashboard/returns",
        headers=auth_headers,
        params={"date_from": "2026-02-11", "date_to": "2026-02-11"},
        timeout=15,
    )
    assert r.status_code == 200
    data = r.json()
    assert "recent" in data
    recent = data["recent"]
    assert isinstance(recent, list) and len(recent) >= 1
    # Every row must have an `ean` key (empty string allowed)
    for row in recent:
        assert "ean" in row, row
    # Our seeded refund should be in there with ean=8588888888
    seeded = [r for r in recent if r.get("order_id") == "TEST_I15_REF1"]
    assert seeded, f"seeded refund not found in recent: {recent[:5]}"
    assert seeded[0]["ean"] == "8588888888"


# -------------------- (C) Upload file bytes --------------------
def _build_ce_csv() -> bytes:
    """Minimal ChannelEngine-compatible CSV in memory."""
    buf = io.StringIO()
    buf.write("Line.Ean;Order.ChannelOrderNo;Line.MerchantProductNo;Line.LineTotalInclVat;Line.LineVat;Order.CurrencyCode;Order.Status;Order.ChannelName;Order.ShippingCostsInclVat;Order.OrderDate\n")
    buf.write("1234567890128;TEST_I15_CE_1;TEST_UPL_SKU;25.00;5.00;EUR;SHIPPED;TEST_CE_CHANNEL;0.00;2026-02-10\n")
    return buf.getvalue().encode("utf-8")


@pytest.fixture(scope="module")
def uploaded_id(auth_headers):
    content = _build_ce_csv()
    files = {"file": ("TEST_I15_ce.csv", content, "text/csv")}
    data = {"source": "channelengine"}
    r = requests.post(f"{BASE}/api/uploads/orders", headers=auth_headers, files=files, data=data, timeout=30)
    assert r.status_code == 200, r.text
    # Grab the matching upload id from history
    h = requests.get(f"{BASE}/api/uploads/history", headers=auth_headers, timeout=10)
    assert h.status_code == 200
    hist = h.json()
    me = [x for x in hist if x["filename"] == "TEST_I15_ce.csv"]
    assert me, hist[:3]
    yield me[0]["id"], content
    # cleanup orders inserted by this upload
    try:
        requests.delete(f"{BASE}/api/uploads/{me[0]['id']}", headers=auth_headers, timeout=15)
    except Exception:
        pass


def test_uploads_history_has_file_flag(auth_headers, uploaded_id):
    uid, _ = uploaded_id
    h = requests.get(f"{BASE}/api/uploads/history", headers=auth_headers, timeout=10).json()
    me = [x for x in h if x["id"] == uid][0]
    assert me.get("has_file") is True
    assert "file_data_b64" not in me  # bytes should NOT be in history payload


def test_uploads_file_download_admin(auth_headers, uploaded_id):
    uid, content = uploaded_id
    r = requests.get(f"{BASE}/api/uploads/{uid}/file", headers=auth_headers, timeout=15)
    assert r.status_code == 200, r.text
    assert r.content == content, (len(r.content), len(content))
    cd = r.headers.get("Content-Disposition", "")
    assert "TEST_I15_ce.csv" in cd, cd


def test_uploads_file_download_forbidden_for_user(user_headers, uploaded_id):
    uid, _ = uploaded_id
    r = requests.get(f"{BASE}/api/uploads/{uid}/file", headers=user_headers, timeout=10)
    assert r.status_code == 403, r.status_code


def test_uploads_file_download_410_when_no_bytes(mongo, auth_headers):
    """Create a legacy-style upload doc with no file_data_b64 and expect 410."""
    doc = {
        "filename": "TEST_I15_legacy.csv",
        "source": "channelengine",
        "rows_total": 0,
        "inserted": 0,
        "updated": 0,
        "uploaded_at": datetime.now(timezone.utc).isoformat(),
        "by": ADMIN[0],
        "target_collection": "orders",
    }
    res = mongo.uploads.insert_one(doc)
    try:
        r = requests.get(f"{BASE}/api/uploads/{res.inserted_id}/file", headers=auth_headers, timeout=10)
        assert r.status_code == 410, r.status_code
    finally:
        mongo.uploads.delete_one({"_id": res.inserted_id})


# -------------------- (D) EAN extraction per parser --------------------
def _xlsx_bytes_from_df(df) -> bytes:
    b = io.BytesIO()
    df.to_excel(b, index=False, engine="openpyxl")
    return b.getvalue()


def test_parse_channelengine_sets_ean():
    # Build a CSV with CE columns and known EAN
    from core import parse_channelengine
    csv_bytes = _build_ce_csv()
    rows = parse_channelengine(csv_bytes)
    assert rows, "no rows parsed"
    assert rows[0].get("ean") == "1234567890128", rows[0]


def test_parse_beezup_sets_ean():
    from core import parse_beezup
    df = pd.DataFrame([{
        "MarketPlace": "TestMK",
        "Order_MarketPlaceOrderId": "BZ_TEST_1",
        "OrderItem_MerchantProductId": "BZ_SKU_1",
        "OrderItem_MerchantImportedProductId": "7777777777",
        "OrderItem_ItemPrice": 10.0,
        "OrderItem_TotalPrice": 10.0,
        "OrderItem_Quantity": 1,
        "Order_PurchaseUtcDate": "2026-02-10",
        "Order_CurrencyCode": "EUR",
        "Order_Status_BeezUPOrderStatus": "Shipped",
        "OrderItem_Title": "T",
    }])
    rows = parse_beezup(_xlsx_bytes_from_df(df))
    assert rows, "no rows"
    assert rows[0].get("ean") == "7777777777", rows[0]


def test_parse_amazon_po_sets_ean():
    from core import parse_amazon_po
    df = pd.DataFrame([{
        "PO": "AP_TEST_1",
        "External ID": "9999999999",
        "ASIN": "B0TEST1",
        "Merchant SKU": "APO_SKU",
        "Product name": "T",
        "Requested quantity": 1,
        "Accepted quantity": 1,
        "Cost": 10.0,
        "Total accepted cost": 10.0,
        "Currency": "EUR",
        "Order date": "2026-02-10",
        "Status": "",
    }])
    rows = parse_amazon_po(_xlsx_bytes_from_df(df))
    assert rows, "no rows"
    assert rows[0].get("ean") == "9999999999", rows[0]


def test_parse_amazon_edit_line_items_sets_ean():
    from core import parse_amazon_edit_line_items
    df = pd.DataFrame([{
        "PO": "AE_TEST_1",
        "External ID": "6666666666",
        "ASIN": "B0TEST2",
        "Model Number": "AE_SKU",
        "Title": "T",
        "Quantity Requested": 1,
        "Expected Quantity": 1,
        "Unit Cost": 15.0,
        "Currency": "EUR",
        "Expected date": "2026-02-10",
        "Window start": "2026-02-10",
        "Window end": "2026-02-11",
        "Availability": "",
        "Warehouse": "",
    }])
    rows = parse_amazon_edit_line_items(_xlsx_bytes_from_df(df))
    assert rows, "no rows"
    assert rows[0].get("ean") == "6666666666", rows[0]


def test_parse_ambiance_web_sets_ean():
    from core import parse_ambiance_web
    df = pd.DataFrame([{
        "Numéro commande": "AW_TEST_1",
        "Produit : ean": "5555555555",
        "Produit : référence": "AW_SKU",
        "Produit : nom": "TAW",
        "Quantité": 1,
        "Prix unitaire TTC": 20.0,
        "Devise": "EUR",
        "Date de commande": "2026-02-10",
        "Statut": "Expediee",
        "Frais de port TTC": 0,
    }])
    b = io.BytesIO()
    with pd.ExcelWriter(b, engine="openpyxl") as w:
        df.to_excel(w, sheet_name="Commandes", index=False)
    rows = parse_ambiance_web(b.getvalue(), "test.xlsx")
    assert rows, "no rows"
    assert rows[0].get("ean") == "5555555555", rows[0]
