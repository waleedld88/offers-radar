""""Near me" for the pull button: the restaurants around you, fresh from the map.

Every restaurant within a few km is fetched from OpenStreetMap right now, new ones are added to our
list with their branch locations (so distance sorting knows them), and the nearest ones come back so
the pull can search for their offers by name and read their websites.
"""
import math
import sys
from pathlib import Path

from common import db

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import import_osm  # noqa: E402

RADIUS_M = 2500
NEAREST = 8


def km(lat1, lon1, lat2, lon2) -> float:
    p = math.pi / 180
    a = (math.sin((lat2 - lat1) * p / 2) ** 2
         + math.cos(lat1 * p) * math.cos(lat2 * p) * math.sin((lon2 - lon1) * p / 2) ** 2)
    return 12742 * math.asin(math.sqrt(a))


def nearest(groups: list[dict], lat: float, lon: float, n: int = NEAREST) -> list[dict]:
    """Restaurants ordered by their closest branch; each gets "km"."""
    out = []
    for g in groups:
        if g["branches"]:
            g = {**g, "km": min(km(lat, lon, b["lat"], b["lon"]) for b in g["branches"])}
            out.append(g)
    return sorted(out, key=lambda g: g["km"])[:n]


def from_saved(lat: float, lon: float, radius_m: int = RADIUS_M) -> list[dict]:
    """The map is down: use the branch locations we already saved."""
    d = radius_m / 111000
    rows = (db.client().table("restaurant_branches").select("lat,lon,restaurants(name_ar,website)")
            .gte("lat", lat - d).lte("lat", lat + d).gte("lon", lon - d * 1.2).lte("lon", lon + d * 1.2)
            .limit(2000).execute().data or [])
    groups: dict[str, dict] = {}
    for r in rows:
        rest = r.get("restaurants") or {}
        g = groups.setdefault(rest.get("name_ar") or "?", {"name_ar": rest.get("name_ar"), "website": rest.get("website"),
                                                          "branches": []})
        g["branches"].append({"lat": r["lat"], "lon": r["lon"]})
    return [g for g in groups.values() if g["name_ar"]]


def nearest_count(radius_m: int) -> int:
    """A wider search looks at more restaurants: 1 km → 6, 2.5 km → 8, 5 km → 10, 10 km → 12."""
    return max(6, min(12, 6 + round(radius_m / 1250)))


def discover(lat: float, lon: float, radius_m: int = RADIUS_M) -> dict:
    """Fetch, save and return {"city", "added", "places", "fresh", "nearest": [{"name","km","website"}]}."""
    city = import_osm.city_of(lat, lon)
    try:
        groups = import_osm.group_places(import_osm.fetch_around(lat, lon, radius_m))
        added, _, _ = import_osm.save_groups(groups, city)
        fresh = True
    except RuntimeError:
        groups, added, fresh = from_saved(lat, lon, radius_m), 0, False
    near = nearest(groups, lat, lon, nearest_count(radius_m))
    ids = [g["restaurant_id"] for g in near if g.get("restaurant_id")]
    known = {r["id"]: r for r in (db.client().table("restaurants").select("id,name_ar,website").in_("id", ids)
             .execute().data or [])} if ids else {}
    near = [{"name": known.get(g.get("restaurant_id"), {}).get("name_ar") or g["name_ar"], "km": round(g["km"], 2),
             "website": g.get("website") or known.get(g.get("restaurant_id"), {}).get("website")} for g in near]
    return {"city": city, "added": added, "places": len(groups), "fresh": fresh, "nearest": near}
