"""Offline tests for the security fixes: env injection, SSRF guard, push endpoints (no network)."""
import socket
import sys
import types

import httpx
import pytest

from common import urls
from common.retry import safe_get
from tests.test_pipeline import _load_script


@pytest.fixture
def fake_dns(monkeypatch):
    """Resolve hostnames from a table instead of the network."""
    table = {"public.example": ["93.184.216.34"], "v6.example": ["2606:2800:220:1::1"],
             "inside.example": ["10.0.0.5"], "meta.example": ["169.254.169.254"],
             "mixed.example": ["93.184.216.34", "127.0.0.1"], "mapped.example": ["::ffff:127.0.0.1"],
             "ula.example": ["fd00:ec2::254"], "cgnat.example": ["100.100.100.200"]}

    def getaddrinfo(host, port, *a, **k):
        if host in table:
            ips = table[host]
        else:
            try:
                ips = [str(__import__("ipaddress").ip_address(host.strip("[]")))]
            except ValueError:
                raise socket.gaierror("no such host") from None
        return [(socket.AF_INET6 if ":" in ip else socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port))
                for ip in ips]

    urls._host_is_public.cache_clear()
    monkeypatch.setattr(urls.socket, "getaddrinfo", getaddrinfo)
    yield
    urls._host_is_public.cache_clear()


# ───────────────────────── restaurant websites (OSM → DB → GITHUB_ENV) ─────────────────────────
def test_clean_site_strips_controls_and_rejects_junk():
    assert urls.clean_site("https://kudu.com.sa/ar") == "https://kudu.com.sa/ar"
    assert urls.clean_site("  https://a.com/x\n") == "https://a.com/x"
    # a newline inside is removed; what's left must still be a plain web address
    assert urls.clean_site("https://a.com\nRADAR_FOCUS=evil") is None
    assert urls.clean_site("https://a.com/\nx") == "https://a.com/x"
    for bad in ("javascript:alert(1)", "ftp://a.com", "https://", "a.com", "https://a.com|https://b.com",
                "https://user:pw@a.com", "https://a.com:99999/", "https://exa mple.com", "file:///etc/passwd", None):
        assert urls.clean_site(bad) is None, bad
    assert urls.clean_site("https://مطعم.السعودية/") == "https://مطعم.السعودية/"   # IDN host is fine


def test_website_of_drops_injected_values():
    imp = _load_script("import_osm")
    assert imp.website_of({"website": "https://a.com\nGITHUB_TOKEN=x"}) is None
    assert imp.website_of({"website": "https://a.com\nGITHUB_TOKEN=x", "url": "https://b.com"}) == "https://b.com"
    assert imp.website_of({"contact:website": "https://herfy.com\r\n"}) == "https://herfy.com"
    assert imp.website_of({"website": "www.a.com"}) is None


def test_github_env_uses_random_heredoc(tmp_path, monkeypatch):
    from pipeline import pull
    line = pull.env_line("RADAR_SITES", "https://a.com\nGITHUB_PATH=/tmp")
    name, rest = line.split("<<", 1)
    delim, body = rest.split("\n", 1)
    assert name == "RADAR_SITES" and delim.startswith("EOF_") and len(delim) > 20
    assert body == f"https://a.com GITHUB_PATH=/tmp\n{delim}\n"
    assert pull.env_line("X", "") != pull.env_line("X", "")             # a fresh delimiter every time

    out = tmp_path / "github_env"
    monkeypatch.setenv("GITHUB_ENV", str(out))
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setattr(pull, "read_choice", lambda arg: {})
    monkeypatch.setattr(pull, "prepare", lambda c, s: (["عروض بيتزا"], ["https://a.com\nEVIL=1"], []))
    monkeypatch.setattr(sys, "argv", ["pull", "prepare", "{}"])
    pull.main()
    text = out.read_text(encoding="utf-8")
    assert "\nEVIL=1" not in text and not any(ln.startswith("EVIL") for ln in text.splitlines())
    # parse it like the runner does: only our own names come out
    names, lines = [], iter(text.splitlines())
    for ln in lines:
        n, d = ln.split("<<")
        names.append(n)
        while next(lines) != d:
            pass
    assert names == ["RADAR_FOCUS", "RADAR_SITES", "RADAR_FOLLOWED", "RADAR_FOOD", "RADAR_TOPIC", "RADAR_CATEGORY",
                     "RADAR_SUBJECT", "RADAR_CITY", "RADAR_STARTED"]


