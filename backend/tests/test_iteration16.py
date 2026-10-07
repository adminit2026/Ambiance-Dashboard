"""Iteration 16 - backend quality tweaks:
(a) GET /api/uploads/{id}/file returns 406 when file_truncated=true.
(b) uploads.py uses `len(content) <= 15 * 1024 * 1024` ternary — static code check.
(c) Regression: /uploads/{id}/file still 200 for valid, 410 for no bytes, 403 for user.
"""
import os
import base64
from datetime import datetime, timezone
import pytest
import requests
from pymongo import MongoClient
from dotenv import dotenv_values

BASE = (os.environ.get("REACT_APP_BACKEND_URL") or dotenv_values("/app/frontend/.env").get("REACT_APP_BACKEND_URL")).rstrip("/")
ADMIN = ("amazon.marketplace@ambiance-sticker.com", "Stickers2026!")
USER = ("info@ambiance-sticker.com", "Ambiance2026!")

ENV = dotenv_values("/app/backend/.env")


@pytest.fixture(scope="module")
def mongo():
    c = MongoClient(ENV["MONGO_URL"])
    db = c[ENV["DB_NAME"]]
    yield db
    db.uploads.delete_many({"filename": {"$regex": "^TEST_I16_"}})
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


@pytest.fixture
def admin_h(admin_token):
    return {"Authorization": f"Bearer {admin_token}"}


@pytest.fixture
def user_h(user_token):
    return {"Authorization": f"Bearer {user_token}"}


# ----- (a) 406 when file_truncated=true -----
def test_download_truncated_returns_406(mongo, admin_h):
    doc = {
        "filename": "TEST_I16_truncated.csv",
        "source": "channelengine",
        "uploaded_at": datetime.now(timezone.utc).isoformat(),
        "by": ADMIN[0],
        "target_collection": "orders",
        "file_data_b64": "ZHVtbXk=",  # 'dummy'
        "file_truncated": True,
        "file_size_bytes": 20_000_000,
    }
    res = mongo.uploads.insert_one(doc)
    try:
        r = requests.get(f"{BASE}/api/uploads/{res.inserted_id}/file", headers=admin_h, timeout=10)
        assert r.status_code == 406, (r.status_code, r.text)
        body = r.json()
        detail = body.get("detail", "").lower()
        assert "too large" in detail or "corrupt" in detail, body
    finally:
        mongo.uploads.delete_one({"_id": res.inserted_id})


# ----- (b) Static code check for 15MB ternary -----
def test_15mb_ternary_wired_correctly():
    with open("/app/backend/routes/uploads.py", "r") as f:
        src = f.read()
    # Both upload_orders and upload_costs must gate file_data_b64 on <= 15MB
    occurrences = src.count("len(content) <= 15 * 1024 * 1024")
    assert occurrences >= 2, f"Expected 15MB ternary in both upload_orders and upload_costs, got {occurrences}"
    # And must set file_truncated=True when exceeding
    assert src.count("len(content) > 15 * 1024 * 1024") >= 2
    # And file_data_b64=None path exists via ternary (via `else None`)
    assert "else None" in src


# ----- (c) Regression: valid upload returns 200 -----
def test_download_valid_returns_200(mongo, admin_h):
    content = b"col1,col2\na,b\n"
    doc = {
        "filename": "TEST_I16_valid.csv",
        "source": "channelengine",
        "uploaded_at": datetime.now(timezone.utc).isoformat(),
        "by": ADMIN[0],
        "target_collection": "orders",
        "file_data_b64": base64.b64encode(content).decode("ascii"),
        "file_truncated": False,
        "file_size_bytes": len(content),
    }
    res = mongo.uploads.insert_one(doc)
    try:
        r = requests.get(f"{BASE}/api/uploads/{res.inserted_id}/file", headers=admin_h, timeout=10)
        assert r.status_code == 200, (r.status_code, r.text)
        assert r.content == content
        assert "TEST_I16_valid.csv" in r.headers.get("Content-Disposition", "")
    finally:
        mongo.uploads.delete_one({"_id": res.inserted_id})


def test_download_no_bytes_returns_410(mongo, admin_h):
    doc = {
        "filename": "TEST_I16_legacy.csv",
        "source": "channelengine",
        "uploaded_at": datetime.now(timezone.utc).isoformat(),
        "by": ADMIN[0],
        "target_collection": "orders",
    }
    res = mongo.uploads.insert_one(doc)
    try:
        r = requests.get(f"{BASE}/api/uploads/{res.inserted_id}/file", headers=admin_h, timeout=10)
        assert r.status_code == 410, (r.status_code, r.text)
    finally:
        mongo.uploads.delete_one({"_id": res.inserted_id})


def test_download_forbidden_for_non_admin(mongo, user_h, admin_h):
    content = b"x"
    doc = {
        "filename": "TEST_I16_forbidden.csv",
        "source": "channelengine",
        "uploaded_at": datetime.now(timezone.utc).isoformat(),
        "by": ADMIN[0],
        "target_collection": "orders",
        "file_data_b64": base64.b64encode(content).decode("ascii"),
        "file_truncated": False,
        "file_size_bytes": 1,
    }
    res = mongo.uploads.insert_one(doc)
    try:
        r = requests.get(f"{BASE}/api/uploads/{res.inserted_id}/file", headers=user_h, timeout=10)
        assert r.status_code == 403, (r.status_code, r.text)
    finally:
        mongo.uploads.delete_one({"_id": res.inserted_id})
