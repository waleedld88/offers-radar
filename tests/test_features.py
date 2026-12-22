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
    assert "3 عروض من أماكن ثانية" in body and "برجر فيول، دومينوز" in body


def test_pull_summary_counts_the_searched_restaurant():
    from pipeline.pull import summary
    fresh = [{"restaurant_label": "بيتزا هت", "description_ar": "خصم 50%"},
             {"restaurant_label": "دومينوز", "description_ar": "دبلها"}]
    body = summary(fresh, "بيتزا هت")
    assert body.startswith("لقيت عرض واحد لـ«بيتزا هت»")
    assert "عرض واحد من أماكن ثانية (دومينوز)" in body
    assert summary([], None).startswith("دوّرت وما لقيت")
    assert summary(fresh, None) == "لقيت عرضين جديد: بيتزا هت، دومينوز"


def test_food_sentence_is_a_food_not_a_restaurant():
    from pipeline.foodwords import understand
    assert understand("مطاعم لحم بالرياض") == {"kind": "food", "subject": "لحم", "city": "riyadh"}
    assert understand("عروض لحوم في تبوك") == {"kind": "food", "subject": "لحم", "city": "tabuk"}
    assert understand("بيتزا")["kind"] == "food"
    assert understand("سيجنتشر") == {"kind": "restaurant", "subject": "سيجنتشر", "city": ""}
    assert understand("مطعم البيك بالرياض") == {"kind": "restaurant", "subject": "البيك", "city": "riyadh"}


def test_meat_search_fans_out_to_meat_dishes():
    from pipeline.pull import prepare
    state = {}
    focus, _, _ = prepare({"restaurant": "مطاعم لحم بالرياض"}, state)
    assert state["food"] == "لحم" and "followed" not in state   # not followed as a restaurant name
    assert "عروض برجر لحم الرياض" in focus and "عروض مشاوي الرياض" in focus and "عروض كبسة لحم الرياض" in focus
    assert not any("مطاعم لحم بالرياض" in q for q in focus)


def test_meat_summary_counts_only_meat_offers():
    from pipeline.foodwords import is_food_offer
    from pipeline.pull import summary
    beef = {"restaurant_label": "الرومانسية", "description_ar": "خصم 30% على كبسة لحم"}
    grill = {"restaurant_label": "شاورمر", "description_ar": "كباب بـ 15 ريال"}
    chicken_burger = {"restaurant_label": "هرفي", "description_ar": "برجر دجاج بـ 10"}
    assert is_food_offer(beef, "لحم") and is_food_offer(grill, "لحم") and not is_food_offer(chicken_burger, "لحم")
    body = summary([beef, grill, chicken_burger], None, "لحم")
    assert body.startswith("لقيت عرضين فيها لحم: الرومانسية، شاورمر.")
    assert "عرض واحد ثانية (هرفي)" in body
    assert summary([], None, "لحم").startswith("ما لقيت عروض جديدة فيها لحم")


def test_rice_and_meat_is_a_food_and_steak_is_a_word():
    from pipeline.foodwords import is_food_offer, understand
    assert understand("رز ولحم") == {"kind": "food", "subject": "لحم", "city": ""}
    assert understand("مشاوي و رز بتبوك") == {"kind": "food", "subject": "مشاوي", "city": "tabuk"}
    assert not is_food_offer({"description_ar": "4 أكواب وستيكرات هدية"}, "لحم")
    assert is_food_offer({"description_ar": "ستيك لحم بـ 49"}, "لحم")
    assert is_food_offer({"restaurant_label": "مشويات الريف", "description_ar": "خصم 20%"}, "مشاوي")


def test_category_searches_are_understood():
    from pipeline.foodwords import understand
    assert understand("عروض افلام بالرياض") == {"kind": "category", "subject": "افلام", "city": "riyadh",
                                                "category": "cinema"}
    assert understand("سوبرماركت")["category"] == "groceries"
    assert understand("جوالات")["category"] == "electronics"
    # a named product or movie is a thing to follow, not a whole category
    assert understand("ايفون 17 برو")["kind"] == "restaurant"
    assert understand("فيلم افاتار")["kind"] == "restaurant"


def test_category_pull_searches_the_category_and_reports_it():
    from pipeline.pull import prepare, summary
    state = {}
    focus, _, _ = prepare({"restaurant": "عروض افلام"}, state)
    assert state["category"] == "cinema" and "followed" not in state
    assert "خصم تذاكر سينما" in focus and not any("عروض افلام" in q for q in focus)   # screenings, not deals
    assert state["subject"] == "افلام"
    movie = {"restaurant_label": "موفي سينما", "description_ar": "تذكرتين بـ 50", "category": "cinema"}
    pizza = {"restaurant_label": "دومينوز", "description_ar": "بيتزا بـ 20", "category": "restaurants"}
    body = summary([movie, pizza], None, None, "افلام", "cinema")
    assert body.startswith("لقيت عرض واحد في «افلام»: موفي سينما.") and "(دومينوز)" in body


def test_dashboard_script_parses_as_a_module(tmp_path):
    """`node --check app.js` misses errors in a module; the page loads it as one."""
    import shutil, subprocess
    from pathlib import Path
    import pytest
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    copy = tmp_path / "app.mjs"
    copy.write_bytes((Path(__file__).parent.parent / "dashboard" / "app.js").read_bytes())
    done = subprocess.run(["node", "--check", str(copy)], capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr
