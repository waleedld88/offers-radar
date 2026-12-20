"""Offline tests for dashboard/push notifications."""
from pipeline import alerts, notify


def test_to_plain_strips_html_and_links():
    o = {"restaurant_name": "البيك & كودو", "description_ar": "خصم 50%", "offer_type": "percent",
         "discount_percent": 50, "city": "riyadh", "is_favorite": True, "promo_code": "A1",
         "sources": [{"url": "https://x.com/p/1", "platform": "x"}]}
    title, body = notify.to_plain(alerts.format_message(o, 40, 20))
    assert title == "⭐ 🍽 البيك & كودو"
    assert "<" not in body and "الكود: A1" in body and "المصدر" not in body


def test_deliver_saves_then_pushes(monkeypatch):
    rows, pushes = [], []

    class Table:
        def insert(self, row):
            rows.append(row)
            return self

        def execute(self):
            return self

    class Client:
        def table(self, name):
            assert name == "notifications"
            return Table()

    monkeypatch.setattr(notify.db, "client", lambda: Client())
    monkeypatch.setattr(notify, "web_push", lambda t, b, oid: pushes.append((t, oid)) or 1)
    monkeypatch.setattr(notify, "telegram", lambda text: None)
    notify.deliver("<b>هرفي</b>\nبرقر بـ 10", 7)
    assert rows == [{"offer_id": 7, "kind": "offer", "title": "هرفي", "body": "برقر بـ 10"}]
    assert pushes == [("هرفي", 7)]
