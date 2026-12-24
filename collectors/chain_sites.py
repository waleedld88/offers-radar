"""Restaurant chains' own offer pages, opened in a real (headless) browser.

Most chain sites are apps that draw their offers with JavaScript, so a plain download is empty; a
headless Chromium renders them like a person would. We read only public pages, the same ones anyone sees
without signing in, and we don't get around blocks: a site that refuses (403) is skipped and noted.

Besides the known pages, every restaurant with a website (from the map) is visited in turn,
SITES_PER_RUN a run: we follow the site's own "عروض / Offers" link when it has one and respect robots.txt.
A "near me" pull reads the nearby restaurants' sites instead (config.FOCUS_SITES).

Offers that exist ONLY inside a phone app (no web page, e.g. Pizza Hut KSA) can't be read this way;
they reach us through the chain's official accounts (Apify X/Instagram) and offer channels instead.

A page's text is hashed: only a changed page becomes a new raw item, so Gemini isn't paid for the
same page twice. Runs CHAIN_RUNS_PER_DAY times a day (default 3).
"""
import hashlib
import logging
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx

from common import config, db
from common.models import RawItem
from common.retry import redirects_stay_public, safe_get
from common.runs import RunStats
from common.urls import UnsafeURL, is_public_url

log = logging.getLogger("radar")

# (name shown to the AI, public offers page). Add a chain here when you find its offers page.
CHAIN_PAGES: list[tuple[str, str]] = [
    ("برجر كنج", "https://www.burgerking.com.sa/ar/offers"),
    ("شاورمر", "https://shawarmer.com/ar"),
    ("كودو", "https://www.kudu.com.sa/ar"),
    ("دومينوز", "https://www.dominos.sa/ar"),
]
MAX_CHARS = 6000
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"


def page_item(name: str, url: str, text: str, media_urls: list[str] | None = None) -> RawItem | None:
    """Turn a rendered page into a raw item; None if the page has nothing worth reading."""
    body = " ".join((text or "").split())[:MAX_CHARS]
    if len(body) < 80:
        return None
    digest = hashlib.sha1(body.encode("utf-8")).hexdigest()[:16]
    # The page link goes in the text so the AI can use it as the order link (it may only use links it sees).
    return RawItem(platform="other", collector="chain_sites", external_key=f"site:{url}:{digest}", url=url,
                   author=name, text=f"الصفحة الرسمية لعروض {name}\nرابط: {url}\n\n{body}",
                   media_urls=media_urls or [])


SITES_PER_RUN = 10
CODE_IN_LINK = re.compile(r"(?:coupon|promo|voucher)[\w]*=([A-Za-z0-9]{4,20})", re.I)
SHOT_HEIGHT = 1800
# Cookie banners cover the offers in the screenshot. Clicking them can reload the page (BK does), so we
# don't answer them at all: we only hide them from view for the picture (no consent given, none refused).
BANNER_CSS = """#onetrust-consent-sdk, #onetrust-banner-sdk, #CybotCookiebotDialog, .cc-window, .cookie-banner,
[id*="cookie" i][class*="banner" i], [class*="cookie-consent" i], [aria-label*="cookie" i][role="dialog"]
{ display: none !important; }"""


def clear_banners(page) -> None:
    try:
        page.add_style_tag(content=BANNER_CSS)
    except Exception:  # noqa: BLE001 - a page that refuses styles still gets read
        pass


OFFER_LINK = re.compile(r"offer|promo|deal|discount|coupon|عرض|عروض|العروض|خصم|خصوم", re.I)


def robots_rules(url: str):
    """The site's robots.txt as a yes/no test for its pages (no file or unreadable = allowed, as browsers do)."""
    root = f"{urlparse(url).scheme}://{urlparse(url).netloc}"
    try:
        r = safe_get(root + "/robots.txt", timeout=10, headers={"User-Agent": UA})
    except UnsafeURL:
        return lambda _u: False                           # robots.txt redirects to an internal address
    except httpx.HTTPError:                               # includes 4xx/5xx
        return lambda _u: True
    rp = RobotFileParser()
    rp.parse(r.text.splitlines())
    return lambda u: rp.can_fetch("*", u)


