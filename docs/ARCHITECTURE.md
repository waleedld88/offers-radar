# Restaurant Offers Radar: Architecture (Phase 1)

Watches every reachable source for restaurant offers in **Riyadh and Tabuk**, extracts the
discounted price with Gemini, merges duplicates across platforms, and shows them on an Arabic
RTL dashboard filtered by your budget. All free, except the Apify free plan ($5/month credit).

---

## 1. Changes from the original brief (please approve)

| # | Brief said | Problem found | Proposal |
|---|-----------|---------------|----------|
| 1 | Google Programmable Search (CSE) JSON API for `site:instagram.com …` | Google closed the API to new customers and **shuts it down on 1 Jan 2027**, 11 days from now. A new key can't be created, and new engines can't search the whole web. | Replace with a free search API behind the same "search collector" interface: **Brave Search API** or **Tavily** (both have a small monthly free allowance). I'll check their current free terms with you before signing up, because some ask for a card on file. If neither works, we drop this source and rely on Apify + RSS. |
| 2 | GitHub Actions every 15 min | A private repo gets ~2,000 free minutes/month. 96 runs/day × several jobs uses ~3,000–6,000 min, so it would hit the limit or start billing. | **Public repo** (Actions minutes are free for public repos). Secrets stay in GitHub Secrets. Your private lists (Telegram channels, Snap usernames, keywords) live in Supabase, not in the repo. Alternative: keep it private and run every 30–45 min. |
| 3 | Telegram bot polled by the cron | Manual input would wait up to 15 min, and polling from Actions is clumsy. | Bot uses a **webhook to a Supabase Edge Function** (free). Forwards are saved instantly, and the function triggers an immediate processing run. |
| 4 | Netlify static site | Fine. Writes from the dashboard (split duplicate, save budget) need protection. | Keep Netlify (Cloudflare Pages is an equal alternative). **Supabase Auth magic-link login** for you; Row Level Security allows public read-only access to offers and writes only for logged-in owners. |

Other limits to know about:

- **Instagram Graph hashtag search** needs a Business/Creator account linked to a Facebook Page, plus a Meta app. Hashtag search may require Meta App Review; we'll see during setup. It stays optional.
- **Telethon on a user account**: `SearchGlobalRequest` triggers `FloodWait` limits, and Telegram can restrict accounts that act like bots. Use a **secondary phone number**, not your main account.
- **Snapchat public pages**: Snap's terms don't allow scraping. We keep it small (your list only, a few requests per run, no Snap Map). It's yours to accept; it is built so it can be turned off with one setting.
- **Gemini free tier**: rate limits are per minute and per day and Google changes them often. Free-tier inputs may be used by Google to improve its models. That's fine for public posts, but your forwarded screenshots go there too.
- **GitHub cron** can run a few minutes late under load, and scheduled workflows in a public repo are disabled after 60 days without commits. A small monthly keep-alive commit handles that.
- **Supabase free** pauses a project after 7 days with no activity. The 15-min cron keeps it active.

---

## 2. System diagram

