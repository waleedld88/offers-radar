"""Deliver an alert: dashboard 🔔 list (always), phone/browser push (Web Push), Telegram (only if configured)."""
import html
import json
import logging
import re
from datetime import datetime, timezone

from common import config, db
from common.retry import http_post

log = logging.getLogger("radar")
_TAGS = re.compile(r"<[^>]+>")
_DROP_LINES = ("المصدر:", "كل العروض")     # links make sense in Telegram, not in a push notification


def to_plain(text_html: str) -> tuple[str, str]:
    """Telegram-style HTML message → (title, body) plain text for the dashboard and push."""
    lines = [html.unescape(_TAGS.sub("", ln)).strip() for ln in text_html.split("\n")]
    lines = [ln for ln in lines if ln and not ln.startswith(_DROP_LINES)]
    return (lines[0] if lines else "عرض جديد"), "\n".join(lines[1:])


def web_push(title: str, body: str, offer_id: int | None) -> int:
    if not (config.VAPID_PRIVATE_KEY and config.VAPID_SUBJECT):
        return 0
    from pywebpush import WebPushException, webpush   # imported here: only needed when push is set up

    subs = db.client().table("push_subscriptions").select("*").execute().data or []
    url = f"{config.DASHBOARD_URL}#offer-{offer_id}" if offer_id and config.DASHBOARD_URL else config.DASHBOARD_URL
    payload = json.dumps({"title": title, "body": body[:300], "url": url or "/", "offer_id": offer_id},
                         ensure_ascii=False)
    delivered = 0
    for s in subs:
        try:
            webpush({"endpoint": s["endpoint"], "keys": {"p256dh": s["p256dh"], "auth": s["auth"]}}, payload,
                    vapid_private_key=config.VAPID_PRIVATE_KEY, vapid_claims={"sub": config.VAPID_SUBJECT},
                    ttl=24 * 3600)
            delivered += 1
            db.client().table("push_subscriptions").update(
                {"last_ok_at": datetime.now(timezone.utc).isoformat()}).eq("id", s["id"]).execute()
        except WebPushException as exc:
            status = getattr(exc.response, "status_code", None)
            if status in (404, 410):      # the phone/browser unsubscribed: forget it
                db.client().table("push_subscriptions").delete().eq("id", s["id"]).execute()
            else:
                log.warning("push failed (%s): %s", status, exc)
    return delivered


def telegram(text_html: str) -> None:
    if not (config.TELEGRAM_BOT_TOKEN and config.TELEGRAM_CHAT_ID):
        return
    for chat in filter(None, (config.TELEGRAM_CHAT_ID, config.SHARE_CHAT_ID)):
        try:
            http_post(f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/sendMessage",
                      json={"chat_id": chat, "text": text_html, "parse_mode": "HTML",
                            "disable_web_page_preview": True})
        except Exception:  # noqa: BLE001 - optional channel
            log.exception("telegram send failed")


def deliver(text_html: str, offer_id: int | None = None, kind: str = "offer") -> None:
    """The dashboard row is the record of the alert; if it can't be saved, raise so the offer is retried."""
    title, body = to_plain(text_html)
    db.client().table("notifications").insert(
        {"offer_id": offer_id, "kind": kind, "title": title, "body": body}).execute()
    try:
        web_push(title, body, offer_id)
    except Exception:  # noqa: BLE001 - the 🔔 list already has it
        log.exception("web push failed")
    telegram(text_html)
