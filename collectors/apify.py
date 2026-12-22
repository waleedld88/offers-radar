"""TikTok, Instagram and X posts through Apify (free plan: $5 of credit a month).

Spending guards, so the free credit is never exceeded:
  1. Before each platform, read this month's REAL Apify usage (GET /v2/users/me/limits) and stop at
     APIFY_MONTHLY_CAP_USD (default 4.5).
  2. Every run asks for at most PER_RUN[platform] results (Apify charges per result).
  3. Runs only APIFY_RUNS_PER_DAY times a day (default 2), even though the workflow fires every 15 min.
Budget at the defaults (2 runs/day, 30 days): TikTok 600 × $1.7/1000 + Instagram hashtags 480 × $2.6/1000
+ official Instagram accounts 480 × $2.6/1000 + X 1800 × $0.4/1000 ≈ $4.2/month. Prices change: guard 1
is what really protects you.

Official accounts: watch-list kind apify_query, value "ig:<handle>" (Instagram, 2 per run, newest posts
only) or "from:<handle>" (X). The chains post their app-only offers there (Pizza Hut, Domino's…).

What it searches: the hashtag watch list (TikTok, Instagram) and the keyword watch list (X),
two of each per run, rotating so all of them get covered.
"""
import logging
from datetime import datetime, timedelta, timezone

from common import config, db
from common.models import RawItem
from common.retry import http_get, http_post
from common.runs import RunStats

log = logging.getLogger("radar")
API = "https://api.apify.com/v2"
ACTORS = {                                   # owner~name, as Apify's API wants it
    "tiktok": "clockworks~tiktok-scraper",
    "instagram": "apify~instagram-hashtag-scraper",
    "x": "apidojo~tweet-scraper",
    "ig_accounts": "apify~instagram-scraper",
}
PER_RUN = {"tiktok": 10, "instagram": 8, "ig_accounts": 8, "x": 30}
IG_ACCOUNTS_PER_RUN = 2
TERMS_PER_RUN = 2
MAX_AGE = timedelta(days=config.LOOKBACK_DAYS)


# ───────────────────────── parsing (pure, tested offline) ─────────────────────────

def _dt(value) -> datetime | None:
    if not value:
        return None
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, timezone.utc)
    for fmt in (None, "%a %b %d %H:%M:%S %z %Y"):          # ISO, or X's "Sat Dec 20 10:00:00 +0000 2026"
        try:
            d = datetime.fromisoformat(value.replace("Z", "+00:00")) if fmt is None else datetime.strptime(value, fmt)
            return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def tiktok_item(d: dict) -> RawItem | None:
    vid, author = d.get("id"), (d.get("authorMeta") or {}).get("name")
    url = d.get("webVideoUrl") or (f"https://www.tiktok.com/@{author}/video/{vid}" if vid and author else None)
    if not url or not d.get("text"):
        return None
    cover = (d.get("videoMeta") or {}).get("coverUrl")
    return RawItem(platform="tiktok", collector="apify", external_key=f"tiktok:{vid}" if vid else "",
                   url=url, author=author, text=d.get("text"), media_urls=[cover] if cover else [],
                   posted_at=_dt(d.get("createTimeISO") or d.get("createTime")))


def instagram_item(d: dict) -> RawItem | None:
    code = d.get("shortCode")
    url = d.get("url") or (f"https://www.instagram.com/p/{code}/" if code else None)
    if not url or not d.get("caption"):
        return None
    images = [u for u in [d.get("displayUrl"), *(d.get("images") or [])] if u][:3]
    return RawItem(platform="instagram", collector="apify",
                   external_key=f"instagram:{code or d.get('id')}" if (code or d.get("id")) else "",
                   url=url, author=d.get("ownerUsername"), text=d.get("caption"), media_urls=images,
                   posted_at=_dt(d.get("timestamp")))


def x_item(d: dict) -> RawItem | None:
    url = d.get("url") or d.get("twitterUrl")
    text = d.get("fullText") or d.get("text")
    if not url or not text or d.get("isRetweet"):
        return None
    media = [m.get("media_url_https") for m in ((d.get("extendedEntities") or {}).get("media") or [])
             if m.get("media_url_https")][:3]
    return RawItem(platform="x", collector="apify", external_key=f"x:{d['id']}" if d.get("id") else "",
                   url=url, author=(d.get("author") or {}).get("userName"), text=text, media_urls=media,
                   posted_at=_dt(d.get("createdAt")))


PARSERS = {"tiktok": tiktok_item, "instagram": instagram_item, "ig_accounts": instagram_item, "x": x_item}


