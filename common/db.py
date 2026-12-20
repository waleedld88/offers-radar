"""Supabase access. Collectors use the service_role key, which bypasses RLS."""
from functools import lru_cache

from supabase import Client, create_client

from common import config
from common.models import RawItem


@lru_cache(maxsize=1)
def client() -> Client:
    return create_client(config.require("SUPABASE_URL"), config.require("SUPABASE_SERVICE_KEY"))


def insert_raw_items(items: list[RawItem]) -> int:
    """Insert new posts; posts already seen (same platform + key) are skipped. Returns new count."""
    if not items:
        return 0
    unique = {(i.platform, i.external_key): i.to_row() for i in items}
    res = (client().table("raw_items")
           .upsert(list(unique.values()), on_conflict="platform,external_key", ignore_duplicates=True)
           .execute())
    return len(res.data or [])


def watch_list(kind: str) -> list[str]:
    res = client().table("watch_lists").select("value").eq("kind", kind).eq("active", True).execute()
    return [r["value"] for r in res.data or []]


def get_setting(key: str, default=None):
    res = client().table("settings").select("value").eq("key", key).limit(1).execute()
    return res.data[0]["value"] if res.data else default


def set_setting(key: str, value) -> None:
    client().table("settings").upsert({"key": key, "value": value}).execute()


def bump_usage(service: str, units: float = 1) -> float:
    res = client().rpc("bump_usage", {"p_service": service, "p_units": units}).execute()
    return float(res.data or 0)


def usage_today(service: str) -> float:
    return bump_usage(service, 0)


def upload_media(path: str, data: bytes, content_type: str = "image/jpeg") -> str:
    """Store an image in the public 'media' bucket and return its public URL."""
    bucket = client().storage.from_("media")
    bucket.upload(path, data, {"content-type": content_type, "upsert": "true"})
    return bucket.get_public_url(path)
