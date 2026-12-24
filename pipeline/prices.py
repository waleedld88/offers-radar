"""What an offer really costs, when it says so. Same rules as payOf() in dashboard/logic.js.

"50% off sofas" has no price: it must never count as "within 5 riyals" just because the database
works out that the smallest possible order costs nothing.
"""
import re

from pipeline.textnorm import norm_text

_ADDON = re.compile(r"(الثاني|الثانيه|الثالث|الثالثه|الحبه الثانيه)[^.،]{0,14} ب ?\d|(^| )و?(اضف|اضافه) [^.،]{0,40} ب ?\d"
                    r"|\d ?ريال (فقط )?عند شراء")
_NEEDS_PURCHASE = re.compile(r"(^| )(و?عند|مع|اشتر|اشتري|اطلب|بشراء|شراء|علي كل|لكل)( |$)")
FOOD = ("restaurants", "cafes", "delivery")


def known_pay(o: dict) -> float | None:
    """SAR you pay (or the least you can pay when the order has a minimum); None = the offer doesn't say."""
    text, after = norm_text(o.get("description_ar")), o.get("price_after")
    if after is not None and float(after) > 0:
        return None if _ADDON.search(text) else float(after)
    if o.get("offer_type") == "free_item" and after is not None and not _NEEDS_PURCHASE.search(text):
        return 0.0
    if o.get("min_order"):
        low = float(o["min_order"])
        if o.get("offer_type") == "percent" and o.get("discount_percent"):
            cut, cap = low * float(o["discount_percent"]) / 100, o.get("max_discount")
            return round(low - (min(cut, float(cap)) if cap is not None else cut), 2)
        if o.get("offer_type") == "amount_off" and o.get("discount_amount"):
            return round(max(low - float(o["discount_amount"]), 0), 2)
    return None


def fits(o: dict, budget: float) -> bool:
    """Worth telling you about at this budget: a stated price within it, or a discount on any food order."""
    pay = known_pay(o)
    if pay is not None:
        return pay <= budget
    return (o.get("category") or "restaurants") in FOOD and o.get("offer_type") in ("percent", "amount_off")
