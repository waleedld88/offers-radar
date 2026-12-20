"""A "pull now" from the dashboard button: what to look for, and the run itself.

Used in two places with the same logic:
  - scripts/serve.py on this PC (stg), and
  - .github/workflows/pull.yml, started by the Vercel function dashboard/api/pull.js:
      python -m pipeline.pull prepare '<choice json>'   → focus/sites into $GITHUB_ENV
      python -m pipeline.run collect <name> ...          → one workflow step per collector
      python -m pipeline.pull finish <started_at iso>    → a 🔔 notification with what it found

A choice is {"city", "food", "restaurant", "lat", "lon", "radius_km"}; everything is optional and checked.

Privacy (the repo is public, so anyone can read Actions logs and run inputs):
  - the choice reaches GitHub encrypted (AES-256-GCM, key PULL_KEY in Vercel and in GitHub secrets),
    so your position never shows in the run's inputs;
  - every search term and site is masked (::add-mask::) before anything runs, so later logs show ***;
  - this module prints counts only, never names, places or error text that could hold a URL.
"""
import base64
import json
import os
import re
import sys
from datetime import datetime, timezone

STEPS = [("rss", "الأخبار"), ("telegram_web", "قنوات تيليقرام"), ("coupons", "مواقع الكوبونات"),
         ("search", "البحث"), ("chain_sites", "مواقع المطاعم"), ("apify", "تيك توك وانستقرام وإكس"),
         ("process", "قراءة العروض بالذكاء الاصطناعي")]
CITY_AR = {"riyadh": "الرياض", "tabuk": "تبوك"}
RADII_KM = (1, 3, 5, 10)
FOODS = ("بيتزا", "برقر", "شاورما", "بروستد", "قهوة", "حلويات", "سوشي", "مندي", "فطور", "آيس كريم")
FIELDS = {"city", "food", "restaurant", "lat", "lon", "radius_km"}
MAX_FOCUS, MAX_SITES = 12, 8


def clean_term(value) -> str:
    """Letters, digits and spaces only (no search operators, no '|'), at most 40 characters."""
    return " ".join(re.sub(r"[^\w\s]", " ", str(value or "")).split())[:40]


def focus_queries(choice: dict) -> list[str]:
    """What to search for: the restaurant or food you chose, in your city. Empty = the normal full pull."""
    city = CITY_AR.get(choice.get("city"), "")
    subject = clean_term(choice.get("restaurant")) or clean_term(choice.get("food"))
    if subject:
        return [" ".join(f"{w} {subject} {city}".split()) for w in ("عروض", "خصم")] + [f"كود خصم {subject}"]
    if city:
        return [f"عروض مطاعم {city}", f"خصم مطعم {city}"]
    return []


def check_choice(choice) -> str | None:
    """Don't trust the browser: the reason a choice is refused (→ HTTP 400), or None if it's fine.
    Same rules as dashboard/api/pull.js."""
    if not isinstance(choice, dict):
        return "bad body"
    if set(choice) - FIELDS:
        return "unknown field"
    if choice.get("city") not in (None, "", *CITY_AR):
        return "bad city"
    if choice.get("food") not in (None, "", *FOODS):
        return "bad food"
    if not isinstance(choice.get("restaurant", ""), str) or len(choice.get("restaurant") or "") > 60:
        return "bad restaurant"
    has_pos = choice.get("lat") is not None or choice.get("lon") is not None
    if has_pos and where_from(choice) is None:
        return "bad position"
    if choice.get("radius_km") not in (None, *RADII_KM):
        return "bad radius"
    return None


def where_from(choice: dict) -> tuple[float, float] | None:
    """The phone's position, if it sent a sane one."""
    try:
        lat, lon = float(choice.get("lat")), float(choice.get("lon"))
    except (TypeError, ValueError):
        return None
    return (lat, lon) if -90 <= lat <= 90 and -180 <= lon <= 180 else None


def radius_from(choice: dict) -> int:
    """Search radius in metres: one of RADII_KM (default 3 km)."""
    try:
        km = float(choice.get("radius_km") or 3)
    except (TypeError, ValueError):
        km = 3
    return int(min(RADII_KM, key=lambda r: abs(r - km)) * 1000)


def follow(restaurant: str, state: dict) -> list[str]:
    """A restaurant you searched for: watch it from now on (under its known name if we have it),
    and return its website(s) to read in this pull."""
    from common import db
    from pipeline.textnorm import skeleton
    name = clean_term(restaurant)
    key = skeleton(name)
    if len(name) < 3 or not key:
        return []
    rows = db.client().table("restaurants").select("name_ar,website,aliases").execute().data or []
    known = [r for r in rows if key in {skeleton(a) for a in [r["name_ar"], *(r.get("aliases") or [])] if a}]
    name = clean_term(known[0]["name_ar"]) if known else name
    db.client().table("watch_lists").upsert({"kind": "keyword", "value": f"عروض {name}"},
                                            on_conflict="kind,value").execute()
    state["followed"] = name
    return [r["website"] for r in known if r.get("website")][:2]


