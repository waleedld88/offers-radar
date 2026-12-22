"""Settings from environment variables (GitHub Secrets in Actions, .env locally)."""
import os

import truststore
from dotenv import load_dotenv

from common.urls import clean_site

# Use the operating system's certificate store (works behind antivirus/proxy HTTPS inspection on Windows).
truststore.inject_into_ssl()
load_dotenv()


def env(name: str, default: str | None = None) -> str | None:
    value = os.getenv(name, default)
    return value if value not in ("", None) else default


def require(name: str) -> str:
    value = env(name)
    if not value:
        raise RuntimeError(f"Missing environment variable {name} (see .env.example)")
    return value


SUPABASE_URL = env("SUPABASE_URL")
SUPABASE_SERVICE_KEY = env("SUPABASE_SERVICE_KEY")

GEMINI_API_KEY = env("GEMINI_API_KEY")
# Model names change often; check the free ones at https://ai.google.dev/gemini-api/docs/models
# Tried in order: a model that is busy (503) or out of free quota (429) hands over to the next, and each
# model has its own free daily quota. Lite first: same results on our posts (tested 2026-12-21), more room.
GEMINI_MODELS = [m.strip() for m in env("GEMINI_MODELS", "gemini-3.5-flash-lite,gemini-3.1-flash-lite,gemini-2.5-flash").split(",") if m.strip()]
if env("GEMINI_MODEL") and env("GEMINI_MODEL") not in GEMINI_MODELS:   # old single-model setting: last resort
    GEMINI_MODELS.append(env("GEMINI_MODEL"))
GEMINI_MODEL = GEMINI_MODELS[0]
GEMINI_RPM = int(env("GEMINI_RPM", "12"))          # stay under the free per-minute limit
GEMINI_MAX_PER_RUN = int(env("GEMINI_MAX_PER_RUN", "100"))

SEARCH_PROVIDER = env("SEARCH_PROVIDER", "")         # 'brave' | 'tavily' | '' (off)
SEARCH_API_KEY = env("SEARCH_API_KEY")
SEARCH_DAILY_CAP = int(env("SEARCH_DAILY_CAP", "30"))
# A "pull now" focus from the dashboard (scripts/serve.py): queries separated by "|"
FOCUS = [q.strip() for q in env("RADAR_FOCUS", "").split("|") if q.strip()][:12]
# What that pull is about, in your own words («ايفون 17», «سينما»), its city and when it started
SUBJECT = (env("RADAR_SUBJECT", "") or "").strip()[:40]
SUBJECT_CITY = {"riyadh": "الرياض", "tabuk": "تبوك"}.get(env("RADAR_CITY", "") or "", "")
PULL_STARTED = env("RADAR_STARTED", "") or ""
# ...and restaurant websites to read in that pull (the nearby ones), separated by "|"
FOCUS_SITES = [u for u in map(clean_site, env("RADAR_SITES", "").split("|")) if u][:8]
LOOKBACK_DAYS = int(env("LOOKBACK_DAYS", "30"))   # how old a post may be; ended offers are dropped later
CHAIN_RUNS_PER_DAY = int(env("CHAIN_RUNS_PER_DAY", "3"))
APIFY_TOKEN = env("APIFY_TOKEN")
APIFY_MONTHLY_CAP_USD = float(env("APIFY_MONTHLY_CAP_USD", "4.5"))   # free plan gives $5/month
APIFY_RUNS_PER_DAY = int(env("APIFY_RUNS_PER_DAY", "2"))

TELEGRAM_BOT_TOKEN = env("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = env("TELEGRAM_CHAT_ID")
SHARE_CHAT_ID = env("SHARE_CHAT_ID")           # optional: friends' Telegram group/channel gets the alerts too
TG_API_ID = env("TG_API_ID")
TG_API_HASH = env("TG_API_HASH")
TG_SESSION = env("TG_SESSION")
TG_GLOBAL_KEYWORDS_PER_RUN = int(env("TG_GLOBAL_KEYWORDS_PER_RUN", "4"))

DASHBOARD_URL = env("DASHBOARD_URL", "")

# Web Push (phone/browser notifications from the dashboard). Generate with scripts/make_vapid_keys.py.
VAPID_PRIVATE_KEY = env("VAPID_PRIVATE_KEY")
VAPID_PUBLIC_KEY = env("VAPID_PUBLIC_KEY")         # goes into the dashboard too (it's public)
VAPID_SUBJECT = env("VAPID_SUBJECT") or (DASHBOARD_URL or None)   # an https URL or mailto: the push services can reach
