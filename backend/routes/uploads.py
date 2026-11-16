"""Upload + ASIN/SKU mapping + template routes."""
import io
import csv
import re
import base64
from datetime import datetime, timezone
from typing import Optional, Dict, Any, List

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse, Response
import pandas as pd
from bson import ObjectId

from core import (
    db, logger, get_current_user, require_admin,
    detect_source, parse_channelengine, parse_beezup, parse_amazon_po,
    parse_amazon_edit_line_items, parse_ambiance_web,
    apply_asin_mapping, parse_asin_mapping, parse_cost_file,
    get_rates, to_eur, remap_amazon_orders, get_cost_constants,
)

router = APIRouter()

PARSERS = {
    "channelengine": lambda c, f: parse_channelengine(c),
    "beezup": lambda c, f: parse_beezup(c),
    "amazon_edit": lambda c, f: parse_amazon_edit_line_items(c),
    "ambiance_web": lambda c, f: parse_ambiance_web(c, f),
    "amazon_po": lambda c, f: parse_amazon_po(c),
}


def order_date_range(rows) -> Dict[str, Any]:
    dates = [r["order_date"].isoformat()[:10] for r in rows if r.get("order_date")]
    return {"order_date_min": min(dates) if dates else None, "order_date_max": max(dates) if dates else None}


async def backfill_upload_date_ranges():
    """One-off: compute order date ranges for uploads saved before this field existed."""
    async for d in db.uploads.find({"order_date_min": {"$exists": False}, "target_collection": {"$nin": ["costs", "sku_mappings"]}}, {"source": 1, "filename": 1, "file_data_b64": 1}):
        rng = {"order_date_min": None, "order_date_max": None}
        parser = PARSERS.get(d.get("source"))
        if parser and d.get("file_data_b64"):
            try:
                rng = order_date_range(parser(base64.b64decode(d["file_data_b64"]), d.get("filename") or ""))
            except Exception:
                logger.exception("Date range backfill failed for upload %s", d["_id"])
        await db.uploads.update_one({"_id": d["_id"]}, {"$set": rng})


async def fix_dayfirst_dates():
    """One-off: re-read stored Amazon line-item / Ambiance Web files and correct DD/MM dates on their orders."""
    if await db.migrations.find_one({"_id": "dayfirst_dates_v1"}):
        return
    fixed = 0
    async for d in db.uploads.find({"source": {"$in": ["amazon_edit", "ambiance_web"]}, "file_data_b64": {"$exists": True}}, {"source": 1, "filename": 1, "file_data_b64": 1}):
        try:
            rows = PARSERS[d["source"]](base64.b64decode(d["file_data_b64"]), d.get("filename") or "")
        except Exception:
            logger.exception("Day-first date fix failed for upload %s", d["_id"])
            continue
        for r in rows:
            upd = {}
            for f in ("order_date", "delivery_date", "window_start_date"):
                if r.get(f):
                    upd[f] = r[f]
                    upd[f"{f}_iso"] = r[f].isoformat()
            if upd:
                res = await db.orders.update_one({"line_key": r["line_key"]}, {"$set": upd})
                fixed += res.modified_count
        await db.uploads.update_one({"_id": d["_id"]}, {"$set": order_date_range(rows)})
    await db.migrations.insert_one({"_id": "dayfirst_dates_v1", "orders_fixed": fixed, "at": datetime.now(timezone.utc).isoformat()})
    logger.info("Day-first date fix: %s orders corrected", fixed)


async def fix_amazon_model_number_skus():
    """One-off: re-read stored Amazon files so orders use the file's Model Number as SKU (mapping only when it's empty)."""
    if await db.migrations.find_one({"_id": "amazon_model_number_v1"}):
        return
    fixed = 0
    async for d in db.uploads.find({"source": {"$in": ["amazon_edit", "amazon_po"]}, "file_data_b64": {"$exists": True}}, {"source": 1, "filename": 1, "file_data_b64": 1}):
        try:
            rows = PARSERS[d["source"]](base64.b64decode(d["file_data_b64"]), d.get("filename") or "")
        except Exception:
            logger.exception("Model Number SKU fix failed for upload %s", d["_id"])
            continue
        for r in rows:
            if r.get("model_number"):
                res = await db.orders.update_one({"line_key": r["line_key"]}, {"$set": {"sku": r["model_number"], "model_number": r["model_number"]}})
                fixed += res.modified_count
    remapped = await remap_amazon_orders()
    await db.migrations.insert_one({"_id": "amazon_model_number_v1", "orders_fixed": fixed, "orders_remapped": remapped, "at": datetime.now(timezone.utc).isoformat()})
    logger.info("Amazon Model Number SKU fix: %s orders corrected, %s remapped", fixed, remapped)



