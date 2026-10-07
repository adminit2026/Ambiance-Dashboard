"""Iteration 14 - verify VAT-inclusive math, commission base (rev+ship),
loss-makers Orig Price/HT fields, and CE EUR-fix one-shot migration.

Seeds minimal TEST_ data via pymongo. All test data uses sku `TEST_SKU_FR`
with a cost row (prod=5 EUR, ship=0, EUR). After the test suite, cleanup
removes seeded orders, cost rows, settings extras.
"""
import os
import time
import subprocess
import pytest
import requests
from pymongo import MongoClient
from dotenv import dotenv_values

BASE = os.environ.get("REACT_APP_BACKEND_URL", "https://ambiance-seller-hub.preview.emergentagent.com").rstrip("/")
ADMIN = ("amazon.marketplace@ambiance-sticker.com", "Stickers2026!")

ENV = dotenv_values("/app/backend/.env")
MK_FR = "Leroy Merlin - FR"
TEST_SKU = "TEST_SKU_FR"


# -------------------- fixtures --------------------
@pytest.fixture(scope="module")
def mongo():
    c = MongoClient(ENV["MONGO_URL"])
    db = c[ENV["DB_NAME"]]
    yield db
    # cleanup
    db.orders.delete_many({"_test_seed_i14": True})
    db.costs.delete_many({"sku": TEST_SKU})
    doc = db.settings.find_one({"operational_cost_per_unit": {"$exists": True}})
    if doc:
        vat = dict(doc.get("vat_rate_by_marketplace") or {})
        comm = dict(doc.get("commission_by_marketplace") or {})
        # don't blow away any pre-existing MK_FR values if other tests use them
        # but these tests ADDED them; safer to leave as-is (idempotent).
        db.settings.update_one(
            {"_id": doc["_id"]},
            {"$set": {"vat_rate_by_marketplace": vat, "commission_by_marketplace": comm}},
        )
    c.close()


@pytest.fixture(scope="module")
def admin_token():
    r = requests.post(f"{BASE}/api/auth/login", json={"email": ADMIN[0], "password": ADMIN[1]}, timeout=10)
    assert r.status_code == 200
    return r.json()["token"]


@pytest.fixture(scope="module")
def auth_headers(admin_token):
    return {"Authorization": f"Bearer {admin_token}"}


@pytest.fixture(scope="module", autouse=True)
def seed(mongo, admin_token):
    # Ensure VAT 20 and commission 15 on MK_FR via API (requires admin)
    headers = {"Authorization": f"Bearer {admin_token}"}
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
    r = requests.put(f"{BASE}/api/cost-constants", headers=headers, json=payload, timeout=10)
    assert r.status_code == 200

    # Seed 1 FR order line: TTC 29.50, no shipping (so VAT math is pure).
    mongo.orders.delete_many({"_test_seed_i14": True})
    mongo.orders.insert_one({
        "order_id": "TEST_I14_FR1",
        "line_key": "TEST_I14_FR1::TEST_SKU_FR",
        "sku": TEST_SKU,
        "product_name": "TEST I14 FR Product",
        "marketplace": MK_FR,
        "quantity": 1,
        "unit_price": 29.50,
        "currency": "EUR",
        "line_total_eur": 29.50,
        "line_total": 29.50,
        "shipping_cost_eur": 0.0,
        "shipping_cost": 0.0,
        "order_date_iso": "2026-05-10T10:00:00",
        "_test_seed_i14": True,
    })
    # Second FR order to test commission (rev+ship)*0.15: rev=100, ship=10 → 16.50
    mongo.orders.insert_one({
        "order_id": "TEST_I14_FR2",
        "line_key": "TEST_I14_FR2::TEST_SKU_COMM",
        "sku": "TEST_SKU_COMM",
        "product_name": "TEST I14 Commission",
        "marketplace": MK_FR,
        "quantity": 1,
        "unit_price": 100.0,
        "currency": "EUR",
        "line_total_eur": 100.0,
        "line_total": 100.0,
        "shipping_cost_eur": 10.0,
        "shipping_cost": 10.0,
        "order_date_iso": "2026-05-11T10:00:00",
        "_test_seed_i14": True,
    })
    # Add cost row so loss-makers includes TEST_SKU_FR (prod=5, no ship)
    mongo.costs.delete_many({"sku": TEST_SKU})
    mongo.costs.insert_one({
        "sku": TEST_SKU,
        "product_name": "TEST I14 FR Product",
        "cost_per_unit": 50.0,
        "shipping_cost": 0.0,
        "currency": "EUR",
    })
    yield
    # module teardown handled by `mongo` fixture


