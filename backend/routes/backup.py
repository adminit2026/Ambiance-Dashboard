"""Full database export / import (admin only). Format: gzip of JSON lines {"c": collection, "d": extended-JSON doc}."""
import asyncio
import gzip
import json
import os
import re
import zlib
from datetime import datetime, timezone

from bson import json_util
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse

from core import db, logger, require_admin

router = APIRouter()

EXCLUDED = {"users", "login_attempts", "password_reset_tokens"}
IMPORT_DIR = "/tmp/db_imports"
IMPORT_STATUS: dict = {}


async def _collections():
    return sorted(c for c in await db.list_collection_names() if c not in EXCLUDED and not c.startswith("system."))


@router.get("/admin/db-export")
async def db_export(user=Depends(require_admin)):
    names = await _collections()

    async def gen():
        z = zlib.compressobj(6, zlib.DEFLATED, 31)
        for name in names:
            async for doc in db[name].find({}):
                line = f'{{"c": {json.dumps(name)}, "d": {json_util.dumps(doc)}}}\n'
                out = z.compress(line.encode())
                if out:
                    yield out
        yield z.flush()

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M")
    return StreamingResponse(gen(), media_type="application/gzip",
                             headers={"Content-Disposition": f"attachment; filename=ambiance-db-{stamp}.jsonl.gz"})


async def _import_file(path: str) -> dict:
    counts, batch, wiped = {}, {}, set()

    async def flush(name):
        if batch.get(name):
            await db[name].insert_many(batch[name], ordered=False)
            batch[name] = []

    with gzip.open(path, "rt", encoding="utf-8") as f:
        for raw in f:
            if raw.strip():
                json.loads(raw)["c"]
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for raw in f:
            if not raw.strip():
                continue
            rec = json_util.loads(raw)
            name = rec["c"]
            if name in EXCLUDED:
                continue
            if name not in wiped:
                await db[name].delete_many({})
                wiped.add(name)
            batch.setdefault(name, []).append(rec["d"])
            counts[name] = counts.get(name, 0) + 1
            if len(batch[name]) >= 500:
                await flush(name)
    for name in list(batch):
        await flush(name)
    return counts


@router.post("/admin/db-import/chunk")
async def db_import_chunk(
    upload_id: str = Form(...),
    index: int = Form(...),
    total: int = Form(...),
    confirm: str = Form(...),
    chunk: UploadFile = File(...),
    user=Depends(require_admin),
):
    if confirm != "REPLACE":
        raise HTTPException(400, "Import must be confirmed")
    if not re.fullmatch(r"[A-Za-z0-9_-]{6,64}", upload_id):
        raise HTTPException(400, "Invalid upload id")
    os.makedirs(IMPORT_DIR, exist_ok=True)
    path = os.path.join(IMPORT_DIR, f"{upload_id}.gz")
    with open(path, "wb" if index == 0 else "ab") as f:
        f.write(await chunk.read())
    if index < total - 1:
        return {"received": index + 1, "total": total}
    IMPORT_STATUS[upload_id] = {"state": "running"}

    async def run():
        try:
            counts = await _import_file(path)
            IMPORT_STATUS[upload_id] = {"state": "done", "collections": counts}
            logger.info("DB import by %s: %s", user["email"], counts)
        except (OSError, ValueError, KeyError, TypeError) as e:
            IMPORT_STATUS[upload_id] = {"state": "error", "detail": f"Not a valid Ambiance database export: {e}"}
        except Exception as e:
            logger.exception("DB import failed")
            IMPORT_STATUS[upload_id] = {"state": "error", "detail": str(e)}
        finally:
            os.remove(path)

    asyncio.create_task(run())
    return IMPORT_STATUS[upload_id]


@router.get("/admin/db-import/status/{upload_id}")
async def db_import_status(upload_id: str, user=Depends(require_admin)):
    return IMPORT_STATUS.get(upload_id) or {"state": "unknown"}
