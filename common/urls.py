"""URL normalization so the same post seen twice gets the same key."""
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

_TRACKING = {"igsh", "igshid", "utm_source", "utm_medium", "utm_campaign", "utm_term",
             "utm_content", "fbclid", "gclid", "s", "t", "si", "ref", "_r", "is_from_webapp",
             "sender_device", "share_app_id"}
_HOST_ALIASES = {"twitter.com": "x.com", "mobile.twitter.com": "x.com", "m.tiktok.com": "tiktok.com",
                 "vm.tiktok.com": "vm.tiktok.com", "m.facebook.com": "facebook.com"}


def normalize_url(url: str) -> str:
    parts = urlsplit(url.strip())
    host = parts.netloc.lower()
    host = host[4:] if host.startswith("www.") else host
    host = _HOST_ALIASES.get(host, host)
    query = [(k, v) for k, v in parse_qsl(parts.query) if k.lower() not in _TRACKING]
    path = parts.path.rstrip("/") or "/"
    return urlunsplit(("https", host, path, urlencode(sorted(query)), ""))
