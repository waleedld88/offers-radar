"""Import restaurants, fast food and cafes for a city from OpenStreetMap (free, open data),
with each branch's location (for "near me").

  python scripts/import_osm.py riyadh
  python scripts/import_osm.py tabuk

Branches of one chain become one restaurant with several branch locations. Arabic/English names of the
same place are merged when OSM links them. Safe to run again.
Data © OpenStreetMap contributors (ODbL).
"""
import argparse
import re
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from common import db  # noqa: E402
from common.urls import clean_site  # noqa: E402
from pipeline.textnorm import name_key  # noqa: E402

BBOX = {  # south, west, north, east
    "riyadh": (24.40, 46.40, 25.10, 47.10),
    "tabuk": (28.28, 36.40, 28.52, 36.72),
}
SERVERS = ("https://overpass-api.de/api/interpreter", "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
           "https://overpass.private.coffee/api/interpreter", "https://overpass.kumi.systems/api/interpreter")
QUERY = """[out:json][timeout:180];
(nwr["amenity"~"^(restaurant|fast_food|cafe|food_court|ice_cream)$"]["name"]({s},{w},{n},{e}););
out tags center;"""
PREFIX_MIN = 6   # "shashawarmaarrawdah" belongs to existing "shashawarma" (alias at least this long)

# Whole words that name a branch location, not the restaurant (e.g. "كودو - السلام مول").
# Whole words only: "مولتو" (Molto) is a restaurant, "مول" alone is a mall.
LOCATION_WORDS = ("مول", "موال", "mall", "فرع", "branch", "طريق", "road", "مطار", "airport", "محطة", "محطه", "station")


def fetch_box(s: float, w: float, n: float, e: float, timeout: int = 240) -> list[dict]:
    for server in SERVERS:
        try:
            r = httpx.post(server, data={"data": QUERY.format(s=s, w=w, n=n, e=e)}, timeout=timeout,
                           headers={"User-Agent": "offers-radar/1.0 (personal hobby project)", "Accept": "*/*"})
            r.raise_for_status()
            return r.json()["elements"]
        except Exception as exc:  # noqa: BLE001 - try the next server
            print("server failed:", server, exc)
    raise RuntimeError("all Overpass servers failed, try again later")


AROUND_QUERY = """[out:json][timeout:50];
(nwr["amenity"~"^(restaurant|fast_food|cafe|food_court|ice_cream)$"]["name"](around:{r},{lat},{lon}););
out tags center;"""


def fetch_around(lat: float, lon: float, radius_m: int = 2500) -> list[dict]:
    """Restaurants within radius_m of a point, fresh from the map (for "near me")."""
    for server in SERVERS:
        try:
            r = httpx.post(server, data={"data": AROUND_QUERY.format(r=int(radius_m), lat=lat, lon=lon)}, timeout=60,
                           headers={"User-Agent": "offers-radar/1.0 (personal hobby project)", "Accept": "*/*"})
            r.raise_for_status()
            return r.json()["elements"]
        except Exception as exc:  # noqa: BLE001 - try the next server
            print("server failed:", server, exc)
    raise RuntimeError("all Overpass servers failed, try again later")


def city_of(lat: float, lon: float) -> str:
    for city, (s, w, n, e) in BBOX.items():
        if s <= lat <= n and w <= lon <= e:
            return city
    return "unknown"


def fetch(city: str) -> list[dict]:
    return fetch_box(*BBOX[city])


def website_of(tags: dict) -> str | None:
    """The place's own site from OSM tags: http/https with a real host. Anyone can edit OSM, so control
    characters and newlines are stripped and anything that doesn't parse as a plain web address is dropped."""
    for k in ("website", "contact:website", "brand:website", "url"):
        if (v := clean_site(tags.get(k))):
            return v
    return None


def is_arabic(s: str) -> bool:
    return any("\u0600" <= ch <= "\u06FF" for ch in s)


def split_name(name: str) -> list[str]:
    """'Sha Shawarma | شا شاورما' → ['Sha Shawarma', 'شا شاورما']. Single-language names are kept whole."""
    parts = [p.strip() for p in re.split(r"\s*[|/]\s*|\s+-\s+", name) if p.strip()]
    if len(parts) > 1 and any(is_arabic(p) for p in parts) and any(not is_arabic(p) for p in parts):
        return parts
    return [name.strip()]


def is_location_name(name: str) -> bool:
    words = set(re.findall(r"[\w']+", name.lower()))
    return bool(words & set(LOCATION_WORDS))


def coords(el: dict) -> tuple[float, float] | None:
    if "lat" in el:
        return el["lat"], el["lon"]
    c = el.get("center")
    return (c["lat"], c["lon"]) if c else None


