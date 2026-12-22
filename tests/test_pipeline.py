"""Offline tests: no network, no Supabase, no Gemini."""
from datetime import datetime, timezone

from collectors import rss
from common.urls import normalize_url
from pipeline import dedupe, prefilter
from pipeline.alerts import format_message
from pipeline.process import price_clear
from pipeline.restaurants import best_fuzzy
from pipeline.textnorm import name_key, norm_text


def test_norm_text_arabic():
    assert norm_text("وجبةٌ بـ ١٥ ريال") == "وجبه ب 15 ريال"
    assert norm_text("إفتتاح") == "افتتاح"


def test_name_key_aliases():
    assert name_key("مطعم البيك") == "البيك"
    assert name_key("@AlBaik") == "albaik"
    assert name_key("Albaik Restaurant") == "albaik"


def test_fuzzy_restaurant_match():
    rows = [{"id": 1, "aliases": ["البيك", "albaik"]}, {"id": 2, "aliases": ["هرفي", "herfy"]}]
    assert best_fuzzy({"albayk"}, rows) is None            # too different, no false merge
    assert best_fuzzy({"albaikk"}, rows)["id"] == 1        # typo
    assert best_fuzzy({"herfey"}, rows) is None or best_fuzzy({"herfey"}, rows)["id"] == 2


def test_url_normalization():
    a = normalize_url("https://www.instagram.com/p/ABC123/?igsh=xyz&utm_source=ig")
    b = normalize_url("https://instagram.com/p/ABC123")
    assert a == b
    assert normalize_url("https://twitter.com/x/status/1?s=20") == normalize_url("https://x.com/x/status/1")


def test_prefilter():
    assert prefilter.check("عرض اليوم: وجبة برجر بـ 15 ريال في الرياض", "rss", False) is None
    assert prefilter.check("خصم 50% على كل الطلبات من مطعم X", "rss", False) is None
    assert prefilter.check("عروض مطاعم جدة خصم 30%", "rss", False) == "other_city"
    assert prefilter.check("أخبار الطقس في الرياض", "rss", False) == "prefilter_no_offer_words"
    assert prefilter.check("", "telegram", True) is None            # image-only post goes to vision
    assert prefilter.check("anything", "telegram_bot", False) is None  # manual input always checked


def test_fingerprint():
    pct = {"offer_type": "percent", "city": "riyadh", "discount_percent": 50.0, "min_order": None}
    assert dedupe.fingerprint(pct, 7) == "7|riyadh|percent|50|"
    fixed = {"offer_type": "fixed_price", "city": "tabuk", "price_after": 15, "min_order": 30}
    assert dedupe.fingerprint(fixed, 3) == "3|tabuk|fixed_price|15|30"
    assert dedupe.fingerprint(fixed, None) is None
    assert dedupe.fingerprint({"offer_type": "bogo", "city": "riyadh"}, 3) is None
    first = {**pct, "new_users_only": True}
    assert dedupe.fingerprint(first, 7) == "7|riyadh|percent|50||new"   # differs from the regular 50%


def test_alert_message_first_order_app():
    o = {"restaurant_name": "كودو", "description_ar": "خصم 30% على أول طلب من تطبيق كودو", "offer_type": "percent",
         "discount_percent": 30, "city": "riyadh", "new_users_only": True, "app_only": True,
         "channel": "restaurant_app"}
    msg = format_message(o, 28.57, 20.0)
    assert "لأول طلب فقط" in msg and "من تطبيق المطعم فقط" in msg and "عن طريق" not in msg
    post = "حمل تطبيق كودو واحصل على خصم أول طلب"
    assert prefilter.check(post, "rss", False) is None                          # a discount: any kind counts
    assert prefilter.check(post, "rss", False, {"كودو", "kudu"}) is None       # known restaurant → keep
    assert prefilter.check("خصم 20% على باقات الجوال", "rss", False, {"كودو"}) is None   # telecom offer: keep


