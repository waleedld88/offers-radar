"""Offline tests for telegram_web, coupons, Bing RSS, and Apify official-account queries."""
from datetime import datetime, timezone

from collectors import apify, coupons, rss, telegram_web

SAMPLE_TG_HTML = """
<div class="tgme_widget_message_wrap js-widget_message_wrap">
  <div class="tgme_widget_message" data-post="hungerstation/999">
    <a class="tgme_widget_message_photo_wrap" style="background-image:url('https://cdn.telesco.pe/file/abc.jpg')"></a>
    <div class="tgme_widget_message_text js-message_text">خصم 50% اليوم في الرياض<br/>الكود: SAVE50</div>
    <time datetime="2026-12-19T12:00:00+00:00"></time>
  </div>
</div>
<div class="tgme_widget_message_wrap js-widget_message_wrap">
  <div class="tgme_widget_message" data-post="hungerstation/100">
    <div class="tgme_widget_message_text js-message_text">عرض قديم</div>
    <time datetime="2025-01-01T12:00:00+00:00"></time>
  </div>
</div>
"""

SAMPLE_ALCOUPON_HTML = """
<div>
  <h2 class="offer-title">كود خصم كيتا 50% لأول طلب</h2>
  <div class="child-meta">فعال</div>
  <textarea name="coupon_code">ALC</textarea>
  <div class="coupon-box-instructions">يطبق على أول طلب في التطبيق</div>
</div>
<div>
  <h2 class="offer-title">عرض منتهي قديم</h2>
  <div class="child-meta meta-red">منتهي الصلاحية</div>
  <textarea name="coupon_code">OLD</textarea>
</div>
"""


def test_telegram_web_parses_recent_and_skips_old():
    now = datetime(2026, 12, 20, tzinfo=timezone.utc)
    items = telegram_web.parse_channel_html(SAMPLE_TG_HTML, "@hungerstation", now=now)
    assert len(items) == 1
    it = items[0]
    assert it.platform == "telegram" and it.collector == "telegram_web"
    assert it.url == "https://t.me/hungerstation/999"
    assert "SAVE50" in it.text and "\n" in it.text
    assert it.media_urls == ["https://cdn.telesco.pe/file/abc.jpg"]


def test_alcoupon_skips_expired_and_extracts_code():
    items = coupons.parse_alcoupon_html(SAMPLE_ALCOUPON_HTML, "keeta", "كيتا")
    assert len(items) == 1
    it = items[0]
    assert it.collector == "coupons" and it.platform == "web_search"
    assert "كيتا" in it.text and "ALC" in it.text and "أول طلب" in it.text


def test_bing_news_rss_url():
    ar = rss.bing_news_url("عروض مطاعم الرياض")
    assert "bing.com/news/search" in ar and "format=rss" in ar and "setlang=ar" in ar
    en = rss.bing_news_url("KFC Saudi offer")
    assert "setlang=en" in en


def test_apify_x_preserves_from_account_query():
    payload = apify.actor_input("x", ["from:HungerStation", "عروض مطاعم"], 20)
    assert payload["searchTerms"] == ["from:HungerStation", "عروض مطاعم lang:ar"]


def test_chain_page_item_puts_link_in_text_and_skips_empty():
    from collectors import chain_sites
    it = chain_sites.page_item("برجر كنج", "https://www.burgerking.com.sa/ar/offers", "عرض بيج كنج إكس إل - بدل الواحد اثنين " * 5)
    assert it.collector == "chain_sites" and it.platform == "other"
    assert "رابط: https://www.burgerking.com.sa/ar/offers" in it.text       # lets the AI use it as the order link
    same = chain_sites.page_item("برجر كنج", "https://www.burgerking.com.sa/ar/offers", "عرض بيج كنج إكس إل - بدل الواحد اثنين " * 5)
    assert it.external_key == same.external_key                              # unchanged page → no new item
    assert chain_sites.page_item("x", "https://a.b", "قصير") is None


def test_still_running_drops_ended_and_stale_offers():
    from datetime import date
    from pipeline.process import still_running
    today = date(2026, 12, 20)
    assert still_running({"ends_on": "2026-12-20"}, "2026-12-01", today)          # ends today: still on
    assert not still_running({"ends_on": "2026-12-19"}, "2026-12-18", today)      # ended yesterday
    assert still_running({}, "2026-12-10", today)                                 # no end date, 10 days old
    assert not still_running({}, "2026-11-25", today)                             # no end date, 25 days old
    assert still_running({}, None, today)


CATALOG = """# عروض

1. خصم 20% لدى متجر أ
   متجر أ · خصم
   الرمز: AB20
   https://oroodmix.com/sa/offers/11-a

2. ايفون 17 بـ 3000 ريال
   متجر ب · سعر
   https://oroodmix.com/sa/offers/12-b
"""


def test_catalog_reads_only_new_offers_and_your_search_first(monkeypatch):
    from collectors import live_search as ls
    seen = []
    monkeypatch.setattr(ls.db, "get_setting", lambda k: seen)
    monkeypatch.setattr(ls, "CATALOG_BATCH", 1)
    items = ls.new_from_catalog(CATALOG, "ايفون 17")
    assert [i.url for i in items] == ["https://oroodmix.com/sa/offers/12-b", "https://oroodmix.com/sa/offers/11-a"]
    assert "AB20" in items[1].text
    seen.append("12")
    assert [i.url for i in ls.new_from_catalog(CATALOG)] == ["https://oroodmix.com/sa/offers/11-a"]


def test_live_search_section_and_films():
    from collectors import live_search as ls
    assert ls.section("menu START deals END footer", "START", "END") == "deals"
    assert ls.section("deals", "missing", "missing") == "deals"
    page = '<p class="t">دوون: بارت ثري </p><div><span>x</span></div><p>2h 30m</p><button>احجز الحين!</button><p>1h 5m</p>'
    assert ls.films_on(page)[0] == "دوون: بارت ثري"


def test_live_search_failure_never_logs_the_search(monkeypatch):
    from collectors import live_search as ls
    from common.runs import RunStats
    def boom(*a, **k):
        raise RuntimeError("https://site/?s=سري")
    for name in ("fetch", "news_search", "web_search", "catalog_text"):
        monkeypatch.setattr(ls, name, boom)
    monkeypatch.setattr(ls.db, "get_setting", lambda k: None)
    monkeypatch.setattr(ls.config, "SUBJECT", "سري")
    stats = RunStats()
    assert ls.collect(stats) == [] and stats.notes and "سري" not in " ".join(stats.notes)
