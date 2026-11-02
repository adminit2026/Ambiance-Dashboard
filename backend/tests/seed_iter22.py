"""Seed/cleanup temp orders for iteration 22 (Top 20 SKU YoY comparison). Usage: python seed_iter22.py seed|clean
Current period = Oct 2026, previous = Oct 2025.
"""
import asyncio
import sys
from datetime import datetime

from motor.motor_asyncio import AsyncIOMotorClient
from dotenv import dotenv_values

ENV = dotenv_values("/app/backend/.env")

# (date, marketplace, sku, qty, amount)
ROWS = []
for i in range(1, 16):  # RETAINED in both years (AMB- prefix -> stock items)
    ROWS.append(("2026-10-05", "BOL.COM", f"AMB-R{i:02d}", 30 - i, 2000 - 50 * i))
    ROWS.append(("2025-10-05", "BOL.COM", f"AMB-R{i:02d}", 40 - i, 1500 - 45 * i + (i % 3) * 7))
for i in range(1, 6):  # NEW
    ROWS.append(("2026-10-10", "BOL.COM" if i == 1 else "Kaufland", f"TST-N{i:02d}", 12 - i, 1220 - 33 * i))
ROWS.append(("2025-10-10", "BOL.COM", "TST-N01", 1, 5.0))  # NEW with small prev sales
for i in range(1, 6):  # DROPPED
    ROWS.append(("2025-10-12", "BOL.COM", f"TST-D{i:02d}", 20 - i, 600 - 20 * i))
ROWS.append(("2026-10-12", "BOL.COM", "TST-D01", 1, 3.0))  # DROPPED with small cur sales
for j in range(1, 11):  # fillers
    ROWS.append(("2026-10-15", "BOL.COM", f"TST-F{j:02d}", 2, 20 + j))
    ROWS.append(("2025-10-15", "BOL.COM", f"TST-F{j:02d}", 2, 20 + j))
ROWS.append(("2026-10-20", "BOL.COM", "TST-UH", 500, 50.0))  # unit-heavy, NEW in units only
ROWS.append(("2026-09-30", "BOL.COM", "TST-OUT", 999, 99999.0))  # outside range
ROWS.append(("2025-11-01", "BOL.COM", "TST-OUT", 999, 99999.0))  # outside range


async def main(cmd):
    c = AsyncIOMotorClient(ENV["MONGO_URL"])
    db = c[ENV["DB_NAME"]]
    await db.orders.delete_many({"_test_seed22": True})
    if cmd == "seed":
        docs = []
        for i, (d, mk, sku, qty, amt) in enumerate(ROWS):
            dt = datetime.strptime(d, "%Y-%m-%d").replace(hour=10)
            docs.append({
                "order_id": f"TEST22_ORD_{i}", "line_key": f"TEST22_LK_{i}", "sku": sku,
                "product_name": f"TEST_ {sku}", "marketplace": mk, "quantity": qty,
                "unit_price": amt / qty, "currency": "EUR", "line_total_eur": float(amt),
                "shipping_cost_eur": 0.0, "country": "NL", "order_date_iso": dt.strftime("%Y-%m-%dT%H:%M:%S"),
                "order_date": dt, "_test_seed22": True,
            })
        await db.orders.insert_many(docs)
    print("count", await db.orders.count_documents({"_test_seed22": True}), "total", await db.orders.count_documents({}))
    c.close()

if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