def test_prefilter_any_category():
    keep = ["عرض موفي سينما تذكرتين بـ 50 ريال", "عروض هايبر بنده لفترة محدودة", "ايفون 17 برو بخصم 15%",
            "اشتراك شاهد 3 شهور بسعر شهر", "عرض مطاعم ونديز"]
    for t in keep:
        assert prefilter.check(t, "rss", False) is None, t
    assert prefilter.check("عرض مسرحية الكبيرة أول في موسم الرياض", "rss", False) == "prefilter_weak_offer"
    assert prefilter.check("بنك يعلن عرض تمويل عقاري للموظفين", "rss", False) == "prefilter_not_consumer"
    assert prefilter.check("مناقصة نقل أمتعة الحجاج عروض الشركات", "rss", False) == "prefilter_not_consumer"


def test_price_clear():
    assert price_clear({"offer_type": "percent", "discount_percent": 30})
    assert not price_clear({"offer_type": "percent"})
    assert price_clear({"offer_type": "fixed_price", "price_after": 15})
    assert not price_clear({"offer_type": "bogo"})


def test_alert_message_discount():
    o = {"restaurant_name": "دومينوز", "description_ar": "خصم 50% على كل الطلبات", "offer_type": "percent",
         "city": "riyadh", "promo_code": "PIZZA50", "channel": "jahez",
         "sources": [{"platform": "instagram", "url": "https://instagram.com/p/1"}]}
    msg = format_message(o, 100.0, 50.0)
    assert "بـ 50 ريال تقدر تطلب بقيمة 100 ريال" in msg
    assert "PIZZA50" in msg and "انستقرام" in msg and "الرياض" in msg
    assert "المفضلة" not in msg


def test_alert_message_favorite_outside_budget():
    o = {"restaurant_name": "البيك", "description_ar": "وجبة عائلية بـ 89", "offer_type": "fixed_price",
         "price_before": 110, "price_after": 89, "city": "riyadh", "is_favorite": True}
    msg = format_message(o, None, 20.0)
    assert msg.startswith("⭐") and "من مطاعمك المفضلة" in msg and "89" in msg


def _load_script(name):
    import importlib.util, pathlib
    spec = importlib.util.spec_from_file_location(
        name, pathlib.Path(__file__).resolve().parent.parent / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_osm_name_cleanup():
    imp = _load_script("import_osm")
    assert imp.split_name("Sha Shawarma | شا شاورما") == ["Sha Shawarma", "شا شاورما"]
    assert imp.split_name("Coffee - Tea House") == ["Coffee - Tea House"]      # one language: keep whole
    assert imp.is_location_name("السلام مول") and imp.is_location_name("Riyadh Park Mall")
    assert not imp.is_location_name("مولتو") and not imp.is_location_name("Molto")


def test_favorites_name_split():
    import importlib.util, pathlib
    spec = importlib.util.spec_from_file_location(
        "favorites", pathlib.Path(__file__).resolve().parent.parent / "scripts" / "favorites.py")
    fav = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fav)
    assert fav.split_names(["البيك", "Albaik", "@albaik"]) == ("البيك", "Albaik", "@albaik")
    assert fav.split_names(["Herfy"]) == (None, "Herfy", None)


SAMPLE_FEED = b"""<?xml version="1.0"?><rss><channel>
<item><title>&#1593;&#1585;&#1590; &#1580;&#1583;&#1610;&#1583;</title><link>https://www.google.com/url?rct=j&amp;url=https://example.com/a&amp;ct=ga</link>
<guid>tag:google.com,2013:googlealerts/feed:1</guid><pubDate>Sat, 19 Dec 2026 10:00:00 GMT</pubDate>
<description>&lt;b&gt;offer&lt;/b&gt; text</description></item>
<item><title>old</title><link>https://example.com/old</link><pubDate>Sat, 31 Oct 2026 10:00:00 GMT</pubDate></item>
</channel></rss>"""


def test_parse_feed_unwraps_and_drops_old():
    items = rss.parse_feed(SAMPLE_FEED, "google_alerts", "rss", now=datetime(2026, 12, 20, tzinfo=timezone.utc))
    assert len(items) == 1
    assert items[0].url == "https://example.com/a"
    assert "offer text" in items[0].text and "<b>" not in items[0].text


