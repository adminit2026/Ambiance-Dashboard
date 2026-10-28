"""Seed/cleanup temp orders for iteration 19 (MoM evolution chart). Usage: python seed_iter19.py seed|clean"""
import asyncio
import sys
from datetime import datetime

from motor.motor_asyncio import AsyncIOMotorClient
from dotenv import dotenv_values

ENV = dotenv_values("/app/backend/.env")

# (date, marketplace, sku, amount)
ROWS = [
    ("2026-01-10", "BOL.COM", "AMB-A", 100.0), ("2026-01-20", "Kaufland", "AMB-B", 50.0),
    ("2026-02-05", "BOL.COM", "AMB-A", 200.0),
    ("2026-04-15", "Kaufland", "AMB-B", 80.0), ("2026-04-16", "BOL.COM", "ZZ-C", 20.0),
    ("2026-10-02", "BOL.COM", "AMB-A", 300.0), ("2026-10-20", "Kaufland", "ZZ-C", 30.0),
    ("2025-01-11", "BOL.COM", "AMB-A", 80.0),
    ("2025-03-11", "Kaufland", "AMB-B", 40.0),
    ("2025-04-11", "BOL.COM", "AMB-A", 100.0), ("2025-04-12", "Kaufland", "AMB-B", 25.0),
    ("2025-10-11", "BOL.COM", "AMB-A", 400.0),
    ("2025-12-11", "Kaufland", "AMB-B", 60.0),
    ("2024-12-11", "BOL.COM", "AMB-A", 999.0),
]


async def main(cmd):
    c = AsyncIOMotorClient(ENV["MONGO_URL"])
    db = c[ENV["DB_NAME"]]
    await db.orders.delete_many({"_test_seed19": True})
    if cmd == "seed":
        docs = []
        for i, (d, mk, sku, amt) in enumerate(ROWS):
            dt = datetime.strptime(d, "%Y-%m-%d").replace(hour=10)
            docs.append({
                "order_id": f"TEST19_ORD_{i}", "line_key": f"TEST19_LK_{i}", "sku": sku,
                "product_name": f"TEST_ {sku}", "marketplace": mk, "quantity": 1,
                "unit_price": amt, "currency": "EUR", "line_total_eur": amt,
                "shipping_cost_eur": 1.0, "country": "NL", "order_date_iso": dt.strftime("%Y-%m-%dT%H:%M:%S"),
                "order_date": dt, "_test_seed19": True,
            })
        await db.orders.insert_many(docs)
    print("count", await db.orders.count_documents({"_test_seed19": True}), "total", await db.orders.count_documents({}))
    c.close()

asyncio.run(main(sys.argv[1]))