def test_prepare_revalidates_sites(monkeypatch):
    from pipeline import pull
    monkeypatch.setattr(pull, "follow", lambda r, s: ["https://ok.com", "https://bad.com\nX=1", "javascript:x"])
    _, sites, _ = pull.prepare({"restaurant": "هرفي"}, {})
    assert sites == ["https://ok.com"]


# ───────────────────────── SSRF guard ─────────────────────────
def test_is_public_url(fake_dns):
    assert urls.is_public_url("https://public.example/offers")
    assert urls.is_public_url("http://v6.example/")
    for bad in ("http://127.0.0.1/", "http://localhost.invalid/", "http://inside.example/", "http://meta.example/latest",
                "http://169.254.169.254/", "http://[::1]/", "http://mixed.example/", "http://mapped.example/",
                "http://ula.example/", "http://cgnat.example/", "http://0.0.0.0/", "http://224.0.0.1/",
                "http://[2002:7f00:1::]/", "file:///etc/passwd", "gopher://public.example/", "ftp://public.example/",
                "javascript:alert(1)", "", None, "http://public.example:bad/"):
        assert not urls.is_public_url(bad), bad
    with pytest.raises(urls.UnsafeURL):
        urls.require_public_url("http://10.1.2.3/")


def test_safe_get_checks_every_redirect(fake_dns, monkeypatch):
    calls = []

    def fake_get(url, **kw):
        calls.append(url)
        assert kw["follow_redirects"] is False
        req = httpx.Request("GET", url)
        if url.endswith("/start"):
            return httpx.Response(302, headers={"location": "http://meta.example/latest/meta-data"}, request=req)
        return httpx.Response(200, content=b"ok", request=req)

    monkeypatch.setattr(httpx, "get", fake_get)
    assert safe_get("https://public.example/img.jpg").content == b"ok"
    with pytest.raises(urls.UnsafeURL):
        safe_get("https://public.example/start")
    assert calls == ["https://public.example/img.jpg", "https://public.example/start"]   # metadata never fetched
    with pytest.raises(urls.UnsafeURL):
        safe_get("http://127.0.0.1:8765/api/refresh")


