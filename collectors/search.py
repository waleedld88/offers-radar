"""Web search for social posts (site:instagram.com …) through a free search API.

Replaces Google CSE, which shuts down on 1 Jan 2027. Provider is chosen with SEARCH_PROVIDER
('brave' or 'tavily'); with no provider or key this collector does nothing.
Queries rotate (least recently run first) so the daily cap covers all of them over time.
"""
from datetime import datetime, timezone

from common import config, db
from common.models import RawItem
from common.retry import http_get, http_post
from common.runs import RunStats

RUNS_PER_DAY = 96  # every 15 minutes


def platform_for(url: str) -> str:
    for host, platform in (("instagram.com", "instagram"), ("tiktok.com", "tiktok"),
                           ("x.com", "x"), ("twitter.com", "x"), ("snapchat.com", "snapchat"),
                           ("t.me", "telegram")):
        if host in url:
            return platform
    return "web_search"


def brave(query: str) -> list[dict]:
    r = http_get("https://api.search.brave.com/res/v1/web/search",
                 params={"q": query, "country": "SA", "count": 10, "freshness": "pm"},
                 headers={"X-Subscription-Token": config.SEARCH_API_KEY, "Accept": "application/json"})
    return [{"url": x["url"], "title": x.get("title", ""), "text": x.get("description", "")}
            for x in r.json().get("web", {}).get("results", [])]


def tavily(query: str) -> list[dict]:
    r = http_post("https://api.tavily.com/search",
                  headers={"Authorization": f"Bearer {config.SEARCH_API_KEY}"},
                  json={"query": query, "max_results": 10, "time_range": "month"})
    return [{"url": x["url"], "title": x.get("title", ""), "text": x.get("content", "")}
            for x in r.json().get("results", [])]


PROVIDERS = {"brave": brave, "tavily": tavily}


def collect(stats: RunStats) -> list[RawItem]:
    search = PROVIDERS.get(config.SEARCH_PROVIDER)
    if not search or not config.SEARCH_API_KEY:
        stats.notes.append("search provider not configured, skipped")
        return []
    used = db.usage_today(config.SEARCH_PROVIDER)
    left = int(config.SEARCH_DAILY_CAP - used)
    if left <= 0:
        return []
    per_run = max(1, -(-config.SEARCH_DAILY_CAP // RUNS_PER_DAY))  # ceil
    rows = (db.client().table("search_queries").select("id,query").eq("active", True)
            .order("last_run_at", desc=False, nullsfirst=True).limit(min(per_run, left)).execute().data)
    items = []
    for row in rows:
        results = search(row["query"])
        db.bump_usage(config.SEARCH_PROVIDER)
        db.client().table("search_queries").update(
            {"last_run_at": datetime.now(timezone.utc).isoformat()}).eq("id", row["id"]).execute()
        for res in results:
            items.append(RawItem(platform=platform_for(res["url"]), collector="search", url=res["url"],
                                 text=f"{res['title']}\n{res['text']}", payload={"query": row["query"]}))
    return items