def allowed(url: str) -> bool:
    """Respect the site's robots.txt."""
    return robots_rules(url)(url)


def offers_link(base: str, links: list[tuple[str, str]]) -> str | None:
    """The page's own link to its offers (same site), from (text, href) pairs."""
    host = urlparse(base).netloc.removeprefix("www.")
    for text, href in links:
        url = urljoin(base, href or "")
        if urlparse(url).scheme not in ("http", "https") or urlparse(url).netloc.removeprefix("www.") != host:
            continue
        if OFFER_LINK.search(text or "") or OFFER_LINK.search(urlparse(url).path + urlparse(url).fragment):
            return url if "#!/" in url else url.split("#")[0]   # "#!/coupons" is an app page, "#top" isn't
    return None


def site_list() -> list[tuple[str, str]]:
    """This run's sites: the nearby ones for a "near me" pull, else the known pages + the next restaurant sites."""
    if config.FOCUS_SITES:
        host = lambda u: urlparse(u).netloc.removeprefix("www.")  # noqa: E731
        names = {host(u): n for n, u in CHAIN_PAGES}
        names.update({host(r["website"]): r["name_ar"] for r in (db.client().table("restaurants")
                      .select("name_ar,website").not_.is_("website", "null").execute().data or [])
                      if host(r["website"]) not in names})
        return [(names.get(host(u)) or host(u), u) for u in config.FOCUS_SITES]
    known = {urlparse(u).netloc.removeprefix("www.") for _, u in CHAIN_PAGES}
    rows = (db.client().table("restaurants").select("id,name_ar,website").not_.is_("website", "null")
            .order("id").execute().data or [])
    rows = [r for r in rows if urlparse(r["website"]).netloc.removeprefix("www.") not in known]
    start = int(db.get_setting("state:chain_sites_cursor") or 0) % max(1, len(rows) or 1)
    batch = (rows[start:] + rows[:start])[:SITES_PER_RUN]
    db.set_setting("state:chain_sites_cursor", start + len(batch))
    return CHAIN_PAGES + [(r["name_ar"], r["website"]) for r in batch]


def guard_route(route) -> None:
    """Playwright route handler: the page (and its scripts, frames, redirects) may only reach public
    http(s) addresses, never localhost, the LAN or a cloud metadata service (SSRF)."""
    url = route.request.url
    if urlparse(url).scheme not in ("http", "https"):
        return route.continue_()                          # data:, blob: … never leave the browser
    if not is_public_url(url):
        log.warning("chain_sites: blocked a request to a non-public address")
        return route.abort("blockedbyclient")
    # The browser follows redirects WITHOUT asking this route again, so fetch here without following
    # them and check where a redirect leads (every hop) before handing it to the browser.
    try:
        resp = route.fetch(max_redirects=0)
    except Exception:  # noqa: BLE001 - network error: fail like the browser would
        return route.abort("failed")
    if 300 <= resp.status < 400 and resp.headers.get("location"):
        target = urljoin(url, resp.headers["location"])
        if not redirects_stay_public(target, headers={"User-Agent": UA}):
            log.warning("chain_sites: blocked a redirect to a non-public address")
            return route.abort("blockedbyclient")
    return route.fulfill(response=resp)


def settle(page) -> None:
    """Wait until the offers have drawn: network quiet (max 15 s), then scroll for lazy cards."""
    try:
        page.wait_for_load_state("networkidle", timeout=15000)
    except Exception:  # noqa: BLE001 - busy sites never go quiet; the waits below still help
        pass
    stable, last = 0, -1     # sites that redirect themselves (BK: /offers → /rewards/offers) fill late:
    for _ in range(20):      # wait until the text stops changing for 2 checks in a row (max ~20 s)
        page.wait_for_timeout(1000)
        try:
            n = len(page.inner_text("body"))
        except Exception:  # noqa: BLE001 - mid-navigation
            n = -1
        stable = stable + 1 if n == last and n > 200 else 0
        last = n
        if stable >= 2:
            break
    page.mouse.wheel(0, 3000)
    page.wait_for_timeout(1500)
    page.mouse.wheel(0, -3000)
    page.wait_for_timeout(500)


