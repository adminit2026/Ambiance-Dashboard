# Cleanup helper for iteration 21 test uploads (Undo via API, then purge leftovers)
import os
import requests
from pymongo import MongoClient
from dotenv import load_dotenv

load_dotenv("/app/backend/.env")
load_dotenv("/app/frontend/.env")
BASE = os.environ["REACT_APP_BACKEND_URL"].rstrip("/")
t = requests.post(f"{BASE}/api/auth/login", json={"email": "amazon.marketplace@ambiance-sticker.com", "password": "Stickers2026!"}).json()["token"]
H = {"Authorization": f"Bearer {t}"}
for h in requests.get(f"{BASE}/api/uploads/history", headers=H).json():
    if h["filename"].startswith("TEST_I21"):
        print(h["filename"], requests.delete(f"{BASE}/api/uploads/{h['id']}", headers=H).json())
db = MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
print("orders left:", db.orders.count_documents({}), "uploads left:", db.uploads.count_documents({}))
db.orders.delete_many({"order_id": {"$regex": "^TEST_I21"}})
