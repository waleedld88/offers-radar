"""Offline tests for the 10 feature ideas (no network, no Supabase)."""
from datetime import date, datetime, timezone

from pipeline import alerts, dedupe, seasons
from tests.test_pipeline import _load_script


def test_quiet_hours():
    q = (0, 8)
    assert alerts.in_quiet_hours(datetime(2026, 12, 20, 3), q)
    assert not alerts.in_quiet_hours(datetime(2026, 12, 20, 12), q)
    assert alerts.in_quiet_hours(datetime(2026, 12, 20, 23), (22, 7))     # window across midnight
    assert not alerts.in_quiet_hours(datetime(2026, 12, 20, 9), (22, 7))


def test_discount_ratio():
    assert alerts.discount_ratio({"offer_type": "percent", "discount_percent": 50}, None, None) == 0.5
    capped = {"offer_type": "percent", "discount_percent": 50, "max_discount": 20}
    assert round(alerts.discount_ratio(capped, 70, 20), 3) == 0.286          # cap limits the real saving
    fixed = {"offer_type": "fixed_price", "price_before": 25, "price_after": 15}
    assert alerts.discount_ratio(fixed, None, None) == 0.4


def test_history_notes():
    o = {"restaurant_name": "البيك", "offer_type": "percent", "discount_percent": 60, "fingerprint": "1|riyadh|percent|60|"}
    past = [{"offer_type": "percent", "discount_percent": 30, "fingerprint": "x", "first_seen_at": "2026-10-01T00:00"},
            {"offer_type": "percent", "discount_percent": 40, "fingerprint": "y", "first_seen_at": "2026-11-01T00:00"}]
    assert any("أقوى عرض" in n for n in alerts.history_notes(o, past))
    repeat = past + [{**p, "fingerprint": o["fingerprint"], "discount_percent": 60} for p in past]
    notes = alerts.history_notes(o, repeat)
    assert any("يتكرر" in n for n in notes) and not any("أقوى" in n for n in notes)


def test_message_payment_birthday_distance():
    o = {"restaurant_name": "ستاربكس", "description_ar": "قهوة مجانية يوم ميلادك", "offer_type": "free_item",
         "city": "riyadh", "payment_method": "stc_bank", "birthday_reward": True, "distance_km": 2.345}
    msg = alerts.format_message(o, None, 20, ["🔔 تنبيهك: قهوة"])
    assert "STC Bank" in msg and "هدية يوم الميلاد" in msg and "2.3 كم" in msg and "تنبيهك" in msg


def test_fingerprint_separates_card_offers():
    base = {"offer_type": "percent", "city": "riyadh", "discount_percent": 20}
    assert dedupe.fingerprint({**base, "payment_method": "alrajhi"}, 1) != dedupe.fingerprint(base, 1)


def test_seasons():
    assert "عروض رمضان مطاعم الرياض" in seasons.active_keywords(date(2027, 2, 15))
    assert seasons.active_keywords(date(2027, 7, 1)) == []
    assert seasons.active(date(2027, 9, 16))[0][0] == "اليوم الوطني"      # starts 5 days early


def test_digest_once_per_day(monkeypatch):
    sent = []
    monkeypatch.setattr(alerts, "build_digest", lambda st, now: "digest")
    monkeypatch.setattr(alerts, "send_everywhere", lambda text, offer_id=None, kind="offer": sent.append(text))
    monkeypatch.setattr(alerts.db, "set_setting", lambda k, v: None)
    st = {"digest_hour": 12, "last_digest": None}
    morning = datetime(2026, 12, 20, 6, tzinfo=timezone.utc)        # 09:00 Riyadh
    noon = datetime(2026, 12, 20, 9, 30, tzinfo=timezone.utc)       # 12:30 Riyadh
    assert not alerts.send_digest(st, morning)
    assert alerts.send_digest(st, noon) and sent == ["digest"]
    assert not alerts.send_digest({**st, "last_digest": "2026-12-20"}, noon)


def test_osm_branches_and_prefix_match():
    imp = _load_script("import_osm")
    els = [{"type": "node", "id": 1, "lat": 24.7, "lon": 46.6, "tags": {"name": "كودو", "name:en": "Kudu"}},
           {"type": "way", "id": 2, "center": {"lat": 24.8, "lon": 46.7}, "tags": {"name": "Kudu"}},
           {"type": "node", "id": 3, "lat": 24.9, "lon": 46.8, "tags": {"name": "Sha Shawarma Ar Rawdah"}}]
    groups = {g["name_en"]: g for g in imp.group_places(els)}
    assert len(groups["Kudu"]["branches"]) == 2 and groups["Kudu"]["branches"][1]["osm_id"] == "way/2"
    by_alias = {"shashawarma": {"id": 9, "aliases": ["shashawarma"]}}
    assert imp.find_existing(["shashawarmaarrawdah"], by_alias, ["shashawarma"])["id"] == 9
    assert imp.find_existing(["kudu"], by_alias, ["shashawarma"]) is None


def test_order_link_must_be_in_post():
    from pipeline.process import real_link
    post = "خصم 30% اطلب الحين https://jahez.net/r/albaik."
    assert real_link("https://jahez.net/r/albaik", post) == "https://jahez.net/r/albaik"
    assert real_link("https://jahez.net/r/albaik.", post) == "https://jahez.net/r/albaik"   # trailing dot dropped
    assert real_link("https://made-up.example/offer", post) is None                        # not in the post
    assert real_link("javascript:alert(1)", post) is None and real_link(None, post) is None


def test_pull_summary_does_not_claim_other_restaurants():
    from pipeline.pull import summary
    fresh = [{"restaurant_label": "برجر فيول", "description_ar": "بطاطس مجانية"},
             {"restaurant_label": "دومينوز", "description_ar": "دبلها بريال"},
             {"restaurant_label": "برجر فيول", "description_ar": "هدية يوم الميلاد"}]
    body = summary(fresh, "سيجنتشر")
    assert body.startswith("ما لقيت عروض لـ«سيجنتشر»")
    assert "3 عروض من مطاعم ثانية" in body and "برجر فيول، دومينوز" in body


def test_pull_summary_counts_the_searched_restaurant():
    from pipeline.pull import summary
    fresh = [{"restaurant_label": "بيتزا هت", "description_ar": "خصم 50%"},
             {"restaurant_label": "دومينوز", "description_ar": "دبلها"}]
    body = summary(fresh, "بيتزا هت")
    assert body.startswith("لقيت عرض واحد لـ«بيتزا هت»")
    assert "عرض واحد من مطاعم ثانية (دومينوز)" in body
    assert summary([], None).startswith("دوّرت وما لقيت")
    assert summary(fresh, None) == "لقيت عرضين جديد: بيتزا هت، دومينوز"
