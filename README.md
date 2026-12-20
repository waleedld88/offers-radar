# Restaurant Offers Radar (Riyadh + Tabuk)

Collects restaurant offers from news, search, Telegram (and later Apify, Snapchat, manual forwards),
reads each post with Gemini, merges duplicates across platforms, and alerts you on Telegram when
a new offer fits your budget. Design: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
Accounts to create: [docs/ACCOUNTS.md](docs/ACCOUNTS.md).

## Setup (once)

1. Create the Supabase project, open **SQL Editor**, paste `supabase/schema.sql`, run it.
   Then run `supabase/grants.sql` the same way (newer projects don't grant table access automatically).
   Then run each file in `supabase/migrations/` once, in order (002, 003, 004…). They're safe to re-run.
4. Restaurant list (for picking favorites, and branch locations for "near me"):
   `python scripts/seed_restaurants.py`, then `python scripts/import_osm.py riyadh` (and `tabuk`).
2. Copy `.env.example` to `.env` and fill in the keys you have.
3. Install and seed:
   ```powershell
   python -m venv .venv; .venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   python scripts/seed.py
   ```
4. Telegram user account (secondary number): `python scripts/make_telethon_session.py`, then put
   the printed string into `TG_SESSION`.

## Run locally

```powershell
python -m pipeline.run collect rss
python -m pipeline.run collect search
python -m pipeline.run collect telegram
python -m pipeline.run process
pytest
```

## Run on GitHub (every 15 minutes)

Push to a **public** repo. In Settings → Secrets and variables → Actions add the secrets named in
`.github/workflows/fast.yml`. Variables (not secret): `SEARCH_PROVIDER` (`brave` or `tavily`),
`GEMINI_MODEL` (optional), `DASHBOARD_URL` (after phase 3).

## Add keywords, channels, Snap usernames, Google Alerts feeds

These live in Supabase (`watch_lists` table), not in the repo, so they stay private:

```powershell
python scripts/seed.py --add keyword "عروض مطاعم الرياض"
python scripts/seed.py --add telegram_channel @channel_name
python scripts/seed.py --add snap_username restaurant_name
python scripts/seed.py --add alert_feed "https://www.google.com/alerts/feeds/..."
```

Search queries for the search API go in the `search_queries` table. New food words for the
dashboard filter go in `food_terms` (`term`, `tag`). Set `active = false` to pause a row without deleting it.

## Favorite restaurants

Any new offer from a favorite is alerted, even above your budget or with an unclear price.
The restaurant doesn't need an offer yet. Give Arabic and English names if you know both.

```powershell
python scripts/favorites.py add "البيك" "Albaik"
python scripts/favorites.py list
python scripts/favorites.py remove "البيك"
```

## Notifications

Alerts go to the dashboard: the 🔔 list (table `notifications`) and phone/browser push for every device
that allowed notifications on the dashboard (table `push_subscriptions`). On iPhone, push works after
"Add to Home Screen". Push keys: `python scripts/make_vapid_keys.py` (once; new keys mean every phone
must allow notifications again). Telegram is optional: alerts also go there only if
`TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` are set.

## Before you order: is there a cheaper way?

```powershell
python -m pipeline.compare "البيك" 45                 # restaurant + order total
python -m pipeline.compare --food pizza 60            # no restaurant chosen yet
```

It shows offers that make the same order cheaper (code, app, card) and cheaper alternatives for the
same food. The bot (phase 5) answers the same question from "البيك 45" or a cart screenshot.

## Change your budget and alert settings

Supabase → Table editor → `settings`. The dashboard (phase 3) and the bot (phase 5) will change these too.

| key | example | meaning |
|-----|---------|---------|
| `budget` | `20` | what you pay after the discount |
| `alert_mode` | `"smart"` / `"all"` | smart: instant only for favorites, saved alerts, big deals; the rest in the daily digest |
| `digest_hour` | `12` | daily top-5 message time (Riyadh) |
| `quiet_hours` | `[0, 8]` | no instant alerts in this window |
| `big_deal_percent` | `40` | "big deal" threshold |
| `my_cards` | `["alrajhi","stc_bank"]` | hide card offers you can't use; `[]` = show all |
| `home_location` | `{"lat":24.82,"lon":46.64}` | for "near me" |
| `max_distance_km` | `10` | hide offers whose nearest branch is farther |

Saved alerts ("pizza ≤ 25"): add rows to `saved_alerts` (`label`, `query`, `max_pay`, optional `city`).
Friends' group: add the bot to a Telegram group and set `SHARE_CHAT_ID`.
Season dates: `pipeline/seasons.py` (Hijri dates are approximate, update yearly).

## Rotate a key

1. Create the new key at the provider (Supabase → API settings, AI Studio, BotFather `/revoke`, …).
2. Replace the GitHub secret and your local `.env`.
3. Revoke the old key. For `TG_SESSION`: Telegram → Settings → Devices → end that session, then
   run `make_telethon_session.py` again.

## When something breaks

- `collector_runs` shows each run with its error (the dashboard status panel will show it too).
- Items that failed in the AI step stay in `raw_items` with `status = 'error'` and retry up to 5 times.
  To retry all of them now: `update raw_items set status='pending', attempts=0 where status='error';`
- Rejected items are kept with a `reject_reason`, so a wrong rejection can be checked and re-run the same way.

## Dashboard (phase 3)

`dashboard/` is a static page (no build tools) you can install on your phone: offers within budget, the food
filter, city switch, "near me", favorites ⭐, the 🔔 list, phone notifications, settings, and tool status.
Style draws on @gadaou.ai (calm cream UI, black buttons, big prices, orange accent) and @uiux.elsaey
(lime highlights, heavy Arabic headings).

```powershell
python scripts/build_dashboard.py      # writes dashboard/config.js (public keys only) and the app icons
```

Preview: run `python -m http.server 8765 --directory dashboard` and open http://localhost:8765.
Browsing needs no login; saving favorites and settings needs the owner's email login (magic link).
