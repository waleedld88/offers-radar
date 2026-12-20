"""A screenshot you upload from the dashboard ("صوّر وارفع"): an offer you saw inside any app.

The image goes to the public 'media' bucket, becomes a raw item from you (trusted: no word filter),
and is read by the AI right away so the offer shows on the dashboard within seconds.
"""
import hashlib
from datetime import datetime, timezone

from common import db
from common.models import RawItem
from pipeline import process

MAX_BYTES = 6 * 1024 * 1024
MIME_EXT = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}


def add(data: bytes, mime: str, note: str = "") -> dict:
    """Store, read and return {"status", "reason", "offers": [descriptions]}."""
    if mime not in MIME_EXT:
        raise ValueError("unsupported image type")
    if not data or len(data) > MAX_BYTES:
        raise ValueError("image too big or empty")
    digest = hashlib.sha256(data).hexdigest()[:24]
    url = db.upload_media(f"manual/{digest}.{MIME_EXT[mime]}", data, mime)
    item = RawItem(platform="manual", collector="manual_screenshot", external_key=f"shot:{digest}", url=None,
                   author="أنت", text=(note or "").strip()[:300] or None, media_urls=[url],
                   posted_at=datetime.now(timezone.utc))
    table = db.client().table("raw_items")
    found = table.select("*").eq("platform", "manual").eq("external_key", item.external_key).execute().data
    if found:   # same picture again: re-read it (maybe the AI was busy last time)
        row = table.update({"status": "pending", "reject_reason": None}).eq("id", found[0]["id"]).execute().data[0]
    else:
        row = table.insert(item.to_row()).execute().data[0]
    process.process_item(row)
    row = table.select("id,status,reject_reason").eq("id", row["id"]).execute().data[0]
    offers = (db.client().table("offer_sources").select("offers(description_ar)")
              .eq("raw_item_id", row["id"]).execute().data or [])
    return {"status": row["status"], "reason": row["reject_reason"],
            "offers": [o["offers"]["description_ar"] for o in offers if o.get("offers")]}
