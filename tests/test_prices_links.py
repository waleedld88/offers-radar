"""Budget honesty (an unpriced discount is not "within 5 riyals"), the daily link check, and the page's own rules."""
import shutil
import subprocess
from pathlib import Path

import pytest

from collectors import link_check
from pipeline import prices


def offer(**k):
    return {"offer_type": "percent", "description_ar": "", "category": "home", **k}


@pytest.mark.parametrize("o,pay", [
    (offer(discount_percent=50, description_ar="خصم 50% على جميع الكنب"), None),
    (offer(discount_percent=33, price_after=3.99, description_ar="خصم 33% على بصل أحمر"), 3.99),
    (offer(offer_type="bogo", price_after=5, description_ar="اطلب واحد والثاني بـ 5 ريال فقط."), None),
    (offer(offer_type="combo", price_after=5, description_ar="اطلب بيتزا جراند وأضف بيتزا وسط بـ 5 ريال"), None),
    (offer(offer_type="fixed_price", price_after=13, description_ar="وجبة جونيور مقابل 13 ريال عند شراء تذكرة"), None),
    (offer(offer_type="fixed_price", price_after=16, description_ar="تذكرة بـ 16 ريال عند الدفع بالبطاقة"), 16),
    (offer(offer_type="fixed_price", price_after=5, description_ar="مشروب صغير بـ 5 ريال داخل الفروع."), 5),
    (offer(offer_type="amount_off", discount_amount=200, description_ar="خصم 200 ريال على ساعة"), None),
    (offer(offer_type="amount_off", discount_amount=30, min_order=60), 30),
    (offer(discount_percent=50, min_order=100, max_discount=20), 80),
    (offer(offer_type="free_item", price_after=0, description_ar="مشروب مجاني عند شراء وجبة"), None),
    (offer(offer_type="free_item", price_after=0, description_ar="3 أشهر مجاناً من بريميوم"), 0),
])
def test_known_pay(o, pay):
    assert prices.known_pay(o) == pay


def test_budget_alerts_skip_unpriced_sofas_but_keep_food_discounts():
    assert not prices.fits(offer(discount_percent=50), 20)
    assert prices.fits(offer(discount_percent=50, category="restaurants"), 20)
    assert not prices.fits(offer(discount_percent=50, min_order=100, category="restaurants"), 20)


def test_dead_links_hide_only_when_every_source_is_gone():
    gone = {"https://a.com/1": True, "https://a.com/2": False, "https://b.com/1": None}
    src = {1: {"https://a.com/1"}, 2: {"https://a.com/1", "https://x.com/s/1"}, 3: {"https://a.com/2"},
           4: {"https://b.com/1"}, 5: {"https://a.com/1", ""}, 6: set()}
    assert link_check.offers_to_hide(src, gone) == ([1], [])


def test_a_broken_site_does_not_wipe_its_offers():
    gone = {f"https://a.com/{i}": True for i in range(6)}
    assert link_check.offers_to_hide({i: {f"https://a.com/{i}"} for i in range(6)}, gone) == ([], ["a.com"])


def test_dashboard_rules():
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    done = subprocess.run(["node", str(Path(__file__).with_name("logic.test.mjs"))], capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stdout + done.stderr
