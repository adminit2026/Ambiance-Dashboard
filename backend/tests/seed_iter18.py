"""Seed/cleanup temp orders for iteration 18 (pending-filters Apply). Usage: python seed_iter18.py seed|clean"""
import asyncio
import sys
from datetime import datetime, timedelta

from motor.motor_asyncio import AsyncIOMotorClient
from dotenv import dotenv_values

ENV = dotenv_values("/app/backend/.env")


async def main(cmd):
    c = AsyncIOMotorClient(ENV["MONGO_URL"])
    db = c[ENV["DB_NAME"]]
    await db.orders.delete_many({"_test_seed18": True})
    if cmd == "seed":
        today = datetime.utcnow().replace(hour=10, minute=0, second=0, microsecond=0)
        docs = []
        for i in range(120):
            d = today - timedelta(days=i % 40)
            mk = ["BOL.COM", "Kaufland", "Cdiscount"][i % 3]
            sku = ["AMB-T1", "col-lam-X1", "J-Z9"][i % 3 if i % 2 else 0]
            docs.append({
                "order_id": f"TEST18_ORD_{i}", "line_key": f"TEST18_LK_{i}", "sku": sku,
                "product_name": f"TEST_ {sku}", "marketplace": mk, "quantity": 1 + i % 3,
                "unit_price": 10.0 + i, "currency": "EUR", "line_total_eur": round((10.0 + i) * (1 + i % 3), 2),
                "shipping_cost_eur": 1.0, "country": ["NL","DE","FR"][i % 3], "order_date_iso": d.strftime("%Y-%m-%dT%H:%M:%S"),
                "order_date": d, "_test_seed18": True,
            })
        await db.orders.insert_many(docs)
    print("count", await db.orders.count_documents({"_test_seed18": True}), "total", await db.orders.count_documents({}))
    c.close()

asyncio.run(main(sys.argv[1]))
