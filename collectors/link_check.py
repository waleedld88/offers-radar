"""Once a day: are the pages our offers came from still there?

An offer whose every source page is gone (404/410) is hidden. Hidden, not deleted: if anyone posts it
again it comes back as a new card. Anything else (a refusal, a timeout, a login wall) proves nothing, so
it changes nothing. A site where many pages vanish at once is more likely broken than out of offers, so
it is left alone and noted. Social networks refuse automated reads: skipped, never worked around.
"""
import logging
import random
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

import httpx

from collectors.chain_sites import UA, robots_rules
from common import db
from common.models import RawItem
from common.retry import safe_get
from common.runs import RunStats
from common.urls import UnsafeURL

log = logging.getLogger("radar")
STATE = "state:links_last_run"
EVERY = timedelta(hours=22)
PER_SITE = 40            # pages of one site a day, picked at random, so a big site takes a few days, politely
SKIP = ("instagram.com", "x.com", "twitter.com", "tiktok.com", "facebook.com", "snapchat.com", "t.me", "news.google.com", "bing.com")
GONE = (404, 410)


def _host(url: str) -> str:
    return urlparse(url).netloc.lower().removeprefix("www.")


def is_gone(url: str) -> bool | None:
    """True: the page says it no longer exists. False: it's there. None: can't tell."""
    try:
        code = safe_get(url, timeout=8, headers={"User-Agent": UA}).status_code
    except httpx.HTTPStatusError as e:
        code = e.response.status_code
    except (httpx.HTTPError, UnsafeURL):
        return None
    return True if code in GONE else False if code < 400 else None


def offers_to_hide(sources: dict[int, set[str]], gone: dict[str, bool | None]) -> tuple[list[int], list[str]]:
    """(offers whose every page is gone, sites skipped because too many of their pages vanished at once)."""
    by_host = defaultdict(list)
    for url, g in gone.items():
        if g is not None:
            by_host[_host(url)].append(g)
    broken = sorted(h for h, gs in by_host.items() if len(gs) >= 5 and sum(gs) / len(gs) > 0.3)
    dead = {u for u, g in gone.items() if g and _host(u) not in broken}
    return [oid for oid, urls in sources.items() if urls and urls <= dead], broken


def _live_sources() -> dict[int, set[str]]:
    out, start = {}, 0
    while True:
        page = (db.client().table("offers_view").select("id,sources").eq("expired", False)
                .order("id").range(start, start + 499).execute().data or [])
        out.update({o["id"]: {s.get("url") or "" for s in o["sources"] or []} for o in page})
        if len(page) < 500:
            return out
        start += 500


def _check_site(urls: list[str]) -> dict[str, bool | None]:
    may_read = robots_rules(urls[0])
    return {u: is_gone(u) for u in urls if may_read(u)}


def collect(stats: RunStats) -> list[RawItem]:
    now = datetime.now(timezone.utc)
    last = db.get_setting(STATE)
    if last and now - datetime.fromisoformat(last) < EVERY:
        return []
    sources = _live_sources()
    sites = defaultdict(list)
    pages = sorted({u for urls in sources.values() for u in urls if u.startswith("http") and _host(u) not in SKIP})
    for u in random.sample(pages, len(pages)):
        if len(sites[_host(u)]) < PER_SITE:
            sites[_host(u)].append(u)
    gone: dict[str, bool | None] = {}
    with ThreadPoolExecutor(8) as pool:          # one worker per site: no site is hit in parallel
        for part in pool.map(_check_site, sites.values()):
            gone.update(part)
    hide, broken = offers_to_hide(sources, gone)
    if hide:
        db.client().table("offers").update({"hidden": True}).in_("id", hide).execute()
    db.set_setting(STATE, now.isoformat())
    stats.notes += [f"{h}: many pages missing at once, left alone" for h in broken]
    log.info("link check: %d pages, %d offers hidden", len(gone), len(hide))
    return []