def actor_input(platform: str, terms: list[str], n: int) -> dict:
    tags = [t.lstrip("#") for t in terms]
    if platform == "tiktok":
        # resultsPerPage is per hashtag, so split the run's total between them
        return {"hashtags": tags, "resultsPerPage": max(1, n // max(1, len(tags))), "shouldDownloadVideos": False,
                "shouldDownloadCovers": False, "shouldDownloadSubtitles": False,
                "shouldDownloadSlideshowImages": False}
    if platform == "instagram":
        return {"hashtags": tags, "resultsLimit": n}
    if platform == "ig_accounts":     # newest posts of official accounts; old ones aren't charged for
        return {"directUrls": [f"https://www.instagram.com/{t.removeprefix('ig:').strip('@/')}/" for t in terms],
                "resultsType": "posts", "resultsLimit": max(1, n // max(1, len(terms))),
                "onlyPostsNewerThan": f"{config.LOOKBACK_DAYS} days"}
    return {"searchTerms": [t if t.startswith("from:") else f"{t} lang:ar" for t in terms], "maxItems": n, "sort": "Latest"}


def fresh(item: RawItem, now: datetime) -> bool:
    return item.posted_at is None or now - item.posted_at <= MAX_AGE


# ───────────────────────── Apify calls ─────────────────────────

def _headers() -> dict:
    return {"Authorization": f"Bearer {config.APIFY_TOKEN}"}


def month_usage_usd() -> float:
    data = http_get(f"{API}/users/me/limits", headers=_headers()).json().get("data") or {}
    return float((data.get("current") or {}).get("monthlyUsageUsd") or 0)


def run_actor(platform: str, terms: list[str], n: int) -> list[dict]:
    r = http_post(f"{API}/acts/{ACTORS[platform]}/run-sync-get-dataset-items",
                  params={"maxItems": n, "timeout": 240}, headers=_headers(),
                  json=actor_input(platform, terms, n), timeout=300)
    data = r.json()
    return data if isinstance(data, list) else []


def _rotate_list(values: list[str], key: str, count: int) -> list[str]:
    if not values or count <= 0:
        return []
    start = int(db.get_setting(key, 0) or 0) % len(values)
    batch = (values + values)[start:start + min(count, len(values))]
    db.set_setting(key, start + len(batch))
    return batch


def _rotate(kind: str, platform: str) -> list[str]:
    if platform == "x":
        # Mix regular keywords + official restaurant/delivery-app queries (`from:handle` in apify_query).
        accts = _rotate_list([q for q in db.watch_list("apify_query") if q.startswith("from:")],
                             "state:apify_x_acct_index", 2)
        if accts:
            return _rotate_list(db.watch_list("keyword"), "state:apify_x_index", 1) + accts
        return _rotate_list(db.watch_list("keyword"), "state:apify_x_index", TERMS_PER_RUN)
    if platform == "ig_accounts":
        return _rotate_list([q for q in db.watch_list("apify_query") if q.startswith("ig:")],
                            "state:apify_ig_accounts_index", IG_ACCOUNTS_PER_RUN)
    return _rotate_list(db.watch_list(kind), f"state:apify_{platform}_index", TERMS_PER_RUN)


def due(now: datetime) -> bool:
    last = db.get_setting("state:apify_last_run")
    gap = timedelta(hours=24 / max(1, config.APIFY_RUNS_PER_DAY))
    return not last or now - datetime.fromisoformat(last) >= gap - timedelta(minutes=5)


FOCUS_TWEETS = 20
FOCUS_PER_DAY = 6     # paid from the same small monthly budget as the regular runs


def focused_x(stats: RunStats, now: datetime) -> list[RawItem]:
    """A dashboard "pull now" for one thing: latest tweets about it (X is the cheapest source)."""
    spent = month_usage_usd()
    if spent >= config.APIFY_MONTHLY_CAP_USD:
        stats.notes.append(f"Apify monthly cap reached (${spent:.2f}): skipped focused search")
        return []
    if db.usage_today("apify_x_focus") >= FOCUS_PER_DAY:
        stats.notes.append("focused X searches used up for today: skipped")
        return []
    db.bump_usage("apify_x_focus")
    raw = run_actor("x", config.FOCUS, FOCUS_TWEETS)
    db.bump_usage("apify_x", len(raw))
    items = [i for i in (x_item(d) for d in raw if isinstance(d, dict)) if i and fresh(i, now)]
    log.info("apify focused x %s: %d results, %d usable", config.FOCUS, len(raw), len(items))
    return items


def collect(stats: RunStats) -> list[RawItem]:
    if not config.APIFY_TOKEN:
        stats.notes.append("APIFY_TOKEN not set: skipped")
        return []
    now = datetime.now(timezone.utc)
    if config.FOCUS:
        return focused_x(stats, now)
    if not due(now):
        return []
    db.set_setting("state:apify_last_run", now.isoformat())
    items: list[RawItem] = []
    for platform in ("ig_accounts", "tiktok", "instagram", "x"):   # official accounts first: best value
        spent = month_usage_usd()
        if spent >= config.APIFY_MONTHLY_CAP_USD:
            stats.notes.append(f"Apify monthly cap reached (${spent:.2f}): skipped {platform}")
            break
        terms = _rotate("keyword" if platform == "x" else "hashtag", platform)
        if not terms:
            continue
        try:
            raw = run_actor(platform, terms, PER_RUN[platform])
        except Exception as exc:  # noqa: BLE001 - one platform failing shouldn't stop the others
            stats.notes.append(f"{platform}: {str(exc)[:150]}")
            continue
        parsed = [i for i in (PARSERS[platform](d) for d in raw if isinstance(d, dict)) if i and fresh(i, now)]
        if platform == "ig_accounts":
            for i in parsed:           # a chain's own post: the offer is often only in the picture
                i.collector = "apify_official"
        db.bump_usage(f"apify_{platform}", len(raw))
        log.info("apify %s %s: %d results, %d usable", platform, terms, len(raw), len(parsed))
        items += parsed
    return items
