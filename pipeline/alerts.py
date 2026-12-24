"""Telegram alerts.

Instant alert (once per offer) when a new offer is:
  - from a favorite restaurant (any price), or
  - matching one of your saved alerts ("pizza ≤ 25"), or
  - in alert_mode "smart": a big deal (you save ≥ big_deal_percent), or
  - in alert_mode "all": anything within budget.
No instant alerts during quiet hours; they go out after.
Once a day at digest_hour: the day's top 5 within budget + favorites' offers ending tomorrow.
"""
import html
import logging
from datetime import datetime, timedelta, timezone

from common import config, db
from pipeline import days, notify, prices

log = logging.getLogger("radar")
RIYADH = timezone(timedelta(hours=3), "Asia/Riyadh")   # Saudi Arabia: UTC+3 all year, no daylight saving
FRESH = timedelta(hours=24)    # changing the budget later doesn't re-alert old offers
DIGEST_SIZE = 5

PLATFORM_AR = {"google_news": "أخبار", "google_alerts": "تنبيهات قوقل", "web_search": "ويب",
               "instagram": "انستقرام", "tiktok": "تيك توك", "x": "إكس", "telegram": "تيليقرام",
               "snapchat": "سناب", "manual": "مرسل يدويًا", "other": "أخرى"}
PAYMENT_AR = {"alrajhi": "الراجحي", "snb": "الأهلي", "riyad_bank": "بنك الرياض", "sab": "ساب", "anb": "العربي",
              "alinma": "الإنماء", "albilad": "البلاد", "stc_bank": "STC Bank", "urpay": "urpay",
              "mokafaa": "مكافأة", "qitaf": "قطاف", "tamara": "تمارا", "tabby": "تابي", "mada": "مدى",
              "visa": "فيزا", "mastercard": "ماستركارد", "apple_pay": "Apple Pay"}


def _money(x) -> str:
    return f"{float(x):g}"


# ───────────────────────── message text ─────────────────────────

def format_message(o: dict, max_order: float | None, budget: float, notes: list[str] | None = None) -> str:
    e = html.escape
    star = "⭐ " if o.get("is_favorite") else ""
    lines = [f"{star}🍽 <b>{e(o['restaurant_name'])}</b>", e(o["description_ar"])]
    if o.get("is_favorite"):
        lines.append("من مطاعمك المفضلة")
    if o["offer_type"] in ("percent", "amount_off") and max_order:
        lines.append(f"💰 بـ {_money(budget)} ريال تقدر تطلب بقيمة {_money(max_order)} ريال")
    elif o.get("price_after") is not None:
        before = f"<s>{_money(o['price_before'])}</s> ← " if o.get("price_before") else ""
        lines.append(f"💰 {before}<b>{_money(o['price_after'])} ريال</b>")
    if o.get("new_users_only"):
        lines.append("🆕 لأول طلب فقط")
    if o.get("app_only"):
        lines.append("📱 من تطبيق المطعم فقط")
    if o.get("payment_method"):
        lines.append(f"💳 بشرط الدفع بـ {e(PAYMENT_AR.get(o['payment_method'], o['payment_method']))}")
    if o.get("birthday_reward"):
        lines.append("🎂 هدية يوم الميلاد")
    if o.get("min_order"):
        lines.append(f"الحد الأدنى للطلب: {_money(o['min_order'])} ريال")
    if o.get("promo_code"):
        lines.append(f"الكود: <code>{e(o['promo_code'])}</code>")
    if o.get("channel") and o["channel"] not in ("unknown", "in_store", "restaurant_app"):
        lines.append(f"عن طريق: {e(o['channel'])}")
    if o.get("ends_on"):
        lines.append(f"ينتهي: {o['ends_on']}")
    city = {"riyadh": "الرياض", "tabuk": "تبوك"}.get(o["city"], "")
    if o.get("distance_km") is not None:
        city = f"{city} · أقرب فرع {o['distance_km']:.1f} كم".strip(" ·")
    if city:
        lines.append(f"📍 {city}")
    lines += notes or []
    links = [f'<a href="{e(s["url"])}">{PLATFORM_AR.get(s["platform"], s["platform"])}</a>'
             for s in (o.get("sources") or []) if s.get("url")]
    if links:
        lines.append("المصدر: " + " · ".join(links))
    if config.DASHBOARD_URL:
        lines.append(f'<a href="{e(config.DASHBOARD_URL)}">كل العروض</a>')
    return "\n".join(lines)