```
                         ┌───────────────────── GitHub Actions (public repo) ─────────────────────┐
                         │                                                                        │
  every 15 min  ──────▶  │  fast.yml (matrix, each job independent, continue-on-error)            │
                         │   ├─ collect_rss        Google News RSS + Google Alerts RSS             │
                         │   ├─ collect_search     Brave/Tavily (rotating quota-aware queries)    │
                         │   ├─ collect_telegram   Telethon: global search + watched channels     │
                         │   ├─ collect_instagram  Graph API hashtags (optional)                  │
                         │   └─ collect_snapchat   public profile pages (hourly, not every run)   │
                         │                ▼ all write to raw_items (status = pending)             │
                         │  process job: AI extract → normalize → dedupe → offers → alerts        │
                         │                                                                        │
  06:00 & 18:00 ──────▶  │  apify.yml: TikTok / Instagram / X actors, maxItems≈10, credit guard   │
  monthly       ──────▶  │  keepalive.yml                                                          │
                         └────────────────────────────────┬───────────────────────────────────────┘
                                                          │
  Telegram user ──forward/screenshot/link──▶  Supabase Edge Function (bot webhook)
                                               ├─ saves raw_item (platform = manual)
                                               ├─ /budget 25, /status commands
                                               └─ triggers workflow_dispatch → process now
                                                          │
                                                          ▼
                              ┌──────────── Supabase (Postgres) ────────────┐
                              │ raw_items · offers · offer_sources ·        │
                              │ restaurants · collector_runs · settings ·   │
                              │ watch_lists · search_queries · api_usage    │
                              └───────────────┬─────────────────────────────┘
                                              │ anon key, read-only via RLS
                                              ▼
                         Netlify static dashboard (Arabic, RTL, mobile-first)
                         budget filter · unclear-price section · status panel
                                              │
                         Telegram Bot API ◀── process job sends one alert per new offer ≤ budget
```

---

## 3. Repository layout

```
restaurant-offers-radar/
├─ collectors/            one file per source, each exposes collect() -> list[RawItem]
│  ├─ rss.py  search.py  telegram_mtproto.py  instagram_graph.py
│  ├─ apify_runner.py  snapchat_profiles.py
├─ pipeline/
│  ├─ extract.py          Gemini text + vision (+ optional video frame/audio)
│  ├─ normalize.py        restaurant names, Arabic digits, prices, cities, URLs
│  ├─ dedupe.py           URL key → fingerprint → Gemini "same offer?" check
│  ├─ alerts.py           Telegram send, once per offer
│  └─ run.py              entrypoint: python -m pipeline.run --collector rss
├─ common/                db client, retry/backoff, quota guard, logging to collector_runs
├─ supabase/
│  ├─ schema.sql          tables, indexes, RLS, views
│  └─ functions/telegram-bot/   Edge Function (TypeScript/Deno)
├─ web/                   static dashboard (plain HTML + JS + supabase-js, no build step)
├─ .github/workflows/     fast.yml  apify.yml  keepalive.yml
├─ .env.example
└─ README.md
```

The dashboard has no build step on purpose: nothing to break, and it deploys by dragging the folder or linking the repo.

---

## 4. Data flow for one item

1. **Collect.** The collector fetches posts and builds a `RawItem` with `platform`, `external_key`
   (normalized URL or platform ID), text, media URLs and post date. It inserts with
   `ON CONFLICT (platform, external_key) DO NOTHING`, so a post already seen is skipped at no cost.
2. **Cheap pre-filter (no AI).** A keyword/regex check for food or offer words plus a price
   or discount pattern. Items that clearly aren't relevant are marked `rejected` with
   `reject_reason = 'prefilter'`, never deleted. This saves most of the Gemini quota.
3. **Extract.** Gemini returns strict JSON (response schema) with restaurant, city, offer text, prices,
   type, dates, `confidence` and `price_clear`. For discounts on the order total it also extracts
   `discount_percent`, `discount_amount`, `max_discount` (cap), `min_order`, `promo_code` and
   `channel` (in-store, Jahez, HungerStation, Keeta, Mrsool…). See §4a. Images go to vision. For a video with no price in
   the caption: one or two frames (ffmpeg), plus optional audio transcription (off by default).
   City not Riyadh or Tabuk → `rejected` (`other_city`). Not an offer → `rejected` (`not_offer`).
4. **Normalize.** Map the restaurant name to `restaurants` through `aliases` ("البيك" = "Albaik" =
   "@albaik"). New names get a fuzzy match first, then Gemini if needed, and a new row if nothing
   matches.