@router.post("/uploads/orders")
async def upload_orders(file: UploadFile = File(...), source: str = Form("auto"), user=Depends(require_admin)):
    content = await file.read()
    filename = file.filename or "uploaded"
    if source == "auto":
        try:
            if filename.lower().endswith(".csv"):
                text = content.decode("utf-8-sig", errors="replace")
                # Detect delimiter on the first line — ChannelEngine exports may use ; for EU files.
                first_line = next((ln for ln in text.splitlines() if ln.strip()), "")
                try:
                    delim = csv.Sniffer().sniff(first_line, delimiters=",;\t").delimiter
                except csv.Error:
                    delim = ";" if first_line.count(";") > first_line.count(",") else ","
                headers = next(csv.reader(io.StringIO(text), delimiter=delim))
            else:
                # Read sheet 0 headers; if the file has a 'Commandes' sheet (Ambiance Web) prefer that
                try:
                    xl = pd.ExcelFile(io.BytesIO(content))
                    sheet = "Commandes" if "Commandes" in xl.sheet_names else xl.sheet_names[0]
                    df_head = pd.read_excel(io.BytesIO(content), sheet_name=sheet, nrows=0)
                except Exception:
                    df_head = pd.read_excel(io.BytesIO(content), nrows=0, engine="xlrd")
                headers = list(df_head.columns)
            source = detect_source(filename, headers)
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Could not detect source: {e}")

    if source not in ("channelengine", "beezup", "amazon_po", "amazon_edit", "ambiance_web"):
        raise HTTPException(status_code=400, detail=f"Unknown source '{source}'. Specify channelengine, beezup, amazon_po, amazon_edit, or ambiance_web.")

    try:
        if source == "channelengine":
            rows = parse_channelengine(content)
        elif source == "beezup":
            rows = parse_beezup(content)
        elif source == "amazon_edit":
            rows = parse_amazon_edit_line_items(content)
            rows = await apply_asin_mapping(rows)
        elif source == "ambiance_web":
            rows = parse_ambiance_web(content, filename)
        else:
            rows = parse_amazon_po(content)
            rows = await apply_asin_mapping(rows)
    except Exception as e:
        logger.exception("Parse error")
        raise HTTPException(status_code=400, detail=f"Failed to parse file: {e}")

    rates = await get_rates()
    # VAT policy: ALWAYS ignore any VAT value coming from the uploaded file.
    # P&L / Summary derive VAT on the fly from Settings.vat_rate_by_marketplace.
    # We still zero it here so the raw stored `vat` field can't mislead future consumers.
    inserted, updated = 0, 0
    inserted_keys: List[str] = []
    for r in rows:
        r["order_date_iso"] = r["order_date"].isoformat() if r["order_date"] else None
        # Amazon edit line items: persist delivery / window-start iso strings too
        if r.get("delivery_date"):
            r["delivery_date_iso"] = r["delivery_date"].isoformat()
        if r.get("window_start_date"):
            r["window_start_date_iso"] = r["window_start_date"].isoformat()
        r["line_total_eur"] = to_eur(r["line_total"], r["currency"], rates)
        r["shipping_cost_eur"] = to_eur(r["shipping_cost"], r["currency"], rates)
        # Discard file-supplied VAT — Settings is the single source of truth.
        r["vat"] = 0
        res = await db.orders.update_one(
            {"line_key": r["line_key"]},
            {"$set": r, "$setOnInsert": {"created_at": datetime.now(timezone.utc).isoformat()}},
            upsert=True,
        )
        if res.upserted_id:
            inserted += 1
            inserted_keys.append(r["line_key"])
        elif res.modified_count:
            updated += 1

    await db.uploads.insert_one({
        "filename": filename,
        "source": source,
        **order_date_range(rows),
        "rows_total": len(rows),
        "inserted": inserted,
        "updated": updated,
        "uploaded_at": datetime.now(timezone.utc).isoformat(),
        "by": user["email"],
        "inserted_keys": inserted_keys,  # Used by DELETE /uploads/{id} to reverse this upload
        "target_collection": "orders",
        # Store the original file bytes so admins can re-download later.
        # If > 15 MB, flag as truncated and REFUSE to store (download would be corrupt).
        "file_data_b64": base64.b64encode(content).decode("ascii") if (content and len(content) <= 15 * 1024 * 1024) else None,
        "file_size_bytes": len(content),
        "file_truncated": len(content) > 15 * 1024 * 1024,
    })
    return {"source": source, "rows_total": len(rows), "inserted": inserted, "updated": updated}