def discount_ratio(o: dict, max_order: float | None, you_save: float | None) -> float | None:
    """Share of the value you don't pay: 0.5 = half price."""
    if o["offer_type"] == "percent" and o.get("discount_percent") is not None and not o.get("max_discount"):
        return float(o["discount_percent"]) / 100
    if max_order and you_save is not None:
        return float(you_save) / float(max_order)
    if o.get("price_before") and o.get("price_after") is not None:
        return 1 - float(o["price_after"]) / float(o["price_before"])
    return None


def history_notes(o: dict, past: list[dict]) -> list[str]:
    """⑤ Compare with the same restaurant's earlier offers (past = offers seen before this one)."""
    notes = []
    same = [p for p in past if o.get("fingerprint") and p.get("fingerprint") == o["fingerprint"]]
    if len(same) >= 2:
        last = max(p["first_seen_at"] for p in same)[:10]
        notes.append(f"🔁 هذا العرض يتكرر ({len(same)} مرات قبل، آخرها {last})، لا تستعجل")
    mine = discount_ratio(o, None, None)
    theirs = [r for r in (discount_ratio(p, None, None) for p in past) if r is not None]
    if mine is not None and len(theirs) >= 2 and mine > max(theirs):
        notes.append(f"🔥 أقوى عرض شفناه من {html.escape(o['restaurant_name'])}")
    return notes


# ───────────────────────── sending ─────────────────────────
# Dashboard 🔔 list + phone push (+ Telegram only if configured): see pipeline/notify.py

def send_everywhere(text: str, offer_id: int | None = None, kind: str = "offer") -> None:
    notify.deliver(text, offer_id, kind)


# ───────────────────────── settings & queries ─────────────────────────

def load_settings() -> dict:
    rows = db.client().table("settings").select("key,value").execute().data or []
    s = {r["key"]: r["value"] for r in rows}
    home = s.get("home_location") or {}
    return {
        "budget": float(s.get("budget", 20)),
        "mode": s.get("alert_mode", "smart"),
        "digest_hour": int(s.get("digest_hour", 12)),
        "quiet": tuple(s.get("quiet_hours") or (0, 8)),
        "big_deal": float(s.get("big_deal_percent", 40)) / 100,
        "cards": s.get("my_cards") or None,
        "lat": home.get("lat"), "lon": home.get("lon"),
        "max_km": s.get("max_distance_km"),
        "last_digest": s.get("state:last_digest"),
    }


def within_budget(st: dict, budget: float, query: str | None = None) -> list[dict]:
    rows = db.client().rpc("offers_within_budget", {
        "p_budget": budget, "p_query": query, "p_cards": st["cards"],
        "p_lat": st["lat"], "p_lon": st["lon"], "p_max_km": st["max_km"]}).execute().data or []
    return [r for r in rows if prices.fits(r["offer"], budget)]   # "50% off sofas" is not a 20-riyal deal


def in_quiet_hours(now: datetime, quiet: tuple) -> bool:
    start, end = quiet
    return start <= now.hour < end if start <= end else (now.hour >= start or now.hour < end)


def _fresh(o: dict, cutoff: datetime) -> bool:
    return not o.get("expired") and datetime.fromisoformat(o["first_seen_at"]) >= cutoff


def _past_offers(restaurant_id: int | None, before: str) -> list[dict]:
    if restaurant_id is None:
        return []
    since = (datetime.now(timezone.utc) - timedelta(days=180)).isoformat()
    return (db.client().table("offers")
            .select("fingerprint,first_seen_at,offer_type,discount_percent,max_discount,price_before,price_after")
            .eq("restaurant_id", restaurant_id).lt("first_seen_at", before).gte("first_seen_at", since)
            .execute().data or [])


# ───────────────────────── instant alerts ─────────────────────────