5. **De-duplicate.**
   - fingerprint = `restaurant_id | city | offer_type | (price_after, or discount % / amount) | min_order`
   - exact fingerprint match on an active offer from the last 14 days → attach as another source
   - no exact match, but the same restaurant has offers in the last 14 days → ask Gemini
     "same / different / unsure" → *same*: merge; *unsure*: merge and set
     `possible_duplicate = true` (badge "ممكن مكرر"); *different*: new offer
   - Sources are never deleted. "Split" on the dashboard moves an `offer_sources` row to a new offer.
6. **Alert.** If the offer is new, `alerted_at IS NULL`, and it either fits the budget (same rule as
   the dashboard, §4a) **or comes from a favorite restaurant** (any price, even unclear): send to
   Telegram, then set `alerted_at`. The update is guarded, so two runs at once can't alert twice.
7. **Failure.** Any error sets `raw_items.status = 'error'` with the message. Each process run
   picks up `pending` items plus `error` items with fewer than 5 attempts (backoff).

---

## 4a. Budget = what you pay after the discount

Most offers aren't a fixed meal price. They're a discount on the order: "50% off", "30 SAR off orders over
80", "50% up to 40 SAR". The budget is compared with **what you pay**, and the card shows how big an
order that budget buys. The SQL functions `offer_min_pay`, `offer_max_order` and
`offers_within_budget` in `schema.sql` do this math in one place, for the dashboard and the alerts.

| Offer | Least you pay to use it | Budget 50 buys an order of | You save |
|-------|------------------------|----------------------------|----------|
| Meal for 15 (was 25) | 15 | the 25 meal | 10 |
| 50% off, no cap, no minimum | any order | **100** | 50 |
| 50% off, cap 20 SAR | any order | 70 (50 + 20) | 20 |
| 50% off, cap 20, minimum order 60 | 40 | 70 | 20 |
| 30 SAR off, minimum order 100 | 70 → **doesn't fit** a budget of 50 | — | — |

- **Fits** = the least you pay ≤ budget, and the largest order you can afford ≥ the minimum order.
- Default sort: **biggest saving first**, then the least you pay. Toggle: cheapest first.
- Card line: "بـ 50 ريال تقدر تطلب بقيمة 100 ريال" (with 50 SAR you can order 100 SAR of food), plus the code and app if any.
- If the percent, cap or minimum order can't be read, the offer goes to "السعر غير واضح" (unclear price), never dropped.

---

## 4b. Food filter

- During extraction Gemini also returns `items` (dishes, in Arabic and English) and `food_tags`
  (canonical tags such as `pizza`, `burger`, `shawarma`), chosen from the `food_terms` table.
- A trigger builds `offers.search_text`: restaurant name and aliases, description, dishes, tags and their
  synonyms, normalized (أ/إ/آ→ا, ة→ه, ى→ي, no diacritics, lowercase).
- `offer_matches()` matches typed text by substring, by trigram similarity (so "ppizza" and "بيتزه"
  still match), or through `food_terms` synonyms ("بيتزا" → `pizza`).
- `offers_within_budget(budget, query)` applies the budget and the filter together. `unclear_offers(query)`
  applies the same filter to the unclear-price section.
- New food words are added as rows in `food_terms`, with no code change.

---

## 4b-2. Notifications (migration 005)