def test_process_keeps_items_pending_when_ai_missing_or_down(monkeypatch):
    from common.runs import RunStats
    from pipeline import gemini, process

    stats = RunStats()
    monkeypatch.setattr(process.config, "GEMINI_API_KEY", None)
    monkeypatch.setattr(process.db, "client", lambda: (_ for _ in ()).throw(AssertionError("should not claim")))
    process.run(stats)
    assert stats.items_found == 0 and any("GEMINI_API_KEY" in n for n in stats.notes)

    released = []
    class FakeRpc:
        def execute(self):
            return type("R", (), {"data": [{"id": 1, "attempts": 1}, {"id": 2, "attempts": 1}]})()
    class FakeClient:
        def rpc(self, name, params): return FakeRpc()
    monkeypatch.setattr(process.config, "GEMINI_API_KEY", "k")
    monkeypatch.setattr(process.db, "client", lambda: FakeClient())
    monkeypatch.setattr(process, "_release", lambda items: released.extend(items))
    monkeypatch.setattr(process, "process_item", lambda item: (_ for _ in ()).throw(gemini.ServiceUnavailable("503")))
    stats2 = RunStats()
    process.run(stats2)
    assert [i["id"] for i in released] == [1, 2]
    assert any("unavailable" in n for n in stats2.notes)


def test_gemini_falls_back_to_the_next_model(monkeypatch):
    from google.genai import errors
    from pipeline import gemini
    tried = []

    class Resp:
        text = '{"ok": true}'

    class Models:
        def generate_content(self, model, contents, config):
            tried.append(model)
            if model == "a":
                raise errors.APIError(503, {"error": {"message": "busy"}})
            if model == "b":
                raise errors.APIError(429, {"error": {"message": "quota"}})
            return Resp()

    class Client:
        models = Models()

    monkeypatch.setattr(gemini.config, "GEMINI_MODELS", ["a", "b", "c"])
    monkeypatch.setattr(gemini, "client", lambda: Client())
    monkeypatch.setattr(gemini._limiter, "wait", lambda: None)
    monkeypatch.setattr(gemini.db, "bump_usage", lambda *a: None)
    monkeypatch.setattr(gemini, "_spent", set())
    assert gemini._generate(["x"], {}) == {"ok": True} and tried == ["a", "b", "c"]
    tried.clear()
    assert gemini._generate(["x"], {}) == {"ok": True} and tried == ["a", "c"]   # b out of quota: skipped


def test_bank_named_in_the_text_wins_and_unknown_banks_get_none():
    from pipeline.process import fix_names
    o = {"restaurant_name_ar": "موڤي سينما", "description_ar": "التذكرة الثانية مجاناً ببطاقات الراجحي", "payment_method": "snb"}
    fix_names(o)
    assert o["payment_method"] == "alrajhi" and o["restaurant_name_ar"] == "موفي سينما"
    o = {"description_ar": "تذكرة بـ18 ريال ببطاقة بنك الإمارات دبي الوطني", "payment_method": "visa"}
    fix_names(o)
    assert o["payment_method"] == "enbd"
    o = {"description_ar": "خصم 20% ببطاقات بنك الخليج الدولي", "payment_method": "visa"}
    fix_names(o)
    assert o["payment_method"] is None
    o = {"description_ar": "خصم 20% في حسابي", "payment_method": None}
    fix_names(o)
    assert o["payment_method"] is None
    o = {"description_ar": "خصم 10% ببطاقات فيزا", "payment_method": "visa"}
    fix_names(o)
    assert o["payment_method"] == "visa"


def test_plainly_different_deals_skip_the_ai():
    from pipeline.dedupe import cannot_be_same
    assert cannot_be_same({"price_after": 18}, {"price_after": 35.0})
    assert cannot_be_same({"payment_method": "alrajhi"}, {"payment_method": "riyad_bank"})
    assert not cannot_be_same({"price_after": 18}, {"price_after": 18.0, "payment_method": "anb"})
    assert not cannot_be_same({"offer_type": "bogo"}, {"price_after": 20})


def test_a_free_reward_is_not_the_mokafaa_wallet():
    from pipeline.process import fix_names
    o = {"description_ar": "مكافأة مجانية في يوم ميلادك", "payment_method": None}
    fix_names(o)
    assert o["payment_method"] is None
