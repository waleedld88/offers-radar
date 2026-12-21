"""Turn raw items into offers: prefilter → Gemini → restaurant → dedupe → offers/offer_sources."""
import logging
import re
from datetime import date, datetime, timezone

from common import config, db
from common.runs import RunStats
from pipeline.textnorm import skeleton
from pipeline import dedupe, gemini, prefilter, restaurants
from pipeline.categories import IDS as CATEGORY_IDS

log = logging.getLogger("radar")
KEEP_CITIES = {"riyadh", "tabuk", "unknown"}
OFFER_FIELDS = ("price_before", "price_after", "discount_percent", "discount_amount", "max_discount",
                "min_order", "promo_code", "channel", "starts_on", "ends_on", "items", "food_tags",
                "new_users_only", "app_only", "payment_method", "birthday_reward", "order_url", "category")


def price_clear(o: dict) -> bool:
    """Can we work out what you pay? Same rule as offer_min_pay() in schema.sql."""
    if o["offer_type"] == "percent":
        return o.get("discount_percent") is not None
    if o["offer_type"] == "amount_off":
        return o.get("discount_amount") is not None
    return o.get("price_after") is not None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _finish(item_id: int, **fields) -> None:
    db.client().table("raw_items").update({"processed_at": _now(), **fields}).eq("id", item_id).execute()


def save_offer(o: dict, item: dict) -> tuple[int, str]:
    """Create a new offer card or attach this post to an existing one. Returns (offer id, match method)."""
    rid = restaurants.resolve(o.get("restaurant_name_ar"), o.get("restaurant_name_en"), o.get("restaurant_handle"))
    fp = dedupe.fingerprint(o, rid)
    existing_id, method = dedupe.find_match(o, rid, fp)
    thumb = (item.get("media_urls") or [None])[0]
    if existing_id:
        update = {"last_seen_at": _now()}
        if method == "ai_unsure":
            update["possible_duplicate"] = True
        current = db.client().table("offers").select("thumbnail_url,ends_on").eq("id", existing_id).execute().data[0]
        if thumb and not current["thumbnail_url"]:
            update["thumbnail_url"] = thumb
        if o.get("ends_on") and not current["ends_on"]:
            update["ends_on"] = o["ends_on"]
        db.client().table("offers").update(update).eq("id", existing_id).execute()
        offer_id = existing_id
    else:
        row = {
            "restaurant_id": rid,
            "restaurant_label": o.get("restaurant_name_ar") or o.get("restaurant_name_en")
                                or o.get("restaurant_handle")
                                or ("مطعم غير معروف" if o.get("category") in (None, "restaurants") else "غير معروف"),
            "city": o["city"], "description_ar": o["description_ar"], "offer_type": o["offer_type"],
            "confidence": o.get("confidence"), "price_clear": price_clear(o), "fingerprint": fp,
            "thumbnail_url": thumb, **{k: o.get(k) for k in OFFER_FIELDS if o.get(k) not in (None, [])},
        }
        offer_id = db.client().table("offers").insert(row).execute().data[0]["id"]
    db.client().table("offer_sources").upsert(
        {"offer_id": offer_id, "raw_item_id": item["id"], "platform": item["platform"],
         "url": item.get("url"), "match_method": method},
        on_conflict="offer_id,raw_item_id", ignore_duplicates=True).execute()
    return offer_id, method


_ITEM_NOISE = re.compile(r"\(.*?\)|بسعر مخفض|بسعر خاص|عرض خاص|عرض على|عرض|خصم \d+%? ?(على)?|ب?\d+([.,]\d+)? ?(ريال|ر\.س\.?)")


def item_key(description: str | None) -> str:
    """'عرض تشيكن برجر بسعر مخفض' / 'تشيكن برجر (للمسجلين…)' → the same key: the item's name only."""
    return skeleton(_ITEM_NOISE.sub(" ", description or ""))


def page_offers(item: dict) -> list[dict]:
    """Shown offers that earlier reads of this same official page created."""
    if item.get("collector") != "chain_sites" or not item.get("url"):
        return []
    ids = {r["offer_id"] for r in db.client().table("offer_sources").select("offer_id").eq("url", item["url"])
           .neq("raw_item_id", item["id"]).execute().data or []}
    if not ids:
        return []
    return db.client().table("offers").select("*").in_("id", list(ids)).eq("hidden", False).execute().data or []


MERGE_FILL = ("price_before", "price_after", "discount_percent", "discount_amount", "max_discount", "min_order",
              "promo_code", "ends_on", "starts_on")


def merge_into_page_offer(o: dict, item: dict, olds: list[dict]) -> int | None:
    """Re-read of a page: the same item keeps its card (and its prices, even if this read shows none);
    only information the old card lacks is added. Returns the card id, or None if it's a new item."""
    key = item_key(o.get("description_ar"))
    if len(key) < 3:
        return None
    old = next((x for x in olds if item_key(x["description_ar"]) == key), None)
    if not old:
        return None
    update = {"last_seen_at": _now(), **{k: o[k] for k in MERGE_FILL if o.get(k) is not None and old.get(k) is None}}
    note = re.search(r"\(للمسجلين[^)]*\)", o.get("description_ar") or "")
    if note and note.group(0) not in old["description_ar"]:
        update["description_ar"] = f"{old['description_ar']} {note.group(0)}"
    if o.get("app_only") and not old.get("app_only"):
        update["app_only"] = True
    db.client().table("offers").update(update).eq("id", old["id"]).execute()
    db.client().table("offer_sources").upsert(
        {"offer_id": old["id"], "raw_item_id": item["id"], "platform": item["platform"], "url": item.get("url"),
         "match_method": "page_reread"}, on_conflict="offer_id,raw_item_id", ignore_duplicates=True).execute()
    return old["id"]