@router.post("/uploads/costs")
async def upload_costs(file: UploadFile = File(...), user=Depends(require_admin)):
    content = await file.read()
    rows = parse_cost_file(content, file.filename or "")
    if not rows:
        raise HTTPException(status_code=400, detail="No valid cost rows found. Ensure 'sku' and 'cost_per_unit' columns exist.")
    # Snapshot the previous state of every SKU we're about to touch so we can
    # truly UNDO the upload later (restore updated rows, delete inserted ones).
    skus_touched = [r["sku"] for r in rows if r.get("sku")]
    prior_docs = await db.costs.find({"sku": {"$in": skus_touched}}, {"_id": 0}).to_list(len(skus_touched) + 10)
    snapshot_before = [{k: v for k, v in d.items() if k != "_id"} for d in prior_docs]
    inserted, updated = 0, 0
    inserted_keys: List[str] = []
    updated_keys: List[str] = []
    for r in rows:
        r["updated_at"] = datetime.now(timezone.utc).isoformat()
        res = await db.costs.update_one({"sku": r["sku"]}, {"$set": r}, upsert=True)
        if res.upserted_id:
            inserted += 1
            inserted_keys.append(r["sku"])
        else:
            updated += 1
            updated_keys.append(r["sku"])
    await db.uploads.insert_one({
        "filename": file.filename,
        "source": "costs",
        "rows_total": len(rows),
        "inserted": inserted,
        "updated": updated,
        "uploaded_at": datetime.now(timezone.utc).isoformat(),
        "by": user["email"],
        "inserted_keys": inserted_keys,
        "updated_keys": updated_keys,
        "snapshot_before": snapshot_before,
        "target_collection": "costs",
        "file_data_b64": base64.b64encode(content).decode("ascii") if (content and len(content) <= 15 * 1024 * 1024) else None,
        "file_size_bytes": len(content),
        "file_truncated": len(content) > 15 * 1024 * 1024,
    })
    return {"rows_total": len(rows), "inserted": inserted, "updated": updated}


@router.get("/uploads/{upload_id}/file")
async def download_upload_file(upload_id: str, user=Depends(require_admin)):
    """Re-download the original file an admin uploaded.

    Only files uploaded AFTER the file-storage feature shipped have `file_data_b64`
    populated. Older history rows return 404 with a helpful message.
    """
    try:
        oid = ObjectId(upload_id)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid upload id")
    doc = await db.uploads.find_one({"_id": oid})
    if not doc:
        raise HTTPException(status_code=404, detail="Upload not found")
    b64 = doc.get("file_data_b64")
    if not b64:
        raise HTTPException(status_code=410, detail="Original file not stored for this upload (uploaded before file retention was enabled).")
    if doc.get("file_truncated"):
        raise HTTPException(status_code=406, detail=f"Original file was too large to retain ({doc.get('file_size_bytes', 0)} bytes) and only the first 15 MB were kept — the download would be corrupt.")
    data = base64.b64decode(b64)
    filename = doc.get("filename") or f"upload-{upload_id}.bin"
    # Sanitize filename for Content-Disposition — strip any character that would
    # break the header (quotes, newlines, CR). Admin-controlled but defensive.
    safe_filename = re.sub(r'[\r\n"\\]', "_", filename)
    # Guess content type from extension
    low = filename.lower()
    if low.endswith(".csv") or low.endswith(".tsv") or low.endswith(".txt"):
        ctype = "text/csv"
    elif low.endswith(".xlsx"):
        ctype = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    elif low.endswith(".xls"):
        ctype = "application/vnd.ms-excel"
    else:
        ctype = "application/octet-stream"
    return Response(
        content=data,
        media_type=ctype,
        headers={"Content-Disposition": f'attachment; filename="{safe_filename}"'},
    )


