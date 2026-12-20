"""The dashboard's "pull now" choices become safe, focused searches."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import serve  # noqa: E402


def test_focus_from_restaurant_and_city():
    assert serve.focus_queries({"city": "riyadh", "restaurant": "بيتزا هت"}) == [
        "عروض بيتزا هت الرياض", "خصم بيتزا هت الرياض", "كود خصم بيتزا هت"]


def test_focus_from_food_or_city_only_and_empty():
    assert serve.focus_queries({"food": "برقر", "city": ""})[0] == "عروض برقر"
    assert serve.focus_queries({"city": "tabuk"}) == ["عروض مطاعم تبوك", "خصم مطعم تبوك"]
    assert serve.focus_queries({}) == []


def test_focus_strips_operators_and_length():
    q = serve.focus_queries({"restaurant": 'x" OR from:evil | site:bad.com ' + "a" * 80})[0]
    assert '"' not in q and "|" not in q and ":" not in q and len(q) <= len("عروض ") + 40
