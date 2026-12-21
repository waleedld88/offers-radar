"""URL normalization so the same post seen twice gets the same key, and safety checks for URLs we fetch."""
import ipaddress
import re
import socket
from functools import lru_cache
from urllib.parse import parse_qsl, urlencode, urlparse, urlsplit, urlunsplit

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


# ───────────────────────── safety checks for URLs we fetch or pass on ─────────────────────────
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")          # control characters, newlines, tabs
_HOST = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*\.?$")


class UnsafeURL(ValueError):
    """A URL we refuse to fetch: not http(s), or its host is (or resolves to) a private/internal address."""


def clean_site(url) -> str | None:
    """A restaurant website we can store and pass around safely: http(s), a real host, no whitespace or
    control characters (OSM tags can hold newlines), no '|' (our list separator). None if it isn't one."""
    url = _CONTROL.sub("", str(url or "")).strip()
    if not url or "|" in url or "\\" in url or re.search(r"\s", url):
        return None
    try:
        p = urlparse(url)
        p.port                                            # raises on a bad port
        host = (p.hostname or "").encode("idna").decode("ascii").lower()
    except (ValueError, UnicodeError):
        return None
    if p.scheme.lower() not in ("http", "https") or not p.netloc or not host or p.username or p.password:
        return None
    if not _HOST.match(host) and not _is_ip(host):
        return None
    return url


def _is_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host.strip("[]"))
        return True
    except ValueError:
        return False


def _blocked_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped:                                # ::ffff:127.0.0.1
            return _blocked_ip(ip.ipv4_mapped)
        if ip.sixtofour:                                  # 2002:7f00:1::
            return _blocked_ip(ip.sixtofour)
        if ip.teredo:
            return _blocked_ip(ip.teredo[1])
    return (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast
            or ip.is_unspecified or not ip.is_global)       # not global: 100.64/10 (cloud metadata), etc.


@lru_cache(maxsize=1024)
def _host_is_public(host: str, port: int) -> bool:
    try:
        infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    except (OSError, UnicodeError):
        return False                                      # can't resolve: don't fetch
    addrs = {info[4][0].split("%")[0] for info in infos}
    try:
        return bool(addrs) and not any(_blocked_ip(ipaddress.ip_address(a)) for a in addrs)
    except ValueError:
        return False


def is_public_url(url) -> bool:
    """True only for an http(s) URL whose host resolves to public internet addresses only
    (no private, loopback, link-local, reserved, multicast or cloud-metadata IPs, IPv4 or IPv6)."""
    try:
        p = urlparse(str(url or ""))
        port = p.port or (443 if p.scheme.lower() == "https" else 80)
    except ValueError:
        return False
    if p.scheme.lower() not in ("http", "https") or not p.hostname:
        return False
    return _host_is_public(p.hostname.lower(), port)


def require_public_url(url) -> str:
    if not is_public_url(url):
        raise UnsafeURL("refused: not a public http(s) URL")
    return url