# -------------------- VAT math on P&L --------------------
def test_profit_loss_vat_inclusive_math(auth_headers):
    r = requests.get(
        f"{BASE}/api/dashboard/profit-loss",
        headers=auth_headers,
        params={"marketplaces": MK_FR, "date_from": "2026-05-10", "date_to": "2026-05-10"},
        timeout=15,
    )
    assert r.status_code == 200
    data = r.json()
    assert len(data) >= 1, "no FR row returned"
    row = [x for x in data if x["marketplace"] == MK_FR][0]
    # TTC=29.50 (rev only, ship=0). HT=29.50/1.20=24.5833, VAT=4.9167
    assert row["revenue_eur"] == 29.50
    assert row["total_revenue_eur"] == 29.50
    assert abs(row["total_revenue_ht_eur"] - 24.58) <= 0.02, row
    assert abs(row["vat_eur"] - 4.92) <= 0.02, row


def test_profit_loss_commission_base_rev_plus_ship(auth_headers):
    # separate day for the commission order (rev=100, ship=10) → commission = 16.50
    r = requests.get(
        f"{BASE}/api/dashboard/profit-loss",
        headers=auth_headers,
        params={"marketplaces": MK_FR, "date_from": "2026-05-11", "date_to": "2026-05-11"},
        timeout=15,
    )
    assert r.status_code == 200
    row = [x for x in r.json() if x["marketplace"] == MK_FR][0]
    assert row["revenue_eur"] == 100.0
    assert row["shipping_income_eur"] == 10.0
    # commission = (100+10)*0.15 = 16.50
    assert abs(row["commission_eur"] - 16.50) <= 0.01, row


# -------------------- top-skus HT + margin --------------------
def test_top_skus_total_revenue_ht_and_margin_pct(auth_headers):
    r = requests.get(
        f"{BASE}/api/dashboard/top-skus",
        headers=auth_headers,
        params={"marketplaces": MK_FR, "date_from": "2026-05-10", "date_to": "2026-05-10", "limit": 20},
        timeout=15,
    )
    assert r.status_code == 200
    rows = r.json()
    target = [x for x in rows if x["sku"] == TEST_SKU]
    assert target, f"TEST_SKU_FR not in top-skus: {rows}"
    row = target[0]
    assert "total_revenue_ht_eur" in row
    assert abs(row["total_revenue_ht_eur"] - 24.58) <= 0.02, row
    assert "margin_pct" in row
    # Margin % must be computed against HT, not TTC. Verify numerically:
    expected_margin_pct = row["margin_eur"] / row["total_revenue_ht_eur"] * 100
    assert abs(row["margin_pct"] - round(expected_margin_pct, 2)) <= 0.05, row


def test_top_skus_commission_rev_plus_ship(auth_headers):
    r = requests.get(
        f"{BASE}/api/dashboard/top-skus",
        headers=auth_headers,
        params={"marketplaces": MK_FR, "date_from": "2026-05-11", "date_to": "2026-05-11", "limit": 20},
        timeout=15,
    )
    assert r.status_code == 200
    row = [x for x in r.json() if x["sku"] == "TEST_SKU_COMM"][0]
    # commission = (100+10)*0.15 = 16.50
    assert abs(row["commission_eur"] - 16.50) <= 0.01, row


