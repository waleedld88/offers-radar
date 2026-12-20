"""Public Saudi coupon aggregator collector (saudi.alcoupon.com).

Covers major delivery apps and restaurant chains whose in-app/first-order promo codes are rarely
posted in news feeds. Skips expired coupons automatically ("منتهي الصلاحية"). Zero API keys.
"""
import hashlib
import html
import logging
import re

from common.models import RawItem
from common.retry import http_get
from common.runs import RunStats

log = logging.getLogger("radar")

# (alcoupon slug, Arabic display name)
DEFAULT_SLUGS: list[tuple[str, str]] = [
    ("hungerstation", "هنقرستيشن"),
    ("keeta", "كيتا"),
    ("mrsool", "مرسول"),
    ("toyou", "تويو"),
    ("careem", "كريم"),
    ("noon-food", "نون فود"),
    ("kfc", "كنتاكي"),
    ("pizza-hut", "بيتزا هت"),
    ("dominos-pizza", "دومينوز"),
    ("mcdonalds", "ماكدونالدز"),
    ("shawarmer", "شاورمر"),
]

_BLOCK_SPLIT = re.compile(r'<h2\s+class="offer-title"[^>]*>', re.I)
_TITLE_END = re.compile(r"</h2>", re.I)
_CODE = re.compile(r'<textarea[^>]*name="coupon_code"[^>]*>([^<]+)</textarea>', re.I)
_DESC = re.compile(r'<div[^>]*class="[^"]*coupon-box-instructions[^"]*"[^>]*>(.*?)</div>', re.I | re.S)
_TAGS = re.compile(r"<[^>]+>")


def _clean(fragment: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(_TAGS.sub(" ", fragment or ""))).strip()


def parse_alcoupon_html(page: str, slug: str, name_ar: str) -> list[RawItem]:
    """Parse active coupons from a saudi.alcoupon.com merchant page."""
    url = f"https://saudi.alcoupon.com/ar/discount-codes/{slug}"
    items: list[RawItem] = []
    seen_keys: set[str] = set()
    for block in _BLOCK_SPLIT.split(page)[1:]:
        # Keep only the current card content (stop before next major section/card)
        end_m = _TITLE_END.search(block)
        if not end_m:
            continue
        title = _clean(block[:end_m.start()])
        body = block[end_m.end():end_m.end() + 4500]
        if not title or "منتهي الصلاحية" in body[:1200]:
            continue
        code_m = _CODE.search(body)
        code = _clean(code_m.group(1)) if code_m else ""
        desc_m = _DESC.search(body)
        desc = _clean(desc_m.group(1)) if desc_m else ""
        text_parts = [f"{name_ar} — {title}"]
        if code:
            text_parts.append(f"كود الخصم: {code}")
        if desc:
            text_parts.append(desc[:500])
        text = "\n".join(text_parts)
        digest = hashlib.sha1(f"{slug}|{title}|{code}".encode("utf-8")).hexdigest()[:12]
        key = f"alcoupon:{slug}:{digest}"
        if key in seen_keys:
            continue
        seen_keys.add(key)
        items.append(RawItem(
            platform="web_search",
            collector="coupons",
            external_key=key,
            url=url,
            author=f"alcoupon ({name_ar})",
            text=text,
        ))
    return items


def collect(stats: RunStats) -> list[RawItem]:
    items: list[RawItem] = []
    for slug, name_ar in DEFAULT_SLUGS:
        url = f"https://saudi.alcoupon.com/ar/discount-codes/{slug}"
        try:
            r = http_get(url, timeout=15)
            if r.status_code != 200:
                stats.notes.append(f"coupons {slug}: HTTP {r.status_code}")
                continue
            parsed = parse_alcoupon_html(r.text, slug, name_ar)
            log.info("coupons %s: %d active offers", slug, len(parsed))
            items += parsed
        except Exception as exc:  # noqa: BLE001 - one bad page shouldn't stop the rest
            stats.notes.append(f"coupons {slug}: {str(exc)[:120]}")
    return items