def retire_old_page_offers(item: dict, kept: set[int]) -> int:
    """A restaurant's offers page was read again: its new version replaces the old one. Offers that came
    ONLY from earlier reads of this same page and aren't on it now are hidden (never deleted)."""
    if item.get("collector") != "chain_sites" or not item.get("url"):
        return 0
    t = db.client().table("offer_sources")
    old = {r["offer_id"] for r in t.select("offer_id").eq("url", item["url"]).neq("raw_item_id", item["id"])
           .execute().data or []} - kept
    hidden = 0
    for oid in old:
        urls = {r["url"] for r in t.select("url").eq("offer_id", oid).execute().data or []}
        if urls == {item["url"]}:
            db.client().table("offers").update({"hidden": True}).eq("id", oid).execute()
            hidden += 1
    return hidden


NO_END_DATE_DAYS = 14   # an offer with no end date, posted longer ago than this, is probably over


def still_running(o: dict, posted_on: str | None, today: date | None = None) -> bool:
    """Drop offers that already ended, and old posts with no end date."""
    today = today or datetime.now(timezone.utc).date()
    if o.get("ends_on"):
        try:
            return date.fromisoformat(o["ends_on"]) >= today
        except ValueError:
            return True
    if posted_on:
        try:
            return (today - date.fromisoformat(posted_on)).days <= NO_END_DATE_DAYS
        except ValueError:
            return True
    return True


def real_link(url: str | None, text: str | None) -> str | None:
    """Keep the AI's order link only if it's http(s) and really appears in the post (no invented links)."""
    url = (url or "").strip().rstrip(".,،)")
    if not url.lower().startswith(("http://", "https://")):
        return None
    return url if url in (text or "") else None


def process_item(item: dict) -> None:
    reason = prefilter.check(item.get("text"), item["collector"], bool(item.get("media_urls")),
                             restaurants.known_aliases())
    if reason:
        _finish(item["id"], status="rejected", reject_reason=reason)
        return
    posted_on = (item.get("posted_at") or "")[:10] or None
    result = gemini.extract(item.get("text") or "", item.get("media_urls") or [], item["platform"], posted_on)
    for o in result.get("offers") or []:
        if o.get("category") not in CATEGORY_IDS:
            o["category"] = "restaurants" if o.get("food_tags") else "other"
    offers = [o for o in result.get("offers") or [] if o.get("city") in KEEP_CITIES]
    if not result.get("is_restaurant_offer") or not offers:
        why = result.get("reject_reason") or ("other_city" if result.get("offers") else "not_offer")
        _finish(item["id"], status="rejected", reject_reason=why, extraction=result)
        return
    offers = [o for o in offers if still_running(o, posted_on)]
    if not offers:
        _finish(item["id"], status="rejected", reject_reason="expired", extraction=result)
        return
    kept, olds = set(), page_offers(item)
    for o in offers:
        o["order_url"] = real_link(o.get("order_url"), item.get("text"))
        kept.add(merge_into_page_offer(o, item, olds) or save_offer(o, item)[0])
    retire_old_page_offers(item, kept)
    _finish(item["id"], status="done", extraction=result, last_error=None)


def run(stats: RunStats) -> None:
    if not config.GEMINI_API_KEY:
        stats.notes.append("GEMINI_API_KEY not set: items kept pending until AI is enabled")
        return
    items = db.client().rpc("claim_raw_items", {"p_limit": config.GEMINI_MAX_PER_RUN * 3}).execute().data or []
    stats.items_found = len(items)
    for idx, item in enumerate(items):
        if gemini.calls >= config.GEMINI_MAX_PER_RUN:
            _release(items[idx:])
            stats.notes.append(f"Gemini per-run cap reached, {len(items) - idx} items left for next run")
            break
        try:
            process_item(item)
            stats.items_new += 1
        except (gemini.QuotaExhausted, gemini.ServiceUnavailable) as exc:
            _release(items[idx:])
            label = "Gemini quota hit (429)" if isinstance(exc, gemini.QuotaExhausted) else f"Gemini unavailable ({str(exc)[:80]})"
            stats.notes.append(f"{label}, {len(items) - idx} items left for next run")
            break
        except Exception as exc:  # noqa: BLE001 - keep the raw item, retry it later
            log.exception("item %s failed", item["id"])
            db.client().table("raw_items").update(
                {"status": "error", "last_error": f"{type(exc).__name__}: {exc}"[:1000]}).eq("id", item["id"]).execute()


def _release(items: list[dict]) -> None:
    for it in items:
        db.client().table("raw_items").update(
            {"status": "pending", "attempts": max(it["attempts"] - 1, 0)}).eq("id", it["id"]).execute()
