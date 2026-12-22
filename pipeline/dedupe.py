"""Merge the same offer seen on several platforms into one card. Never deletes anything."""
import re
from datetime import datetime, timedelta, timezone

from common import db
from pipeline import gemini

WINDOW = timedelta(days=14)
COMPARE_FIELDS = ("id", "description_ar", "offer_type", "price_before", "price_after", "discount_percent",
                  "discount_amount", "max_discount", "min_order", "promo_code", "channel", "ends_on", "city",
                  "items", "payment_method")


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
    card_1plus1 = not value and offer["offer_type"] == "bogo" and offer.get("payment_method")
    if card_1plus1:
        value = "1+1"            # one shop, one bank, buy one get one: that is the deal
    if not value:
        return None   # nothing solid to match on; the AI comparison still runs
    parts = [str(restaurant_id), offer["city"], offer["offer_type"], value, _num(offer.get("min_order"))]
    if offer.get("new_users_only"):
        parts.append("new")      # "50% first order" ≠ "50% on all orders"
    if offer.get("payment_method"):
        parts.append(offer["payment_method"])   # "20% with Alrajhi" ≠ "20% with STC Bank"
    if not card_1plus1 and offer.get("category") not in (None, "restaurants", "cafes", "delivery") and offer.get("items"):
        # one shop, many products at the same price (Amazon, Jarir…): the product tells them apart
        parts.append(re.sub(r"\W+", "", str(offer["items"][0]).lower())[:30])
    return "|".join(parts)


def cannot_be_same(new: dict, old: dict) -> bool:
    """Plainly different deals (18 vs 35 riyals, Alrajhi vs Riyad Bank): no need to ask the AI."""
    for k in ("price_after", "discount_percent", "discount_amount"):
        if new.get(k) is not None and old.get(k) is not None and float(new[k]) != float(old[k]):
            return True
    return any(new.get(k) and old.get(k) and new[k] != old[k] for k in ("payment_method", "promo_code"))


def find_match(offer: dict, restaurant_id: int | None, fp: str | None,
               same_post: set[int] = frozenset()) -> tuple[int | None, str]:
    """Return (existing offer id or None, match_method). same_post: cards this very post already made;
    a post lists its offers once each, so they're never duplicates of one another."""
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
    candidates = [c for c in candidates if c["id"] not in same_post and not cannot_be_same(offer, c)]
    if not candidates:
        return None, "new"
    existing = {c["id"]: {k: v for k, v in c.items() if k != "id" and v is not None} for c in candidates}
    for c in existing.values():     # films on now are search words, not part of the deal
        c["items"] = [i for i in c.get("items") or [] if not str(i).startswith("فيلم: ")]
    new = {k: offer.get(k) for k in COMPARE_FIELDS if k != "id" and offer.get(k) is not None}
    verdict = gemini.compare(new, existing)
    oid = verdict.get("offer_id")
    if verdict["decision"] in ("same", "unsure") and oid in existing:
        return oid, "ai_same" if verdict["decision"] == "same" else "ai_unsure"
    return None, "new"
