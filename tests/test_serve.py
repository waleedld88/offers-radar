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


def test_csp_same_on_vercel_and_locally():
    import json
    vercel = json.loads((Path(serve.DASHBOARD) / "vercel.json").read_text(encoding="utf-8"))
    sent = {h["key"]: h["value"] for h in vercel["headers"][0]["headers"]}
    policy = serve.csp("https://abc.supabase.co")
    assert "'unsafe-inline'" not in policy and "'unsafe-eval'" not in policy
    assert "connect-src 'self' https://abc.supabase.co wss://abc.supabase.co https://eu.i.posthog.com https://eu-assets.i.posthog.com;" in policy
    if (Path(serve.DASHBOARD) / "config.js").exists():
        assert sent["Content-Security-Policy"] == serve.SECURITY_HEADERS["Content-Security-Policy"]
    for k, v in sent.items():
        if k != "Content-Security-Policy":
            assert serve.SECURITY_HEADERS[k] == v
