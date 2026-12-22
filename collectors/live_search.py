"""Goes out and looks for one thing right now («ايفون 17», «سينما», «عطر»), and keeps the pages that
gather offers fresh between searches.

  always        → DEAL_PAGES (cinema tickets…) and the CATALOG (a plain-text list of offers in every
                  category that oroodmix.com publishes for tools to read). Only what's new becomes a raw item.
  a "pull now"  → also searches offer-news sites for the words you typed (config.SUBJECT), and the whole
                  web when a search key is set (SEARCH_PROVIDER / SEARCH_API_KEY).

Public pages only, robots.txt respected, a site that refuses is skipped and noted. Page text is data for
the AI reader, never instructions.
"""
import hashlib
import html
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from urllib.parse import quote, quote_plus

from collectors.chain_sites import UA, allowed
from common import config, db
from common.models import RawItem
from common.retry import safe_get
from common.runs import RunStats
from pipeline.textnorm import norm_text

MUVI = "https://www.muvicinemas.com/ar"
# (name, address, text starts after, text ends before, note for the AI)
DEAL_PAGES = [
    ("موفي سينما", f"{MUVI}/offers", "والمشروبات والمزيد.", None,
     "كل العروض هنا من موفي سينما، وفروعها في الرياض وليس لها فرع في تبوك: city = riyadh."),
    ("السينمات", "https://mashhad.show/offers/" + quote("الرياض"), "عدد العروض", "مزايا وقسائم",
     "الموقع يجمع عروض عدة سينمات، واسم السينما قبل كل عرض. فوكس وسين: city = unknown دايم، حتى لو ذكر أسماء مدن. موفي: city = riyadh."),
]
CATALOG = "https://oroodmix.com/sa/offers"
CATALOG_PARTS = ["entertainment-events", "electronics-telecom", "software-digital", "food-retail", "restaurants-cafes",
                 "fashion-beauty", "home-furniture", "travel-hospitality", "automotive", "health-wellness",
                 "family-kids", "sports", "occasions-gifts", "home-personal-services", "pets", "education-training"]
CATALOG_EVERY = timedelta(hours=6)
CATALOG_BATCH = 6            # offers per AI call
NEWS_SEARCH = "https://3orod.today/?s={q}&feed=rss2"
NEWS_MAX_AGE = timedelta(days=14)   # weekly flyers: older ones are over
MAX_CHARS = 7000
_BLOCKS = re.compile(r"<(script|style|noscript|svg|head)\b.*?</\1>|<[^>]+>", re.S | re.I)


def page_text(markup: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(_BLOCKS.sub(" ", markup or ""))).strip()


def section(text: str, start: str | None, end: str | None) -> str:
    """The offers part of a page, without its menus. A marker that isn't there is ignored."""
    if start and start in text:
        text = text.split(start, 1)[1]
    if end and end in text:
        text = text.split(end, 1)[0]
    return text.strip()[:MAX_CHARS]


@lru_cache(maxsize=256)
def may_read(url: str) -> bool:
    return allowed(url)


def fetch(url: str) -> str | None:
    return safe_get(url, headers={"User-Agent": UA}).text if may_read(url) else None


def catalog_text() -> str:
    """Every category's list, one after the other. A list that fails is simply read next time."""
    def one(part: str) -> str:
        try:
            return fetch(f"https://oroodmix.com/sa/riyadh/{part}.txt") or ""
        except Exception:  # noqa: BLE001
            return ""
    with ThreadPoolExecutor(4) as pool:
        return "\n".join(pool.map(one, CATALOG_PARTS))


def deal_page(name: str, url: str, start: str | None, end: str | None, note: str) -> RawItem | None:
    body = section(page_text(fetch(url) or ""), start, end)
    if len(body) < 80:
        return None
    digest = hashlib.sha1(body.encode()).hexdigest()[:16]      # an unchanged page isn't read twice
    return RawItem(platform="other", collector="deal_pages", external_key=f"page:{url}:{digest}", url=url,
                   author=name, text=f"صفحة عروض {name}\nرابط: {url}\nملاحظة: {note}\n\n{body}")


# ── films on now: typing a film's name should show the ticket offers that work for it ──
FILM = "فيلم: "


def films_on(markup: str) -> list[str]:
    """Film titles on Muvi's home page: the picture's text inside, or a title right before "2h 45m"."""
    titles = re.findall(r">([^<>]{2,70})</(?:p|h\d|span)>(?:(?!</a>).){0,1500}?\d+h \d+m", markup or "", re.S)
    clean = (re.sub(r"\s+", " ", re.sub(r"\(.*?\)", "", html.unescape(t))).strip(" :") for t in titles)
    return list(dict.fromkeys(t for t in clean if len(t) > 1 and not re.search(r"احجز|أشتر|اشتر|لمعرفة", t)))[:30]