@router.get("/uploads/history")
async def uploads_history(user=Depends(get_current_user)):
    docs = await db.uploads.find({}).sort("uploaded_at", -1).to_list(100)
    # Convert _id to string id, drop the heavy inserted_keys list from the payload
    for d in docs:
        d["id"] = str(d.pop("_id"))
        d.pop("inserted_keys", None)
        d["has_file"] = bool(d.pop("file_data_b64", None))  # strip bytes, keep flag
        d.pop("snapshot_before", None)
        d.pop("updated_keys", None)
    return docs


@router.delete("/uploads/{upload_id}")
async def delete_upload(upload_id: str, user=Depends(require_admin)):
    """Reverse a prior upload: delete every row this upload originally inserted.
    Rows that this upload only *updated* are left alone (we can't restore prior values).
    Then delete the upload history entry itself.
    """
    try:
        oid = ObjectId(upload_id)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid upload id")
    doc = await db.uploads.find_one({"_id": oid})
    if not doc:
        raise HTTPException(status_code=404, detail="Upload not found")
    keys = doc.get("inserted_keys") or []
    target = doc.get("target_collection")
    removed = 0
    restored = 0
    if keys and target == "orders":
        r = await db.orders.delete_many({"line_key": {"$in": keys}})
        removed = r.deleted_count
    elif target == "costs":
        # Delete rows this upload newly inserted
        if keys:
            r = await db.costs.delete_many({"sku": {"$in": keys}})
            removed = r.deleted_count
        # Restore rows this upload overwrote (from the pre-upload snapshot)
        for snap in (doc.get("snapshot_before") or []):
            if snap.get("sku"):
                await db.costs.update_one({"sku": snap["sku"]}, {"$set": snap}, upsert=True)
                restored += 1
    elif keys and target == "sku_mappings":
        r = await db.sku_mappings.delete_many({"_id": {"$in": [ObjectId(k) for k in keys if len(k) == 24]}})
        removed = r.deleted_count
    await db.uploads.delete_one({"_id": oid})
    return {"upload_id": upload_id, "removed": removed, "restored": restored, "filename": doc.get("filename"), "source": doc.get("source")}


@router.post("/uploads/asin-mapping")
async def upload_asin_mapping(file: UploadFile = File(...), user=Depends(require_admin)):
    content = await file.read()
    rows = parse_asin_mapping(content, file.filename or "")
    if not rows:
        raise HTTPException(status_code=400, detail="No valid rows. File must have 'asin' + 'merchant_sku' OR (SKU + Leroy Merlin ID + Amazon ASIN) columns.")
    inserted = updated = 0
    inserted_keys: List[str] = []
    asin_legacy_count = 0
    for r in rows:
        r["updated_at"] = datetime.now(timezone.utc).isoformat()
        res = await db.sku_mappings.update_one(
            {"marketplace": r["marketplace"], "external_id": r["external_id"]},
            {"$set": r},
            upsert=True,
        )
        if res.upserted_id:
            inserted += 1
            inserted_keys.append(str(res.upserted_id))
        else:
            updated += 1
        if r["marketplace"] == "Amazon Vendor":
            await db.asin_mappings.update_one(
                {"asin": r["external_id"]},
                {"$set": {"asin": r["external_id"], "merchant_sku": r["merchant_sku"], "product_name": r.get("product_name", ""), "updated_at": r["updated_at"]}},
                upsert=True,
            )
            asin_legacy_count += 1
    await db.uploads.insert_one({
        "filename": file.filename, "source": "sku_mapping",
        "rows_total": len(rows), "inserted": inserted, "updated": updated,
        "uploaded_at": datetime.now(timezone.utc).isoformat(), "by": user["email"],
        "inserted_keys": inserted_keys, "target_collection": "sku_mappings",
    })
    remapped = await remap_amazon_orders()
    return {"rows_total": len(rows), "inserted": inserted, "updated": updated, "orders_remapped": remapped}


