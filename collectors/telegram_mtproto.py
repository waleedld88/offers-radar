"""Telegram through a user account (Telethon): global search of public channels + watched channels.

Use a secondary phone number. FloodWait limits are respected by sleeping (short waits)
or stopping this run (long waits); the next run continues.
"""
import asyncio
from datetime import datetime, timedelta, timezone

from telethon import TelegramClient, errors, functions, types
from telethon.sessions import StringSession

from common import config, db
from common.models import RawItem
from common.runs import RunStats
from pipeline import seasons

LOOKBACK = timedelta(hours=6)
MAX_PHOTO_BYTES = 3_000_000


def message_url(chat, msg) -> str | None:
    username = getattr(chat, "username", None)
    return f"https://t.me/{username}/{msg.id}" if username else None


async def to_item(client, chat, msg, stats: RunStats) -> RawItem | None:
    url = message_url(chat, msg)
    key = url or f"tg:{getattr(chat, 'id', 'x')}:{msg.id}"
    media = []
    # Keep the photo when the post is mostly an image (the price is often written on it).
    if isinstance(msg.media, types.MessageMediaPhoto) and len(msg.message or "") < 400:
        try:
            data = await client.download_media(msg, file=bytes)
            if data and len(data) <= MAX_PHOTO_BYTES:
                media.append(db.upload_media(f"telegram/{key.replace('/', '_').replace(':', '_')}.jpg", data))
        except Exception as exc:  # noqa: BLE001
            stats.notes.append(f"photo download failed {key}: {exc}")
    if not (msg.message or media):
        return None
    return RawItem(platform="telegram", collector="telegram", external_key=key, url=url,
                   author=getattr(chat, "title", None) or getattr(chat, "username", None),
                   text=msg.message or "", media_urls=media, posted_at=msg.date)


async def run(stats: RunStats) -> list[RawItem]:
    since = datetime.now(timezone.utc) - LOOKBACK
    items: list[RawItem] = []
    client = TelegramClient(StringSession(config.require("TG_SESSION")),
                            int(config.require("TG_API_ID")), config.require("TG_API_HASH"))
    await client.connect()
    if not await client.is_user_authorized():
        raise RuntimeError("TG_SESSION is not authorized; run scripts/make_telethon_session.py again")
    try:
        # 1) watched channels: everything new in the lookback window
        for name in db.watch_list("telegram_channel"):
            try:
                chat = await client.get_entity(name)
                async for msg in client.iter_messages(chat, limit=50):
                    if msg.date < since:
                        break
                    if item := await to_item(client, chat, msg, stats):
                        items.append(item)
            except errors.FloodWaitError as exc:
                stats.notes.append(f"flood wait {exc.seconds}s at channel {name}, stopping early")
                return items
            except Exception as exc:  # noqa: BLE001
                stats.notes.append(f"channel {name} failed: {exc}")

        # 2) global search, a few keywords per run in rotation
        # Regular keywords rotate a few per run; up to 2 season keywords are added to every run.
        keywords = db.watch_list("keyword")
        batch = seasons.active_keywords()[:2]
        if keywords:
            start = int(db.get_setting("state:telegram_kw_index", 0) or 0) % len(keywords)
            regular = (keywords + keywords)[start:start + config.TG_GLOBAL_KEYWORDS_PER_RUN]
            db.set_setting("state:telegram_kw_index", start + len(regular))
            batch += regular
        if batch:
            for kw in batch:
                try:
                    res = await client(functions.messages.SearchGlobalRequest(
                        q=kw, filter=types.InputMessagesFilterEmpty(), min_date=since, max_date=None,
                        offset_rate=0, offset_peer=types.InputPeerEmpty(), offset_id=0, limit=30,
                        broadcasts_only=True))
                    chats = {c.id: c for c in res.chats}
                    for msg in res.messages:
                        chat = chats.get(getattr(msg.peer_id, "channel_id", None))
                        if chat and (item := await to_item(client, chat, msg, stats)):
                            items.append(item)
                except errors.FloodWaitError as exc:
                    if exc.seconds > 60:
                        stats.notes.append(f"flood wait {exc.seconds}s on global search, stopping early")
                        break
                    await asyncio.sleep(exc.seconds + 1)
                await asyncio.sleep(2)
    finally:
        await client.disconnect()
    return items


def collect(stats: RunStats) -> list[RawItem]:
    if not (config.TG_SESSION and config.TG_API_ID and config.TG_API_HASH):
        stats.notes.append("Telethon not configured, skipped")
        return []
    return asyncio.run(run(stats))
