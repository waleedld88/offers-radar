"""Offline tests for "is there a cheaper way?" (no network, no Supabase)."""
from pipeline import compare


def test_pay_for_order():
    pct = {"offer_type": "percent", "discount_percent": 30}
    assert compare.pay_for_order(pct, 45) == 31.5
    capped = {"offer_type": "percent", "discount_percent": 50, "max_discount": 15}
    assert compare.pay_for_order(capped, 45) == 30.0                     # cap: 15 off, not 22.5
    minimum = {"offer_type": "amount_off", "discount_amount": 20, "min_order": 60}
    assert compare.pay_for_order(minimum, 45) is None                    # order too small for the offer
    assert compare.pay_for_order(minimum, 80) == 60.0
    assert compare.pay_for_order({"offer_type": "fixed_price", "price_after": 15}, 45) == 15.0
    assert compare.pay_for_order({"offer_type": "bogo"}, 45) is None


def test_usable_respects_cards_and_expiry():
    st = {"cards": ["alrajhi"]}
    assert compare._usable({"payment_method": "alrajhi"}, st)
    assert not compare._usable({"payment_method": "stc_bank"}, st)
    assert compare._usable({"payment_method": "stc_bank"}, {"cards": None})   # cards not set: show all
    assert not compare._usable({"expired": True}, st)


def test_check_message(monkeypatch):
    kudu_offer = {"restaurant_id": 2, "restaurant_name": "كودو", "description_ar": "خصم 50% على كل الطلبات",
                  "offer_type": "percent", "discount_percent": 50}
    albaik_code = {"restaurant_id": 1, "description_ar": "خصم 30% بكود", "offer_type": "percent",
                   "discount_percent": 30, "promo_code": "BAIK30", "app_only": True}
    monkeypatch.setattr(compare.alerts, "load_settings", lambda: {"cards": None})
    monkeypatch.setattr(compare.restaurants, "lookup", lambda name: {"id": 1, "name_ar": "البيك"})
    monkeypatch.setattr(compare, "same_restaurant_options",
                        lambda rid, total, st: [(compare.pay_for_order(albaik_code, total), albaik_code)])
    monkeypatch.setattr(compare, "guess_food", lambda rid: "broasted")
    monkeypatch.setattr(compare, "alternatives",
                        lambda food, total, st, ex: [(compare.pay_for_order(kudu_offer, total), kudu_offer, 3.2)])
    msg = compare.check("البيك", 45)
    assert "نفس المطعم أرخص" in msg and "31.5" in msg and "BAIK30" in msg and "من تطبيق المطعم" in msg
    assert "بديل أرخص: كودو" in msg and "22.5" in msg and "3.2 كم" in msg


def test_check_nothing_cheaper(monkeypatch):
    monkeypatch.setattr(compare.alerts, "load_settings", lambda: {"cards": None})
    monkeypatch.setattr(compare.restaurants, "lookup", lambda name: {"id": 1, "name_ar": "البيك"})
    monkeypatch.setattr(compare, "same_restaurant_options", lambda *a: [])
    monkeypatch.setattr(compare, "guess_food", lambda rid: None)
    assert "ما لقيت أرخص" in compare.check("البيك", 45)