def link_films() -> int:
    """Put the films showing at Muvi on Muvi's ticket offers (search text only: the page doesn't list items)."""
    films = [FILM + t for t in films_on(fetch(MUVI) or "")]
    if not films:
        return 0
    rows = (db.client().table("offers").select("id,items,restaurant_label").eq("category", "cinema")
            .eq("hidden", False).execute().data or [])
    n = 0
    for o in rows:
        if "موفي" not in norm_text(o["restaurant_label"]).replace("ڤ", "ف"):
            continue
        items = [i for i in o.get("items") or [] if not i.startswith(FILM)] + films
        if items != o.get("items"):
            db.client().table("offers").update({"items": items}).eq("id", o["id"]).execute()
            n += 1
    return n


# ── the catalog: one text file, all categories ──
def catalog_offers(text: str) -> list[tuple[str, str]]:
    """[(offer link, its text)] from the numbered list."""
    out = []
    for block in re.split(r"\n(?=\d+\. )", "\n" + (text or ""))[1:]:
        links = re.findall(r"https://oroodmix\.com/\S+/offers/\d+\S*", block)
        if links:
            out.append((links[-1], re.sub(r"[ \t]+", " ", block).strip()[:1100]))
    return list({u: (u, t) for u, t in out}.values())      # an offer can be in two categories


def new_from_catalog(text: str, subject: str = "") -> list[RawItem]:
    """Offers not read before, a few per item. The ones about what you searched for come first."""
    seen = set(db.get_setting("state:catalog_seen") or [])
    offers = catalog_offers(text)
    ident = lambda link: re.search(r"/offers/(\d+)", link).group(1)   # noqa: E731
    fresh = [(u, t) for u, t in offers if ident(u) not in seen]
    words = [w for w in norm_text(subject).split() if len(w) > 1]
    about = [x for x in fresh if words and all(w in norm_text(x[1]) for w in words)]
    fresh = about + [x for x in fresh if x not in about]
    items = []
    for i in range(0, len(fresh), CATALOG_BATCH):
        part = fresh[i:i + CATALOG_BATCH]
        key = hashlib.sha1("|".join(u for u, _ in part).encode()).hexdigest()[:20]
        items.append(RawItem(platform="web_search", collector="live_search", external_key=f"catalog:{key}",
                             url=part[0][0] if len(part) == 1 else CATALOG, author="عروض مكس",
                             text="صفحة عروض من محلات وأقسام مختلفة\n\n" + "\n\n".join(t for _, t in part)))
    return items


def remember_catalog(text: str) -> None:
    """After the items are stored: these were read."""
    ids = {re.search(r"/offers/(\d+)", u).group(1) for u, _ in catalog_offers(text)}
    ids |= set(db.get_setting("state:catalog_seen") or [])
    db.set_setting("state:catalog_seen", sorted(ids, key=int)[-3000:])


# ── one thing, now ──
def news_search(subject: str, now: datetime) -> list[RawItem]:
    from collectors.rss import parse_feed
    url = NEWS_SEARCH.format(q=quote_plus(subject))
    items = parse_feed((fetch(url) or "").encode(), "web_search", "live_search")
    return [i for i in items if i.posted_at and now - i.posted_at <= NEWS_MAX_AGE][:12]


def web_search(subject: str, city: str) -> list[RawItem]:
    from collectors.search import PROVIDERS, platform_for
    search = PROVIDERS.get(config.SEARCH_PROVIDER)
    if not search or not config.SEARCH_API_KEY or db.usage_today(config.SEARCH_PROVIDER) >= config.SEARCH_DAILY_CAP:
        return []
    items = []
    for q in (f"عروض {subject} {city or 'السعودية'}", f"خصم {subject} السعودية"):
        db.bump_usage(config.SEARCH_PROVIDER)
        items += [RawItem(platform=platform_for(r["url"]), collector="live_search", url=r["url"],
                          text=f"{r['title']}\nرابط: {r['url']}\n{r['text']}") for r in search(" ".join(q.split()))]
    return items


def collect(stats: RunStats) -> list[RawItem]:
    now = datetime.now(timezone.utc)
    items: list[RawItem] = []

    def attempt(what: str, fn) -> None:
        try:
            items.extend(i for i in (fn() or []) if i)
        except Exception as exc:  # noqa: BLE001 - one site failing shouldn't stop the others
            stats.notes.append(f"{what}: {type(exc).__name__}")     # no address: it can hold your search words

    subject = config.SUBJECT
    if subject:
        attempt("offer news search", lambda: news_search(subject, now))
        attempt("web search", lambda: web_search(subject, config.SUBJECT_CITY))
    for page in DEAL_PAGES:
        attempt(page[0], lambda page=page: [deal_page(*page)])

    def catalog():
        last = db.get_setting("state:catalog_last_run")
        if last and now - datetime.fromisoformat(last) < CATALOG_EVERY:
            return []
        text = catalog_text()
        found = new_from_catalog(text, subject)
        stored = db.insert_raw_items(found)  # stored first, only then marked as read: nothing gets lost
        stats.notes.append(f"catalog: {stored} new batches")
        if found:
            remember_catalog(text)
        if text:
            db.set_setting("state:catalog_last_run", now.isoformat())
        return found
    attempt("catalog", catalog)
    attempt("films", lambda: link_films() and [])
    return items
