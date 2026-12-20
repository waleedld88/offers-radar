"""Public Telegram channel collector via https://t.me/s/<channel> (no login, no API key needed).

Reads `telegram_channel` entries from Supabase `watch_lists`. Complements `telegram_mtproto.py`
so public Saudi offer channels and delivery-app channels are scraped every run even without
a Telethon user session.
"""
import html
import logging
import re
from datetime import datetime, timedelta, timezone

from common import config, db
from common.models import RawItem
from common.retry import http_get
from common.runs import RunStats

log = logging.getLogger("radar")
MAX_AGE = timedelta(days=config.LOOKBACK_DAYS)

_MSG_SPLIT = re.compile(r'<div class="tgme_widget_message_wrap\b')
_POST = re.compile(r'data-post="([^"]+)"')
_TEXT = re.compile(r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', re.S)
_DATE = re.compile(r'<time[^>]*datetime="([^"]+)"')
_PHOTO = re.compile(r"background-image:url\('(https://[^']+)'\)")
_TAGS = re.compile(r"<[^>]+>")
_BR = re.compile(r"<br\s*/?>", re.I)


def _clean_html(fragment: str) -> str:
    txt = _BR.sub("\n", fragment)
    txt = _TAGS.sub("", txt)
    return re.sub(r"[ \t]+", " ", html.unescape(txt)).strip()


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def parse_channel_html(page: str, channel: str, now: datetime | None = None) -> list[RawItem]:
    """Parse a https://t.me/s/<channel> HTML page into RawItem objects."""
    now = now or datetime.now(timezone.utc)
    clean_ch = channel.lstrip("@").strip()
    items: list[RawItem] = []
    for block in _MSG_SPLIT.split(page)[1:]:
        post_m = _POST.search(block)
        if not post_m:
            continue
        post_id = post_m.group(1)  # e.g. "hungerstation/123"
        date_m = _DATE.search(block)
        posted = _parse_dt(date_m.group(1) if date_m else None)
        if posted and now - posted > MAX_AGE:
            continue
        text_m = _TEXT.search(block)
        text = _clean_html(text_m.group(1)) if text_m else ""
        photos = _PHOTO.findall(block)[:3]
        if not text and not photos:
            continue
        url = f"https://t.me/{post_id}"
        items.append(RawItem(
            platform="telegram",
            collector="telegram_web",
            external_key=url,
            url=url,
            author=clean_ch,
            text=text,
            media_urls=photos,
            posted_at=posted,
        ))
    return items


def collect(stats: RunStats) -> list[RawItem]:
    channels = db.watch_list("telegram_channel")
    if not channels:
        stats.notes.append("no telegram_channel rows in watch_lists: skipped")
        return []
    items: list[RawItem] = []
    now = datetime.now(timezone.utc)
    for ch in channels:
        name = ch.lstrip("@").strip()
        if not name:
            continue
        try:
            r = http_get(f"https://t.me/s/{name}", timeout=15)
            parsed = parse_channel_html(r.text, name, now=now)
            log.info("telegram_web @%s: %d recent posts", name, len(parsed))
            items += parsed
        except Exception as exc:  # noqa: BLE001 - one bad channel shouldn't stop the rest
            stats.notes.append(f"telegram_web @{name}: {str(exc)[:120]}")
    return items
