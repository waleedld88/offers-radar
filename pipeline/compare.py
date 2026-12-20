"""Before you order: is there a cheaper way?

  python -m pipeline.compare "البيك" 45            # restaurant + order total
  python -m pipeline.compare "البيك" 45 --food "دجاج"
  python -m pipeline.compare --food pizza 60        # no restaurant chosen yet

Checks (1) offers for the same restaurant that make this order cheaper (code, app, card…), and
(2) cheaper alternatives for the same kind of food. The Telegram bot (phase 5) calls check() for
"البيك 45" messages and cart screenshots.
"""
import argparse
import html
from collections import Counter

from common import db
from pipeline import alerts, restaurants

MAX_ALTERNATIVES = 3
MIN_SAVING = 1.0   # SAR; ignore "cheaper by 20 halalas"


def pay_for_order(o: dict, total: float) -> float | None:
    """What you'd pay for an order worth `total` with offer `o`; None if the offer doesn't apply."""
    min_order = float(o.get("min_order") or 0)
    if o["offer_type"] == "percent" and o.get("discount_percent") is not None:
        if total < min_order:
            return None
        cap = float(o["max_discount"]) if o.get("max_discount") is not None else float("inf")
        return round(total - min(total * float(o["discount_percent"]) / 100, cap), 2)
    if o["offer_type"] == "amount_off" and o.get("discount_amount") is not None:
        if total < min_order:
            return None
        return round(max(total - float(o["discount_amount"]), 0), 2)
    if o.get("price_after") is not None:
        return float(o["price_after"])          # a fixed-price meal: compare its price directly
    return None


def _usable(o: dict, st: dict) -> bool:
    if o.get("expired"):
        return False
    cards = st.get("cards")
    return not (o.get("payment_method") and cards and o["payment_method"] not in cards)


def _conditions(o: dict) -> str:
    bits = []
    if o.get("promo_code"):
        bits.append(f"الكود <code>{html.escape(o['promo_code'])}</code>")
    if o.get("app_only") or o.get("channel") == "restaurant_app":
        bits.append("من تطبيق المطعم")
    elif o.get("channel") and o["channel"] not in ("unknown", "in_store"):
        bits.append(f"عن طريق {html.escape(o['channel'])}")
    if o.get("payment_method"):
        bits.append(f"الدفع بـ {alerts.PAYMENT_AR.get(o['payment_method'], o['payment_method'])}")
    if o.get("new_users_only"):
        bits.append("لأول طلب فقط")
    if o.get("min_order"):
        bits.append(f"الحد الأدنى {alerts._money(o['min_order'])}")
    return "، ".join(bits)


def same_restaurant_options(rest_id: int, total: float, st: dict) -> list[tuple[float, dict]]:
    offers = (db.client().table("offers_view").select("*").eq("restaurant_id", rest_id).execute().data or [])
    out = []
    for o in offers:
        if not _usable(o, st) or o["offer_type"] not in ("percent", "amount_off"):
            continue        # fixed-price meals at the same place are a different order, shown as alternatives
        pay = pay_for_order(o, total)
        if pay is not None and total - pay >= MIN_SAVING:
            out.append((pay, o))
    return sorted(out, key=lambda x: x[0])


def guess_food(rest_id: int | None) -> str | None:
    """The food this restaurant usually offers, from its past offers' tags."""
    if rest_id is None:
        return None
    rows = (db.client().table("offers").select("food_tags").eq("restaurant_id", rest_id).limit(30).execute().data or [])
    tags = Counter(t for r in rows for t in (r.get("food_tags") or []) if t != "other")
    return tags.most_common(1)[0][0] if tags else None


def alternatives(food: str, total: float, st: dict, exclude_id: int | None) -> list[tuple[float, dict, float | None]]:
    rows = db.client().rpc("offers_within_budget", {
        "p_budget": total, "p_query": food, "p_cards": st.get("cards"),
        "p_lat": st.get("lat"), "p_lon": st.get("lon"), "p_max_km": st.get("max_km")}).execute().data or []
    out = []
    for r in rows:
        o = r["offer"]
        if o.get("restaurant_id") == exclude_id or not _usable(o, st):
            continue
        pay = pay_for_order(o, total)
        if pay is not None and total - pay >= MIN_SAVING:
            out.append((pay, o, r.get("distance_km")))
    return sorted(out, key=lambda x: x[0])[:MAX_ALTERNATIVES]


def check(restaurant: str | None, total: float, food: str | None = None) -> str:
    """The bot's reply text (Arabic, Telegram HTML)."""
    st = alerts.load_settings()
    e = html.escape
    rest = restaurants.lookup(restaurant) if restaurant else None
    rid = rest["id"] if rest else None
    name = rest["name_ar"] if rest else (restaurant or "")
    lines = [f"🧾 <b>{e(name) or 'طلبك'}</b> بـ {alerts._money(total)} ريال"]
    if restaurant and not rest:
        lines.append("ما عرفت المطعم، بدور على بدائل بس.")

    found = False
    if rid is not None:
        for pay, o in same_restaurant_options(rid, total, st)[:2]:
            found = True
            lines.append(f"💡 <b>نفس المطعم أرخص:</b> تدفع <b>{alerts._money(pay)}</b> بدل {alerts._money(total)} "
                         f"(توفر {alerts._money(total - pay)})\n   {e(o['description_ar'])}"
                         + (f"\n   {_conditions(o)}" if _conditions(o) else ""))

    food = food or guess_food(rid)
    if food:
        for pay, o, km in alternatives(food, total, st, rid):
            found = True
            dist = f" · {km:.1f} كم" if km is not None else ""
            what = ("وجبة بـ" if o["offer_type"] not in ("percent", "amount_off") else "طلب بنفس القيمة تدفع فيه")
            lines.append(f"🔄 <b>بديل أرخص: {e(o['restaurant_name'])}</b>{dist}\n   {what} <b>{alerts._money(pay)}</b> ريال: "
                         f"{e(o['description_ar'])}" + (f"\n   {_conditions(o)}" if _conditions(o) else ""))

    if not found:
        lines.append("✅ ما لقيت أرخص من كذا. اطلب وأنت مرتاح.")
    return "\n".join(lines)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("restaurant", nargs="?")
    p.add_argument("total", type=float)
    p.add_argument("--food")
    a = p.parse_args()
    print(check(a.restaurant, a.total, a.food))


if __name__ == "__main__":
    main()
