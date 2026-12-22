"""Google News RSS search + Google Alerts RSS feeds."""
import html
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, quote_plus, urlsplit

import feedparser

from common import config, db
from common.models import RawItem
from common.retry import http_get
from common.runs import RunStats
from pipeline import seasons

MAX_AGE = timedelta(days=config.LOOKBACK_DAYS)   # ended offers are dropped after extraction
_TAGS = re.compile(r"<[^>]+>")


def google_news_url(query: str) -> str:
    latin = bool(re.search(r"[A-Za-z]", query)) and not re.search(r"[\u0600-\u06FF]", query)
    hl, ceid = ("en-SA", "SA:en") if latin else ("ar", "SA:ar")
    return (f"https://news.google.com/rss/search?q={quote_plus(query + f' when:{config.LOOKBACK_DAYS}d')}"
            f"&hl={hl}&gl=SA&ceid={ceid}")


def bing_news_url(query: str) -> str:
    latin = bool(re.search(r"[A-Za-z]", query)) and not re.search(r"[\u0600-\u06FF]", query)
    lang = "en" if latin else "ar"
    return f"https://www.bing.com/news/search?q={quote_plus(query)}&format=rss&setlang={lang}&cc=SA"


def unwrap_google_redirect(link: str) -> str:
    """Google Alerts links look like https://www.google.com/url?...&url=<real>."""
    parts = urlsplit(link)
    if parts.netloc.endswith("google.com") and parts.path == "/url":
        real = parse_qs(parts.query).get("url")
        if real:
            return real[0]
    return link


def clean(text: str | None) -> str:
    return re.sub(r"\s+", " ", html.unescape(_TAGS.sub(" ", text or ""))).strip()


def parse_feed(xml: bytes, platform: str, collector: str, now: datetime | None = None) -> list[RawItem]:
    now = now or datetime.now(timezone.utc)
    items = []
    for e in feedparser.parse(xml).entries:
        published = e.get("published_parsed") or e.get("updated_parsed")
        posted = datetime(*published[:6], tzinfo=timezone.utc) if published else None
        if posted and now - posted > MAX_AGE:
            continue
        link = unwrap_google_redirect(e.get("link", ""))
        if not link:
            continue
        items.append(RawItem(
            platform=platform, collector=collector, url=link,
            external_key=e.get("id") if platform == "google_news" and e.get("id") else "",
            author=(e.get("source") or {}).get("title"),
            text=f"{clean(e.get('title'))}\n{clean(e.get('summary'))}",
            posted_at=posted,
        ))
    return items


def collect(stats: RunStats) -> list[RawItem]:
    items: list[RawItem] = []
    keywords = config.FOCUS or (db.watch_list("keyword") + seasons.active_keywords())
    feeds = [(google_news_url(q), "google_news") for q in keywords]
    feeds += [(bing_news_url(q), "google_news") for q in keywords]
    if not config.SUBJECT:     # searching for one thing: the general feeds wait for the hourly run
        feeds += [(url, "google_alerts") for url in db.watch_list("alert_feed")]
    for url, platform in feeds:
        try:
            items += parse_feed(http_get(url).content, platform, "rss")
        except Exception as exc:  # noqa: BLE001 - one bad feed shouldn't stop the others
            stats.notes.append(f"feed failed {url[:80]}: {exc}")
    return items