@router.get("/asin-mappings/unmapped")
async def unmapped_asins_csv(user=Depends(get_current_user)):
    """Return a downloadable CSV of Amazon-shape SKUs that still look like raw ASINs
    (i.e. never got remapped because they're missing from any uploaded mapping file).
    Column layout matches the 'combined' ASIN mapping template so the seller can fill
    the empty SKU / Leroy Merlin ID columns and re-upload it as-is.
    """
    pipeline = [
        {"$match": {"source": "amazon_po", "sku": {"$regex": "^B0[A-Z0-9]{7,}$"}}},
        {"$group": {
            "_id": "$sku",
            "product_name": {"$first": "$product_name"},
            "units": {"$sum": "$quantity"},
            "orders": {"$sum": 1},
        }},
        {"$sort": {"units": -1}},
    ]
    rows = await db.orders.aggregate(pipeline).to_list(50000)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["SKU", "Leroy Merlin ID", "Amazon ASIN", "amazon title", "units_sold", "orders"])
    for r in rows:
        w.writerow(["", "", r["_id"], r.get("product_name") or "", r.get("units", 0), r.get("orders", 0)])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=unmapped_amazon_asins.csv"},
    )


@router.get("/asin-mappings")
async def list_asin_mappings(search: Optional[str] = None, limit: int = 5000, user=Depends(get_current_user)):
    q: Dict[str, Any] = {}
    if search:
        s = re.escape(search)
        q["$or"] = [{"asin": {"$regex": s, "$options": "i"}}, {"merchant_sku": {"$regex": s, "$options": "i"}}]
    docs = await db.asin_mappings.find(q, {"_id": 0}).sort("updated_at", -1).to_list(limit)
    return docs


@router.get("/templates/asin-mapping")
async def asin_mapping_template(user=Depends(get_current_user)):
    pipeline = [
        {"$match": {"source": "amazon_po"}},
        {"$group": {"_id": "$asin", "product_name": {"$first": "$product_name"}, "units": {"$sum": "$quantity"}, "current_sku": {"$first": "$sku"}}},
        {"$sort": {"units": -1}},
    ]
    asins = await db.orders.aggregate(pipeline).to_list(10000)
    existing = {m["asin"]: m async for m in db.asin_mappings.find({}, {"_id": 0})}
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["asin", "merchant_sku", "product_name", "units_sold"])
    for a in asins:
        asin = a["_id"]
        if not asin:
            continue
        existing_map = existing.get(asin, {})
        merchant_sku = existing_map.get("merchant_sku") or (a.get("current_sku") if a.get("current_sku") != asin else "")
        w.writerow([asin, merchant_sku, a.get("product_name") or "", a.get("units", 0)])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=asin_mapping_template.csv"},
    )


@router.get("/templates/cost")
async def download_cost_template(user=Depends(get_current_user)):
    pipeline = [
        {"$group": {"_id": "$sku", "product_name": {"$first": "$product_name"}, "units": {"$sum": "$quantity"}}},
        {"$sort": {"units": -1}},
    ]
    skus = await db.orders.aggregate(pipeline).to_list(20000)
    costs_map = {c["sku"]: c async for c in db.costs.find({}, {"_id": 0})}
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["sku", "product_name", "cost_per_unit", "shipping_cost", "currency"])
    for s in skus:
        sku_id = s["_id"]
        c = costs_map.get(sku_id, {})
        w.writerow([
            sku_id,
            s.get("product_name") or c.get("product_name") or "",
            c.get("cost_per_unit", ""),
            c.get("shipping_cost", ""),
            c.get("currency", "EUR"),
        ])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=cost_template.csv"},
    )
