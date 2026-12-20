"""Offline tests for the Apify collector (no network, no Supabase, no Apify account)."""
from datetime import datetime, timedelta, timezone

from collectors import apify

NOW = datetime(2026, 12, 20, 12, tzinfo=timezone.utc)


def test_tiktok_item():
    d = {"id": "735", "text": "عرض البيك 15 ريال #عروض_الرياض", "createTimeISO": "2026-12-19T18:00:00.000Z",
         "webVideoUrl": "https://www.tiktok.com/@albaik/video/735", "authorMeta": {"name": "albaik"},
         "videoMeta": {"coverUrl": "https://p16.tiktokcdn.com/c.jpg"}}
    i = apify.tiktok_item(d)
    assert i.external_key == "tiktok:735" and i.author == "albaik" and i.media_urls == ["https://p16.tiktokcdn.com/c.jpg"]
    assert i.posted_at == datetime(2026, 12, 19, 18, tzinfo=timezone.utc)
    assert apify.tiktok_item({"id": "1", "text": ""}) is None                      # no caption: nothing to read


def test_instagram_item():
    d = {"shortCode": "DfZ1", "caption": "خصم 50% دومينوز", "ownerUsername": "dominos_sa",
         "timestamp": "2026-12-20T08:00:00.000Z", "displayUrl": "https://scontent/x.jpg", "images": ["https://scontent/y.jpg"]}
    i = apify.instagram_item(d)
    assert i.url == "https://www.instagram.com/p/DfZ1/" and i.external_key == "instagram:DfZ1"
    assert i.media_urls == ["https://scontent/x.jpg", "https://scontent/y.jpg"]


def test_x_item_and_retweets():
    d = {"id": "18", "url": "https://x.com/kudu/status/18", "fullText": "كودو: وجبة بـ 12",
         "createdAt": "Sat Dec 20 10:00:00 +0000 2026", "author": {"userName": "kudu"},
         "extendedEntities": {"media": [{"media_url_https": "https://pbs.twimg.com/a.jpg"}]}}
    i = apify.x_item(d)
    assert i.external_key == "x:18" and i.posted_at == datetime(2026, 12, 20, 10, tzinfo=timezone.utc)
    assert i.media_urls == ["https://pbs.twimg.com/a.jpg"]
    assert apify.x_item({**d, "isRetweet": True}) is None


def test_inputs_cap_results():
    assert apify.actor_input("tiktok", ["#عروض_الرياض"], 15)["hashtags"] == ["عروض_الرياض"]
    assert apify.actor_input("tiktok", ["a", "b"], 15)["resultsPerPage"] == 7          # total stays ≤ 15
    assert apify.actor_input("instagram", ["عروض"], 10) == {"hashtags": ["عروض"], "resultsLimit": 10}
    x = apify.actor_input("x", ["عروض مطاعم"], 30)
    assert x["maxItems"] == 30 and x["searchTerms"] == ["عروض مطاعم lang:ar"]


def test_fresh_drops_old_posts():
    old = apify.tiktok_item({"id": "1", "text": "عرض", "webVideoUrl": "https://www.tiktok.com/@a/video/1",
                             "createTimeISO": (NOW - timedelta(days=40)).isoformat()})   # past the 30-day window
    assert not apify.fresh(old, NOW)


def test_collect_stops_at_monthly_cap(monkeypatch):
    calls = []
    monkeypatch.setattr(apify.config, "APIFY_TOKEN", "test")
    monkeypatch.setattr(apify, "due", lambda now: True)
    monkeypatch.setattr(apify.db, "set_setting", lambda k, v: None)
    monkeypatch.setattr(apify, "month_usage_usd", lambda: 4.9)
    monkeypatch.setattr(apify, "run_actor", lambda *a: calls.append(a) or [])
    stats = apify.RunStats()
    assert apify.collect(stats) == [] and calls == []
    assert "cap reached" in stats.notes[0]


def test_ig_accounts_input_splits_posts_and_skips_old():
    x = apify.actor_input("ig_accounts", ["ig:pizzahutsaudi", "ig:@dominosksa"], 8)
    assert x["directUrls"] == ["https://www.instagram.com/pizzahutsaudi/", "https://www.instagram.com/dominosksa/"]
    assert x["resultsLimit"] == 4 and x["resultsType"] == "posts" and x["onlyPostsNewerThan"].endswith("days")