def prepare(choice: dict, state: dict) -> tuple[list[str], list[str], list[str]]:
    """Turn a choice into (search queries, websites to read, errors). Fills state["nearby"/"followed"]."""
    choice = choice if isinstance(choice, dict) else {}
    focus, sites, errors = focus_queries(choice), [], []
    restaurant = str(choice.get("restaurant") or "")
    if restaurant:
        try:
            sites = follow(restaurant, state)
            official = state.get("followed")
            if official and official != clean_term(restaurant):   # search both spellings
                focus += [f"عروض {official}", f"خصم {official}"]
        except Exception as exc:  # noqa: BLE001 - the pull still runs
            print("follow failed:", type(exc).__name__, file=sys.stderr)
    pos = where_from(choice)
    if pos:
        from pipeline import nearby
        state["step"] = "المطاعم القريبة منك"
        try:
            radius = radius_from(choice)
            found = nearby.discover(*pos, radius_m=radius)
            state["nearby"] = {"places": found["places"], "added": found["added"], "fresh": found["fresh"],
                               "radius_km": radius / 1000,
                               "nearest": [f"{n['name']} ({n['km']} كم)" for n in found["nearest"]]}
            focus += [f"عروض {clean_term(n['name'])}" for n in found["nearest"] if clean_term(n["name"])]
            sites += [n["website"] for n in found["nearest"] if n.get("website")]
        except Exception as exc:  # noqa: BLE001 - the normal pull still runs
            errors.append("المطاعم القريبة")
            print("nearby failed:", type(exc).__name__, file=sys.stderr)
    focus = list(dict.fromkeys(focus))[:MAX_FOCUS]
    sites = list(dict.fromkeys(sites))[:MAX_SITES]
    state["focus"] = focus
    return focus, sites, errors


def new_offers_since(started_at: str) -> list[dict]:
    from common import db
    return (db.client().table("offers").select("id,restaurant_label,description_ar")
            .gte("first_seen_at", started_at).eq("hidden", False).order("id").execute().data or [])


def finish(started_at: str, state: dict | None = None) -> str:
    """Tell the dashboard (🔔) what this pull found."""
    from common import db
    state = state or {}
    if not started_at:   # prepare failed before it could note the start: look at the last half hour
        started_at = datetime.fromtimestamp(datetime.now(timezone.utc).timestamp() - 1800, timezone.utc).isoformat()
    fresh = new_offers_since(started_at)
    what = f" عن «{state['followed']}»" if state.get("followed") else ""
    if fresh:
        names = "، ".join(dict.fromkeys(o["restaurant_label"] for o in fresh))[:180]
        body = f"لقيت {len(fresh)} عرض جديد{what}: {names}"
    else:
        body = f"دوّرت{what} وما لقيت عروض جديدة الحين. كل اللي لقيته موجود عندك."
    db.client().table("notifications").insert({"kind": "system", "title": "خلص التدوير ✓", "body": body}).execute()
    return body


def decrypt_choice(token: str, key_b64: str) -> dict:
    """The encrypted choice from dashboard/api/pull.js: base64url(iv[12] + ciphertext + tag[16])."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    pad = lambda s: s + "=" * (-len(s) % 4)   # noqa: E731
    key = base64.urlsafe_b64decode(pad(key_b64.strip()))
    raw = base64.urlsafe_b64decode(pad(token.strip()))
    return json.loads(AESGCM(key).decrypt(raw[:12], raw[12:], None))


def read_choice(arg: str) -> dict:
    """In GitHub Actions only an encrypted choice is accepted; on this PC plain JSON is fine."""
    key = os.environ.get("PULL_KEY", "")
    try:
        if key and arg and not arg.lstrip().startswith("{"):
            choice = decrypt_choice(arg, key)
        elif os.environ.get("GITHUB_ACTIONS") and arg.strip() not in ("", "{}"):
            print("plain choice refused in Actions", file=sys.stderr)
            return {}
        else:
            choice = json.loads(arg or "{}")
    except Exception:  # noqa: BLE001 - a bad or tampered input: do the normal pull
        print("choice unreadable, doing the normal pull", file=sys.stderr)
        return {}
    return choice if check_choice(choice) is None else {}


def main() -> None:
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "prepare":
        choice = read_choice(sys.argv[2] if len(sys.argv) > 2 else "")
        ci = bool(os.environ.get("GITHUB_ACTIONS"))
        if ci:   # hide the position and the chosen words from every later log line
            for v in (choice.get("restaurant"), choice.get("food"), choice.get("lat"), choice.get("lon")):
                if v not in (None, ""):
                    print(f"::add-mask::{v}")
        state: dict = {}
        focus, sites, errors = prepare(choice, state)
        if ci:
            for v in [*focus, *sites, state.get("followed")] + [n.split(" (")[0] for n in (state.get("nearby") or {}).get("nearest", [])]:
                if v:
                    print(f"::add-mask::{v}")
        lines = [f"RADAR_FOCUS={'|'.join(focus)}", f"RADAR_SITES={'|'.join(sites)}",
                 f"RADAR_FOLLOWED={state.get('followed') or ''}",
                 f"RADAR_STARTED={datetime.now(timezone.utc).isoformat()}"]
        out = os.environ.get("GITHUB_ENV")
        if out:
            with open(out, "a", encoding="utf-8") as f:
                f.write("\n".join(lines) + "\n")
        near = state.get("nearby") or {}
        print(f"prepared: {len(focus)} searches, {len(sites)} sites, nearby places={near.get('places', 0)}"
              + (f", problems: {len(errors)}" if errors else ""))
    elif cmd == "finish":
        started = sys.argv[2] if len(sys.argv) > 2 else os.environ.get("RADAR_STARTED", "")
        body = finish(started, {"followed": os.environ.get("RADAR_FOLLOWED")})
        print("finished, notification written" if os.environ.get("GITHUB_ACTIONS") else body)
    else:
        raise SystemExit("usage: python -m pipeline.pull prepare '<json>' | finish <started_at>")


if __name__ == "__main__":
    main()