def group_places(elements: list[dict]) -> list[dict]:
    """Union places that share any name key → one entry per restaurant/chain, with its branches."""
    parent: dict[str, str] = {}

    def find(k):
        while parent.setdefault(k, k) != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k

    names_by_key: dict[str, set[str]] = {}
    site_by_key: dict[str, str] = {}
    element_keys: list[tuple[dict, str]] = []
    for el in elements:
        t = el.get("tags", {})
        names = {piece for f in ("name", "name:ar", "name:en", "brand", "brand:ar", "brand:en") if t.get(f)
                 for piece in split_name(t[f])}
        names = {x for x in names if not is_location_name(x)} or names
        keys = [k for k in (name_key(x) for x in names) if len(k) >= 2]
        if not keys:
            continue
        for k in keys:
            names_by_key.setdefault(k, set()).update(names)
        for a, b in zip(keys, keys[1:]):
            parent[find(a)] = find(b)
        element_keys.append((el, keys[0]))
        if (site := website_of(t)):
            site_by_key.setdefault(keys[0], site)

    groups: dict[str, dict] = {}
    for k, names in names_by_key.items():
        g = groups.setdefault(find(k), {"aliases": set(), "names": set(), "branches": [], "website": None})
        g["aliases"].add(k)
        g["names"] |= names
    for k, site in site_by_key.items():
        groups[find(k)]["website"] = groups[find(k)]["website"] or site
    for el, k in element_keys:
        if (c := coords(el)):
            t = el.get("tags", {})
            groups[find(k)]["branches"].append(
                {"osm_id": f"{el['type']}/{el['id']}", "lat": c[0], "lon": c[1],
                 "name": t.get("name:ar") or t.get("name")})
    out = []
    for g in groups.values():
        ar = sorted((x for x in g["names"] if is_arabic(x)), key=len)
        en = sorted((x for x in g["names"] if not is_arabic(x)), key=len)
        out.append({"name_ar": (ar or en)[0], "name_en": en[0] if en else None, "website": g["website"],
                    "aliases": sorted(g["aliases"]), "branches": g["branches"]})
    return out


def find_existing(aliases: list[str], by_alias: dict[str, dict], long_aliases: list[str]) -> dict | None:
    hit = next((by_alias[a] for a in aliases if a in by_alias), None)
    if hit:
        return hit
    for a in aliases:   # branch named after its area: "shashawarmaarrawdah" → "shashawarma"
        prefix = next((p for p in long_aliases if a.startswith(p)), None)
        if prefix:
            return by_alias[prefix]
    return None


def save_groups(groups: list[dict], city: str) -> tuple[int, int, int]:
    """Add new restaurants, link known ones, save branch locations and websites.
    Returns (new restaurants, alias updates, branches)."""
    rest = db.client().table("restaurants")
    existing = rest.select("id,aliases,website").execute().data or []
    by_alias = {a: r for r in existing for a in r["aliases"]}
    long_aliases = sorted((a for a in by_alias if len(a) >= PREFIX_MIN), key=len, reverse=True)

    new_groups, updated = [], 0
    for g in groups:
        match = find_existing(g["aliases"], by_alias, long_aliases)
        if match:
            g["restaurant_id"] = match["id"]
            extra = set(g["aliases"]) - set(match["aliases"])
            # Only add aliases from exact matches; a prefix match ("…arrawdah") would add area names.
            if extra and any(a in by_alias for a in g["aliases"]):
                match["aliases"] = sorted(set(match["aliases"]) | extra)
                rest.update({"aliases": match["aliases"]}).eq("id", match["id"]).execute()
                updated += 1
            if g.get("website") and not match.get("website"):
                match["website"] = g["website"]
                rest.update({"website": g["website"]}).eq("id", match["id"]).execute()
        else:
            new_groups.append(g)
    for i in range(0, len(new_groups), 200):
        batch = new_groups[i:i + 200]
        rows = rest.insert([{k: g.get(k) for k in ("name_ar", "name_en", "aliases", "website")} for g in batch]).execute().data
        for g, row in zip(batch, rows):
            g["restaurant_id"] = row["id"]

    branches = [{**b, "restaurant_id": g["restaurant_id"], "city": city} for g in groups for b in g["branches"]]
    for i in range(0, len(branches), 500):
        db.client().table("restaurant_branches").upsert(branches[i:i + 500], on_conflict="osm_id").execute()
    return len(new_groups), updated, len(branches)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("city", choices=sorted(BBOX))
    city = p.parse_args().city
    try:
        places = fetch(city)
    except RuntimeError as exc:
        raise SystemExit(str(exc))
    groups = group_places(places)
    print(f"{city}: {len(places)} places → {len(groups)} restaurants")
    new, updated, branches = save_groups(groups, city)
    print(f"added {new} new restaurants, updated aliases on {updated}, saved {branches} branch locations")


if __name__ == "__main__":
    main()