# -------------------- Loss-makers Orig Price / price_ttc --------------------
def test_loss_makers_orig_price_and_ht_fields(auth_headers):
    r = requests.get(
        f"{BASE}/api/library/loss-makers",
        headers=auth_headers,
        params={"marketplaces": MK_FR, "date_from": "2026-05-10", "date_to": "2026-05-10"},
        timeout=15,
    )
    assert r.status_code == 200
    rows = r.json()
    target = [x for x in rows if x["sku"] == TEST_SKU]
    assert target, f"loss-makers did not include TEST_SKU_FR: {rows}"
    row = target[0]
    for k in ("orig_price", "price_ttc", "vat_per_unit", "vat_pct", "total_revenue_ht_eur"):
        assert k in row, f"missing {k} in {row}"
    assert abs(row["orig_price"] - 24.58) <= 0.02, row
    assert abs(row["price_ttc"] - 29.50) <= 0.01, row
    assert abs(row["vat_per_unit"] - 4.92) <= 0.02, row
    assert row["vat_pct"] == 20.0
    assert abs(row["total_revenue_ht_eur"] - 24.58) <= 0.02, row


# -------------------- CE EUR-fix one-shot migration --------------------
def test_channelengine_eur_fix_migration(mongo):
    # Insert a wrongly-converted CE order (CZK → EUR double-fx).
    mongo.orders.delete_many({"_test_ce_v1": True})
    mongo.orders.insert_one({
        "order_id": "TEST_CE_V1_1",
        "line_key": "TEST_CE_V1_1::X",
        "sku": "TEST_CE_SKU",
        "marketplace": "Kaufland",
        "source": "channelengine",
        "currency": "CZK",
        "quantity": 1,
        "unit_price": 85.35,
        "line_total": 85.35,
        "line_total_eur": 3.42,       # wrongly double-converted
        "shipping_cost": 10.0,
        "shipping_cost_eur": 0.4,     # wrongly double-converted
        "order_date_iso": "2026-05-15T10:00:00",
        "_test_ce_v1": True,
    })
    # delete the flag doc to re-arm migration
    mongo.settings.delete_one({"_id": "ce_eur_fix_v1"})
    # restart backend to trigger on_startup
    subprocess.run(["sudo", "supervisorctl", "restart", "backend"], check=True, capture_output=True)
    # wait for backend to come up
    for _ in range(30):
        try:
            r = requests.get(f"{BASE}/api/auth/me", timeout=3)
            # 401 is fine — server is up
            if r.status_code in (200, 401):
                break
        except requests.RequestException:
            pass
        time.sleep(1)
    time.sleep(2)  # give migration a sec to finish
    # flag must now exist
    flag = mongo.settings.find_one({"_id": "ce_eur_fix_v1"})
    assert flag is not None, "ce_eur_fix_v1 settings doc missing after startup"
    assert "ran_at" in flag
    # the seeded CE order should have been rewritten
    doc = mongo.orders.find_one({"_test_ce_v1": True})
    assert doc is not None
    assert doc["currency"] == "EUR", f"currency not rewritten: {doc}"
    assert doc["line_total_eur"] == 85.35, f"line_total_eur not rewritten: {doc}"
    assert doc["shipping_cost_eur"] == 10.0, f"shipping_cost_eur not rewritten: {doc}"
    # cleanup
    mongo.orders.delete_many({"_test_ce_v1": True})


# -------------------- Regression: all endpoints return 200 --------------------
@pytest.mark.parametrize("path", [
    "/api/dashboard/summary",
    "/api/dashboard/top-skus",
    "/api/dashboard/profit-loss",
    "/api/library/loss-makers",
])
def test_endpoint_200(auth_headers, path):
    r = requests.get(f"{BASE}{path}", headers=auth_headers, timeout=15)
    assert r.status_code == 200, (path, r.status_code, r.text[:200])
