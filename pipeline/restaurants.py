"""Map a restaurant name to one row in `restaurants`: "البيك" = "Albaik" = "@albaik"."""
from rapidfuzz import fuzz

from common import db
from pipeline.textnorm import name_key

FUZZY_MIN = 88  # fuzz.ratio on normalized keys; catches spelling variants, not different restaurants
_cache: list[dict] | None = None


def _all() -> list[dict]:
    global _cache
    if _cache is None:
        _cache = db.client().table("restaurants").select("id,name_ar,name_en,aliases").execute().data or []
    return _cache


def known_aliases() -> set[str]:
    """Every alias of every restaurant (used by the prefilter). Ignores very short ones like 'np'."""
    return {a for r in _all() for a in (r.get("aliases") or []) if len(a) >= 3}


def best_fuzzy(keys: set[str], rows: list[dict]) -> dict | None:
    best, best_score = None, 0.0
    for row in rows:
        for alias in row.get("aliases") or []:
            for key in keys:
                if min(len(key), len(alias)) < 3:
                    continue
                score = fuzz.ratio(key, alias)
                if score > best_score:
                    best, best_score = row, score
    return best if best_score >= FUZZY_MIN else None


def lookup(name: str) -> dict | None:
    """Find a restaurant by what someone typed ("البيك", "albaik", "البيكك"). Never creates one."""
    keys = {k for k in (name_key(name),) if k}
    if not keys:
        return None
    rows = _all()
    return next((r for r in rows if keys & set(r.get("aliases") or [])), None) or best_fuzzy(keys, rows)


def resolve(name_ar: str | None, name_en: str | None, handle: str | None) -> int | None:
    keys = {k for k in (name_key(name_ar), name_key(name_en), name_key(handle)) if k}
    if not keys:
        return None
    rows = _all()
    match = next((r for r in rows if keys & set(r.get("aliases") or [])), None) or best_fuzzy(keys, rows)
    if match:
        missing = keys - set(match.get("aliases") or [])
        if missing:
            match["aliases"] = sorted(set(match.get("aliases") or []) | missing)
            update = {"aliases": match["aliases"]}
            if name_en and not match.get("name_en"):
                update["name_en"] = match["name_en"] = name_en
            db.client().table("restaurants").update(update).eq("id", match["id"]).execute()
        return match["id"]
    row = db.client().table("restaurants").insert({
        "name_ar": name_ar or name_en or handle, "name_en": name_en, "aliases": sorted(keys),
    }).execute().data[0]
    rows.append(row)
    return row["id"]
