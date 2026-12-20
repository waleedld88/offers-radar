"""Near-me discovery, offer-page finding on restaurant sites, and screenshot checks."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import serve  # noqa: E402
from collectors import chain_sites  # noqa: E402
from pipeline import nearby, screenshot  # noqa: E402


def test_offers_link_same_site_only():
    links = [("من نحن", "/about"), ("Offers", "https://evil.com/offers"), ("العروض", "/ar/deals#top")]
    assert chain_sites.offers_link("https://www.kudu.com.sa/ar", links) == "https://www.kudu.com.sa/ar/deals"
    assert chain_sites.offers_link("https://a.com/", [("Menu", "/menu"), ("x", "mailto:a@a.com")]) is None
    assert (chain_sites.offers_link("https://www.dominos.sa/ar/", [("العروض", "/ar/pages/order/#!/section/Coupons/")])
            == "https://www.dominos.sa/ar/pages/order/#!/section/Coupons/")


def test_nearest_orders_by_closest_branch():
    groups = [{"name_ar": "بعيد", "branches": [{"lat": 24.80, "lon": 46.70}]},
              {"name_ar": "قريب", "branches": [{"lat": 24.90, "lon": 46.9}, {"lat": 24.714, "lon": 46.676}]},
              {"name_ar": "بلا فروع", "branches": []}]
    out = nearby.nearest(groups, 24.7136, 46.6753)
    assert [g["name_ar"] for g in out] == ["قريب", "بعيد"] and out[0]["km"] < 0.2


def test_where_from_validates():
    assert serve.where_from({"lat": "24.7", "lon": 46.6}) == (24.7, 46.6)
    assert serve.where_from({"lat": 200, "lon": 1}) is None
    assert serve.where_from({"lat": "x"}) is None and serve.where_from({}) is None


def test_screenshot_rejects_bad_input():
    with pytest.raises(ValueError):
        screenshot.add(b"abc", "text/html")
    with pytest.raises(ValueError):
        screenshot.add(b"", "image/jpeg")


def test_skeleton_matches_spellings():
    from pipeline.textnorm import skeleton
    assert len({skeleton(n) for n in ["برجر كينج", "برجر كنج", "برقر كنج", "مطعم برجر كنج"]}) == 1
    assert skeleton("Burger King") == skeleton("burgerking") != skeleton("برجر كنج")
    assert skeleton("هرفي") != skeleton("هارديز")


def test_item_key_matches_rereads_not_neighbours():
    from pipeline.process import item_key
    assert item_key("عرض على تشيكن برجر بسعر مخفض") == item_key("تشيكن برجر (للمسجلين في تطبيق المطعم)")
    assert item_key("عرض الكنج العائلي لـ 4 أفراد بسعر مخفض") == item_key("عرض الكنج العائلي لـ ٤ أفراد")
    assert item_key("وجبتين وابر") != item_key("وجبة وابر")
    assert item_key("تشيكن برجر") != item_key("تشيكن برجر مع مشروب")


def test_pull_radius_and_nearest_count():
    from pipeline import pull
    assert pull.radius_from({}) == 3000 and pull.radius_from({"radius_km": 10}) == 10000
    assert pull.radius_from({"radius_km": 50}) == 10000 and pull.radius_from({"radius_km": "x"}) == 3000
    assert nearby.nearest_count(1000) == 7 and nearby.nearest_count(10000) == 12 and nearby.nearest_count(100) == 6


def test_pull_prepare_offline_choice():
    from pipeline import pull
    state = {}
    focus, sites, errors = pull.prepare({"city": "riyadh", "food": "بيتزا"}, state)
    assert focus[0] == "عروض بيتزا الرياض" and sites == [] and errors == [] and state["focus"] == focus


def test_check_choice_refuses_what_the_page_never_sends():
    from pipeline.pull import check_choice
    assert check_choice({}) is None
    assert check_choice({"city": "tabuk", "food": "مندي", "restaurant": "هرفي", "lat": 28.4, "lon": 36.6, "radius_km": 3}) is None
    for bad in ([], {"city": "dubai"}, {"food": "x"}, {"admin": 1}, {"lat": 99, "lon": 1},
                {"lat": 24, "lon": 46, "radius_km": 7}, {"restaurant": "a" * 80}, {"restaurant": 5}):
        assert check_choice(bad), bad


def test_screenshot_bytes_must_match_type():
    from pipeline.screenshot import looks_like
    assert looks_like(b"\xff\xd8\xff\xe0rest", "image/jpeg") and looks_like(b"\x89PNG\r\n\x1a\nrest", "image/png")
    assert looks_like(b"RIFF\0\0\0\0WEBPrest", "image/webp")
    assert not looks_like(b"<html><script>", "image/jpeg") and not looks_like(b"RIFF\0\0\0\0AVI ", "image/webp")