def test_gemini_images_skip_internal_urls(fake_dns, monkeypatch):
    pytest.importorskip("google.genai")
    from pipeline import gemini
    fetched = []

    def fake_get(url, **kw):
        fetched.append(url)
        return httpx.Response(200, content=b"\xff\xd8jpeg", headers={"content-type": "image/jpeg"},
                              request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", fake_get)
    parts = gemini._image_parts(["http://169.254.169.254/x.jpg", "http://inside.example/a.png",
                                 "https://public.example/a.jpg"])
    assert fetched == ["https://public.example/a.jpg"] and len(parts) == 1


def test_chain_sites_route_guard(fake_dns, monkeypatch):
    from collectors import chain_sites
    # what the (fake) web answers: a redirect to the metadata service, a redirect to another public page
    answers = {"https://public.example/go-meta": (302, "http://meta.example/latest"),
               "https://public.example/go-ok": (301, "/final"), "https://public.example/final": (200, None)}

    def fake_stream(method, url, **kw):
        status, loc = answers.get(url, (200, None))
        r = httpx.Response(status, headers={"location": loc} if loc else {}, request=httpx.Request(method, url))
        return __import__("contextlib").nullcontext(r)

    monkeypatch.setattr(httpx, "stream", fake_stream)

    class Route:
        def __init__(self, url):
            self.request = types.SimpleNamespace(url=url)
            self.done = None

        def abort(self, why):
            self.done = "abort"

        def continue_(self):
            self.done = "continue"

        def fetch(self, max_redirects=None):
            assert max_redirects == 0                       # the guard checks every redirect itself
            status, loc = answers.get(self.request.url, (200, None))
            return types.SimpleNamespace(status=status, headers={"location": loc} if loc else {})

        def fulfill(self, response):
            self.done = "fulfill"

    for url, want in [("https://public.example/app.js", "fulfill"), ("http://127.0.0.1:8765/", "abort"),
                      ("http://meta.example/latest", "abort"), ("data:image/png;base64,AA", "continue"),
                      ("https://public.example/go-meta", "abort"), ("https://public.example/go-ok", "fulfill")]:
        r = Route(url)
        chain_sites.guard_route(r)
        assert r.done == want, url


def test_chain_sites_skips_internal_site(fake_dns):
    from collectors import chain_sites
    from common.runs import RunStats
    stats = RunStats()

    class Ctx:
        def new_page(self):
            raise AssertionError("must not open a page")

    assert chain_sites.read_site(Ctx(), "x", "http://inside.example/", stats) is None
    assert any("not a public" in n for n in stats.notes)


# ───────────────────────── push subscriptions ─────────────────────────
def test_push_endpoint_allowlist():
    from pipeline import notify
    ok = ["https://fcm.googleapis.com/fcm/send/abc", "https://updates.push.services.mozilla.com/wpush/v2/x",
          "https://wns2-par02p.notify.windows.com/w/?token=x", "https://web.push.apple.com/QK",
          "https://api.push.apple.com/3/device/x"]
    bad = ["http://fcm.googleapis.com/fcm/send/abc", "https://evil.com/fcm.googleapis.com",
           "https://fcm.googleapis.com.evil.com/x", "https://evilpush.apple.com/x", "https://127.0.0.1/x",
           "https://fcm.googleapis.com:8443/x", "https://a@fcm.googleapis.com/x", "", None]
    assert all(notify.push_endpoint_ok(u) for u in ok)
    assert not any(notify.push_endpoint_ok(u) for u in bad)


def test_web_push_skips_unknown_and_forgets_gone(monkeypatch):
    from pipeline import notify
    subs = [{"id": 1, "endpoint": "https://evil.example/hook", "p256dh": "k", "auth": "a"},
            {"id": 2, "endpoint": "https://fcm.googleapis.com/fcm/send/ok", "p256dh": "k", "auth": "a"},
            {"id": 3, "endpoint": "https://fcm.googleapis.com/fcm/send/gone", "p256dh": "k", "auth": "a"}]
    ops, sent = [], []

    class Q:
        def __init__(self, op=None):
            self.op = op

        def select(self, *_):
            return Q("select")

        def update(self, row):
            return Q("update")

        def delete(self):
            return Q("delete")

        def eq(self, col, val):
            ops.append((self.op, val))
            return self

        def execute(self):
            return types.SimpleNamespace(data=subs if self.op == "select" else [])

    class WebPushException(Exception):
        def __init__(self, status):
            super().__init__(f"status {status}")
            self.response = types.SimpleNamespace(status_code=status)

    def webpush(info, payload, **kw):
        sent.append(info["endpoint"])
        if info["endpoint"].endswith("gone"):
            raise WebPushException(410)

    monkeypatch.setitem(sys.modules, "pywebpush", types.SimpleNamespace(WebPushException=WebPushException,
                                                                        webpush=webpush))
    monkeypatch.setattr(notify.db, "client", lambda: types.SimpleNamespace(table=lambda name: Q()))
    monkeypatch.setattr(notify.config, "VAPID_PRIVATE_KEY", "x")
    monkeypatch.setattr(notify.config, "VAPID_SUBJECT", "mailto:x@example.com")
    assert notify.web_push("t", "b", 1) == 1
    assert "https://evil.example/hook" not in sent
    assert ("delete", 3) in ops and ("update", 2) in ops and not any(v == 1 for _, v in ops)
