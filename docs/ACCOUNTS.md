# Accounts and keys to create

All free. Nothing here needs a payment card, except possibly the search API (item 6). I'll
ask you before we pick one. Never paste keys into chat or commit them: they go into
GitHub → Settings → Secrets and variables → Actions, and into a local `.env` file (git-ignored).

| # | Service | What to do | Secret name(s) | Needed in phase |
|---|---------|-----------|----------------|-----------------|
| 1 | **GitHub** | Create a **public** repo `restaurant-offers-radar` (public = free Actions minutes) | — | 2 |
| 2 | **Supabase** | New project, region **Frankfurt (eu-central-1)** or the closest one to Saudi Arabia offered. Project Settings → API: copy the URL, `anon` key and `service_role` key | `SUPABASE_URL`, `SUPABASE_SERVICE_KEY` (Actions), `SUPABASE_ANON_KEY` (dashboard; safe to be public) | 2 |
| 3 | **Google AI Studio** (Gemini) | aistudio.google.com → Get API key | `GEMINI_API_KEY` | 2 |
| 4 | **Telegram bot** | Talk to @BotFather → `/newbot` → token. Then send your bot any message and I'll read your chat ID from it | `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | 2 (alerts), 5 (manual input) |
| 5 | **Telegram user API** (Telethon) | Use a **secondary phone number**. my.telegram.org → API development tools → `api_id`, `api_hash`. I'll give you a small script to generate the session string on your PC | `TG_API_ID`, `TG_API_HASH`, `TG_SESSION` | 2 |
| 6 | **Search API** (replaces Google CSE, which shuts down on 1 Jan 2027) | Wait. I'll check Brave Search API and Tavily free terms with you first | `SEARCH_API_KEY` | 2 |
| 7 | **Google Alerts** | google.com/alerts → create alerts for the keywords → "Deliver to: RSS feed" → send me the feed URLs (they go into `watch_lists`, not the repo) | — | 2 |
| 8 | **Netlify** | Sign up with GitHub. I'll connect the repo's `web/` folder | — | 3 |
| 9 | **Apify** | Free plan sign-up → Settings → Integrations → API token. Don't add a card, so it can never charge | `APIFY_TOKEN` | 4 |
| 10 | **GitHub fine-grained token** | Repo-only, "Actions: read & write". Lets the bot trigger an immediate processing run | `GH_DISPATCH_TOKEN` (Supabase Edge Function secret) | 5 |
| 11 | **Instagram Graph** (optional) | Instagram Business/Creator account → linked Facebook Page → Meta developer app → long-lived token + IG user ID. Hashtag search may need Meta App Review | `IG_TOKEN`, `IG_USER_ID` | 4 (optional) |

## Lists to send me (they go into Supabase, never into the public repo)

- Telegram channels to watch (usernames or links)
- Snapchat restaurant usernames
- Any extra keywords or hashtags beyond the defaults below

## Default keywords I'll seed

Arabic: عروض مطاعم الرياض · عروض مطاعم تبوك · خصم مطعم الرياض · خصم مطعم تبوك · افتتاح مطعم الرياض ·
افتتاح مطعم تبوك · عرض 1+1 · وجبة بـ · عرض اليوم مطعم · كوبون مطعم

English: restaurant offer Riyadh · restaurant offer Tabuk · restaurant discount Riyadh · grand opening Riyadh restaurant

Hashtags (Instagram limit: 30 per 7 days): #عروض_الرياض #عروض_مطاعم #مطاعم_الرياض #مطاعم_تبوك #عروض_تبوك #افتتاح_مطعم