def pick_instant(st: dict, cutoff: datetime) -> dict[int, tuple[dict, float | None, list[str]]]:
    """offer id → (offer, max_order, reasons) for offers that deserve an instant alert."""
    picked: dict[int, tuple[dict, float | None, list[str]]] = {}

    def add(o, max_order, reason, dist=None):
        if dist is not None:
            o["distance_km"] = dist
        entry = picked.setdefault(o["id"], (o, max_order, []))
        if reason and reason not in entry[2]:
            entry[2].append(reason)

    for r in within_budget(st, st["budget"]):
        o = r["offer"]
        if o.get("alerted_at") or not _fresh(o, cutoff):
            continue
        ratio = discount_ratio(o, r.get("max_order_value"), r.get("you_save"))
        if st["mode"] == "all":
            add(o, r.get("max_order_value"), None, r.get("distance_km"))
        elif ratio is not None and ratio >= st["big_deal"]:
            add(o, r.get("max_order_value"), f"🔥 توفر {round(ratio * 100)}%", r.get("distance_km"))

    for o in (db.client().table("offers_view").select("*").eq("is_favorite", True).is_("alerted_at", "null")
              .gte("first_seen_at", cutoff.isoformat()).execute().data or []):
        if _fresh(o, cutoff):
            add(o, None, None)

    for sa in (db.client().table("saved_alerts").select("*").eq("active", True).execute().data or []):
        for r in within_budget(st, float(sa["max_pay"]), sa.get("query")):
            o = r["offer"]
            if o.get("alerted_at") or not _fresh(o, cutoff) or (sa.get("city") and o["city"] != sa["city"]):
                continue
            add(o, r.get("max_order_value"), f"🔔 تنبيهك: {html.escape(sa['label'])}", r.get("distance_km"))
    return picked


def send_instant(st: dict, now: datetime) -> int:
    if in_quiet_hours(now.astimezone(RIYADH), st["quiet"]):
        return 0
    cutoff = now - FRESH
    sent = 0
    for oid, (o, max_order, reasons) in pick_instant(st, cutoff).items():
        # Claim first: only the run that flips alerted_at from null sends the message.
        claimed = (db.client().table("offers").update({"alerted_at": now.isoformat()})
                   .eq("id", oid).is_("alerted_at", "null").execute().data)
        if not claimed:
            continue
        try:
            notes = reasons + history_notes(o, _past_offers(o.get("restaurant_id"), o["first_seen_at"]))
            budget = st["budget"]
            send_everywhere(format_message(o, max_order, budget, notes), oid, "offer")
            sent += 1
        except Exception:  # noqa: BLE001
            log.exception("alert failed for offer %s; un-claiming so the next run retries", oid)
            db.client().table("offers").update({"alerted_at": None}).eq("id", oid).execute()
    return sent


# ───────────────────────── daily digest ─────────────────────────

def build_digest(st: dict, now: datetime) -> str | None:
    cutoff = now - FRESH
    today = now.astimezone(RIYADH).date()
    top = [r for r in within_budget(st, st["budget"])
           if _fresh(r["offer"], cutoff) and days.runs_on(r["offer"], today)][:DIGEST_SIZE]
    tomorrow = (now.astimezone(RIYADH).date() + timedelta(days=1)).isoformat()
    ending = (db.client().table("offers_view").select("restaurant_name,description_ar,ends_on")
              .eq("is_favorite", True).eq("ends_on", tomorrow).execute().data or [])
    if not top and not ending:
        return None
    e = html.escape
    lines = [f"🍽 <b>أفضل عروض اليوم بميزانية {_money(st['budget'])} ريال</b>"]
    for i, r in enumerate(top, 1):
        o = r["offer"]
        if o["offer_type"] in ("percent", "amount_off") and r.get("max_order_value"):
            price = f"تطلب بقيمة {_money(r['max_order_value'])}"
        else:
            price = f"{_money(o['price_after'])} ريال" if o.get("price_after") is not None else ""
        dist = f" · {r['distance_km']:.1f} كم" if r.get("distance_km") is not None else ""
        lines.append(f"{i}. <b>{e(o['restaurant_name'])}</b>: {e(o['description_ar'])} ({price}{dist})")
    if ending:   # ④
        lines.append("\n⏰ <b>تنتهي بكرة من مطاعمك المفضلة</b>")
        lines += [f"• <b>{e(o['restaurant_name'])}</b>: {e(o['description_ar'])}" for o in ending]
    if config.DASHBOARD_URL:
        lines.append(f'\n<a href="{e(config.DASHBOARD_URL)}">كل العروض</a>')
    return "\n".join(lines)


def send_digest(st: dict, now: datetime) -> bool:
    local = now.astimezone(RIYADH)
    today = local.date().isoformat()
    if local.hour < st["digest_hour"] or st["last_digest"] == today:
        return False
    db.set_setting("state:last_digest", today)     # mark first: never send twice
    text = build_digest(st, now)
    if text:
        send_everywhere(text, None, "digest")
    return bool(text)


def send_new(now: datetime | None = None) -> int:
    now = now or datetime.now(timezone.utc)
    st = load_settings()
    sent = send_instant(st, now)
    if send_digest(st, now):
        sent += 1
    return sent