def read_site(ctx, name: str, url: str, stats: RunStats) -> RawItem | None:
    """Open the site, follow its offers link if it has one, and return the page as a raw item."""
    if not is_public_url(url):
        stats.notes.append(f"{name}: not a public web address, skipped")
        return None
    if not allowed(url):
        stats.notes.append(f"{name}: robots.txt says no, skipped")
        return None
    page = ctx.new_page()
    try:
        resp = page.goto(url, wait_until="domcontentloaded", timeout=30000)
        if resp and resp.status >= 400:
            stats.notes.append(f"{name}: HTTP {resp.status}, skipped")
            return None
        if not is_public_url(page.url):                   # redirected somewhere internal
            stats.notes.append(f"{name}: redirected to a non-public address, skipped")
            return None
        page.wait_for_timeout(4000)
        links = page.eval_on_selector_all(
            "a[href]", "els => els.map(e => [e.innerText || (e.querySelector('img') || {}).alt || '', e.getAttribute('href')])")
        codes = sorted({m.group(1) for _, h in links for m in CODE_IN_LINK.finditer(h or "")})
        home_text = page.inner_text("body")
        target = offers_link(page.url, links) if not OFFER_LINK.search(urlparse(page.url).path) else None
        if target and is_public_url(target) and allowed(target):
            resp = page.goto(target, wait_until="domcontentloaded", timeout=30000)
            if (resp and resp.status >= 400) or not is_public_url(page.url):
                return None
        settle(page)                                     # however we got here, let the offers load
        clear_banners(page)
        text = page.inner_text("body")
        if target:   # the home page's banners often hold the headline deals too
            text += "\n\nمن الصفحة الرئيسية: " + home_text
        if codes:
            text = f"أكواد عروض ظاهرة في روابط الموقع: {', '.join(codes)}\n\n" + text
        item = page_item(name, page.url, text)
        if item:     # offers are often pictures: let the AI see the page like a person does
            shot = page.screenshot(type="jpeg", quality=70)   # the viewport: 1280 x SHOT_HEIGHT
            key = hashlib.sha1(item.external_key.encode()).hexdigest()[:20]
            item.media_urls = [db.upload_media(f"sites/{key}.jpg", shot, "image/jpeg")]
        log.info("chain_sites %s: %s %s", name, "read" if item else "empty", page.url)
        return item
    finally:
        page.close()


def due(now: datetime) -> bool:
    last = db.get_setting("state:chain_sites_last_run")
    gap = timedelta(hours=24 / max(1, config.CHAIN_RUNS_PER_DAY))
    return not last or now - datetime.fromisoformat(last) >= gap - timedelta(minutes=5)


def collect(stats: RunStats) -> list[RawItem]:
    now = datetime.now(timezone.utc)
    if not config.FOCUS_SITES and not due(now):
        return []
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        stats.notes.append("playwright not installed: skipped")
        return []
    if not config.FOCUS_SITES:
        db.set_setting("state:chain_sites_last_run", now.isoformat())
    items: list[RawItem] = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        # Service workers would bypass the route guard, so they're off.
        ctx = browser.new_context(locale="ar-SA", user_agent=UA, viewport={"width": 1280, "height": 1800},
                                  service_workers="block")
        ctx.route("**/*", guard_route)
        for name, url in site_list():
            try:
                if (item := read_site(ctx, name, url, stats)):
                    items.append(item)
            except Exception as exc:  # noqa: BLE001 - one site failing shouldn't stop the others
                stats.notes.append(f"{name}: {str(exc)[:120]}")
        browser.close()
    return items
