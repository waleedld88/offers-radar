"""Merge the same offer seen on several platforms into one card. Never deletes anything."""
import re
from datetime import datetime, timedelta, timezone

from common import db
from pipeline import gemini

WINDOW = timedelta(days=14)
COMPARE_FIELDS = ("id", "description_ar", "offer_type", "price_before", "price_after", "discount_percent",
                  "discount_amount", "max_discount", "min_order", "promo_code", "channel", "ends_on", "city",
                  "items")


def _num(x) -> str:
    if x is None:
        return ""
    return f"{float(x):g}"


def fingerprint(offer: dict, restaurant_id: int | None) -> str | None:
    if restaurant_id is None:
        return None
    if offer["offer_type"] == "percent":
        value = _num(offer.get("discount_percent"))
    elif offer["offer_type"] == "amount_off":
        value = _num(offer.get("discount_amount"))
    else:
        value = _num(offer.get("price_after"))
    if not value:
        return None   # nothing solid to match on; the AI comparison still runs
    parts = [str(restaurant_id), offer["city"], offer["offer_type"], value, _num(offer.get("min_order"))]
    if offer.get("new_users_only"):
        parts.append("new")      # "50% first order" ≠ "50% on all orders"
    if offer.get("payment_method"):
        parts.append(offer["payment_method"])   # "20% with Alrajhi" ≠ "20% with STC Bank"
    if offer.get("category") not in (None, "restaurants", "cafes", "delivery") and offer.get("items"):
        # one shop, many products at the same price (Amazon, Jarir…): the product tells them apart
        parts.append(re.sub(r"\W+", "", str(offer["items"][0]).lower())[:30])
    return "|".join(parts)


def find_match(offer: dict, restaurant_id: int | None, fp: str | None) -> tuple[int | None, str]:
    """Return (existing offer id or None, match_method)."""
    if restaurant_id is None:
        return None, "new"
    since = (datetime.now(timezone.utc) - WINDOW).isoformat()
    if fp:
        hit = (db.client().table("offers").select("id").eq("fingerprint", fp).eq("hidden", False)
               .gte("first_seen_at", since).limit(1).execute().data)
        if hit:
            return hit[0]["id"], "fingerprint"
    candidates = (db.client().table("offers").select(",".join(COMPARE_FIELDS))
                  .eq("restaurant_id", restaurant_id).eq("hidden", False).gte("first_seen_at", since)
                  .order("first_seen_at", desc=True).limit(10).execute().data)
    if not candidates:
        return None, "new"
    existing = {c["id"]: {k: v for k, v in c.items() if k != "id" and v is not None} for c in candidates}
    new = {k: offer.get(k) for k in COMPARE_FIELDS if k != "id" and offer.get(k) is not None}
    verdict = gemini.compare(new, existing)
    oid = verdict.get("offer_id")
    if verdict["decision"] in ("same", "unsure") and oid in existing:
        return oid, "ai_same" if verdict["decision"] == "same" else "ai_unsure"
    return None, "new"
