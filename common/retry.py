"""Retry with exponential backoff, and a simple per-minute rate limiter."""
import random
import time
from functools import wraps

import httpx

RETRYABLE_STATUS = {429, 500, 502, 503, 504}


def retry(attempts: int = 4, base: float = 2.0, retry_on: tuple = (httpx.TransportError,)):
    def deco(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            for i in range(attempts):
                try:
                    return fn(*args, **kwargs)
                except httpx.HTTPStatusError as exc:
                    if exc.response.status_code not in RETRYABLE_STATUS or i == attempts - 1:
                        raise
                except retry_on:
                    if i == attempts - 1:
                        raise
                time.sleep(base ** i + random.random())
        return wrapper
    return deco


class RateLimiter:
    """Allow at most `per_minute` calls; sleeps when the budget is used up."""

    def __init__(self, per_minute: int):
        self.interval = 60.0 / max(per_minute, 1)
        self._next = 0.0

    def wait(self):
        now = time.monotonic()
        if now < self._next:
            time.sleep(self._next - now)
        self._next = max(now, self._next) + self.interval


HTTP_HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; offers-radar/1.0)"}


@retry()
def http_get(url: str, **kwargs) -> httpx.Response:
    r = httpx.get(url, headers={**HTTP_HEADERS, **kwargs.pop("headers", {})},
                  timeout=kwargs.pop("timeout", 20), follow_redirects=True, **kwargs)
    r.raise_for_status()
    return r


@retry()
def http_post(url: str, **kwargs) -> httpx.Response:
    r = httpx.post(url, headers={**HTTP_HEADERS, **kwargs.pop("headers", {})},
                   timeout=kwargs.pop("timeout", 30), **kwargs)
    r.raise_for_status()
    return r


def safe_get(url: str, max_redirects: int = 5, **kwargs) -> httpx.Response:
    """GET a URL that came from scraped data: every hop (redirects included) must be a public http(s)
    address, so a page can't make us read localhost, the LAN or a cloud metadata service (SSRF).
    Raises common.urls.UnsafeURL when refused, httpx errors like http_get otherwise."""
    from urllib.parse import urljoin

    from common.urls import require_public_url
    headers = {**HTTP_HEADERS, **kwargs.pop("headers", {})}
    timeout = kwargs.pop("timeout", 20)
    for _ in range(max_redirects + 1):
        require_public_url(url)
        r = httpx.get(url, headers=headers, timeout=timeout, follow_redirects=False, **kwargs)
        if not r.is_redirect:
            r.raise_for_status()
            return r
        url = urljoin(str(r.url), r.headers.get("location", ""))
    raise httpx.TooManyRedirects("too many redirects", request=r.request)


def redirects_stay_public(url: str, max_redirects: int = 5, **kwargs) -> bool:
    """Walk a redirect chain without downloading bodies: True if every hop is a public http(s) address
    and it ends within max_redirects. For callers that can't check hops themselves (a headless browser)."""
    from urllib.parse import urljoin

    from common.urls import is_public_url
    headers = {**HTTP_HEADERS, **kwargs.pop("headers", {})}
    for _ in range(max_redirects + 1):
        if not is_public_url(url):
            return False
        try:
            with httpx.stream("GET", url, headers=headers, timeout=kwargs.get("timeout", 15),
                              follow_redirects=False) as r:
                if not r.is_redirect:
                    return True
                url = urljoin(str(r.url), r.headers.get("location", ""))
        except httpx.HTTPError:
            return True          # unreachable: nothing more to follow (the browser will fail the same way)
    return False