Alerts are delivered by `pipeline/notify.py`: a row in `notifications` (the dashboard's 🔔 list, always),
Web Push to every row in `push_subscriptions` (VAPID keys; free, no third-party service), and Telegram only
if configured. The dashboard (phase 3) is a PWA with a service worker that shows the push and registers
the device. Telegram is still a *source* of offers (channels via Telethon), not a delivery channel.

## 4c. Extra features (migration 004)

| # | Feature | Built now (backend) | Screen / button comes in |
|---|---------|--------------------|--------------------------|
| 1 | Bank/wallet offers | Gemini extracts `payment_method`; `my_cards` setting filters them out if you don't have that card | Phase 3: pick your cards |
| 2 | Near me | `restaurant_branches` from OpenStreetMap; `offers_within_budget(…, lat, lon, max_km)` returns `distance_km` | Phase 3: pick your neighborhood |
| 3 | Daily digest | Top 5 within budget at `digest_hour`; `alert_mode` smart/all; `quiet_hours` | Phase 3/5: change times |
| 4 | Ending tomorrow | In the digest: favorites' offers with `ends_on` = tomorrow | — |
| 5 | Best price / repeats | Alert notes: "🔥 أقوى عرض شفناه", "🔁 يتكرر" from 180 days of history | — |
| 6 | Seasons | `pipeline/seasons.py` adds keywords 5 days before each season | Edit dates yearly |
| 7 | Saved alerts | `saved_alerts` (query + max pay + city) trigger instant alerts | Phase 3/5: create them |
| 8 | Savings tracker | `offer_uses` table | Phase 3: "استخدمته" button + monthly total |
| 9 | Working / ended + friends | `offer_feedback` (2 net "ended" votes hide the offer); `SHARE_CHAT_ID` posts alerts to a group | Phase 5: bot buttons |
| 10 | Birthday rewards | Gemini extracts `birthday_reward`; search keywords added | Phase 3: birthday list |

---

## 5. Free-limit guards

| Resource | Guard |
|----------|-------|
| Search API | `search_queries` table with a rotation pointer; daily budget counted in `api_usage`; stops at about 90% of the quota |
| Apify | Before each run, read monthly usage from the Apify API; skip actors if `used ≥ $4.50`; log the cost of each run in `api_usage` |
| Gemini | Token-bucket limiter per model (requests/min); on HTTP 429, back off and leave items `pending` for the next run |
| Telegram MTProto | Respect `FloodWaitError.seconds`; global search limited to N keywords per run, rotating |
| Snapchat | Hourly at most, ~1 s delay between profiles; if the page's data shape changes, log `layout_changed` and continue |
| GitHub Actions | Public repo; `concurrency` group so runs never overlap; `timeout-minutes: 10` |

Every collector runs inside `with collector_run("rss"):`, which writes start, end, counts and the error to
`collector_runs`. The status panel reads that table.

---

## 6. Dashboard (Phase 3 preview)

- Budget field (default 20, saved to `settings` and local storage) → offers you can use paying ≤ budget (§4a), biggest saving first.
- **Food filter**: a text box above the list ("بيتزا", "pizza", "ppizza", "البيك") plus tap buttons
  for common foods (🍕 بيتزا · 🍔 برجر · 🌯 شاورما · 🍗 بروستد · ☕ قهوة · 🍚 مندي/كبسة · 🍰 حلا…).
  It narrows the same list and combines with the budget and other filters: "pizza + 20 SAR + Riyadh".
  It matches Arabic or English, close typos, restaurant names and dishes (see §4b).
- **Favorites**: ⭐ button on each card (stars the restaurant), a "مطاعمي المفضلة" filter, and a field
  to add a restaurant by name before it has any offer. Favorites' offers show even above the budget.
- Filters: city, platform, offer type, "جديد اليوم" (new today). Expired offers hidden (toggle to show them).
- Section "السعر غير واضح" (unclear price): discount terms or price can't be read, 1+1 with no item price, unreadable image. Always shown.
- Card: restaurant · offer · ~~old~~ → **new**, or "بـ X تطلب بقيمة Y" · min order · code/app · end date · source icons with links · thumbnail ·
  "ممكن مكرر" badge + split button (login needed).
- Status panel: last run and error for each collector, Apify credit used this month, Gemini/search usage today.

---

## 7. Phases

1. **This document + schema + accounts list** ← you are here
2. Collectors: RSS, search, Telegram → extraction, normalization, dedupe → Supabase
3. Dashboard
4. Apify (TikTok, Instagram, X) + credit tracking
5. Snapchat watcher + Telegram bot (alerts, manual input)
6. End-to-end test with real data, deploy
