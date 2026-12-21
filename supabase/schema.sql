-- Restaurant Offers Radar: Supabase schema (Phase 1 draft)
-- Run in the Supabase SQL editor. Safe to re-run on an empty project.

create extension if not exists pg_trgm;      -- fuzzy restaurant-name matching

-- ───────────────────────── enums ─────────────────────────
do $$ begin
  create type platform_t   as enum ('google_news','google_alerts','web_search','instagram','tiktok',
                                    'x','telegram','snapchat','manual','other');
  create type raw_status_t as enum ('pending','processing','done','rejected','error');
  create type city_t       as enum ('riyadh','tabuk','unknown');
  -- fixed_price: "وجبة بـ 15"   percent: "خصم 50%"   amount_off: "خصم 30 ريال"
  create type offer_type_t as enum ('fixed_price','percent','amount_off','bogo','combo','opening','free_item','other');
exception when duplicate_object then null; end $$;

-- ───────────────────────── restaurants ─────────────────────────
create table if not exists restaurants (
  id            bigint generated always as identity primary key,
  name_ar       text not null,
  name_en       text,
  aliases       text[] not null default '{}',   -- lowercased, no @, no spaces: {'البيك','albaik'}
  favorite      boolean not null default false, -- any offer from a favorite is alerted, whatever the budget
  created_at    timestamptz not null default now()
);
create index if not exists restaurants_name_trgm on restaurants using gin (name_ar gin_trgm_ops);
create index if not exists restaurants_aliases   on restaurants using gin (aliases);

-- ───────────────────────── raw items (everything collected, never deleted) ─────────────────────────
create table if not exists raw_items (
  id             bigint generated always as identity primary key,
  platform       platform_t   not null,
  collector      text         not null,             -- 'rss', 'apify_tiktok', 'telegram_bot', ...
  external_key   text         not null,             -- normalized URL or platform post ID
  url            text,
  author         text,
  text           text,
  media_urls     text[] not null default '{}',
  posted_at      timestamptz,
  collected_at   timestamptz  not null default now(),
  payload        jsonb,                             -- original API response, for reprocessing
  status         raw_status_t not null default 'pending',
  reject_reason  text,                              -- prefilter | not_offer | other_city | ...
  attempts       int          not null default 0,
  claimed_at     timestamptz,
  last_error     text,
  extraction     jsonb,                             -- Gemini output, kept for audit
  processed_at   timestamptz,
  unique (platform, external_key)                   -- dedupe level 1: same post
);
create index if not exists raw_items_status on raw_items (status, attempts) where status in ('pending','error','processing');

-- ───────────────────────── offers (one card per real-world offer) ─────────────────────────
create table if not exists offers (
  id                 bigint generated always as identity primary key,
  restaurant_id      bigint references restaurants(id),
  restaurant_label   text not null,                 -- display name if restaurant is unresolved
  city               city_t not null,
  description_ar     text not null,
  items              text[] not null default '{}',  -- dishes named in the offer, Arabic + English: {'بيتزا مارغريتا','margherita pizza'}
  food_tags          text[] not null default '{}',  -- canonical English tags from food_terms: {'pizza'}
  search_text        text,                          -- normalized text for search, filled by trigger
  price_before       numeric(10,2),                 -- fixed-price item: old price
  price_after        numeric(10,2),                 -- fixed-price item: new price
  -- discount on the order total (most app/promo offers): "خصم 50% بحد أقصى 40 ريال، الحد الأدنى للطلب 60"
  discount_percent   numeric(5,2),                  -- 50
  discount_amount    numeric(10,2),                 -- 30 (fixed SAR off)
  max_discount       numeric(10,2),                 -- cap on the discount, SAR
  min_order          numeric(10,2),                 -- minimum order before discount, SAR
  promo_code         text,
  new_users_only     boolean not null default false, -- "أول طلب" / new customers only
  app_only           boolean not null default false, -- only in the restaurant's own app
  channel            text,                          -- 'in_store' | 'jahez' | 'hungerstation' | 'keeta' | 'mrsool' | 'toyou' | ...
  currency           text not null default 'SAR',
  offer_type         offer_type_t not null default 'other',
  price_clear        boolean not null default false,
  confidence         real,
  starts_on          date,
  ends_on            date,
  thumbnail_url      text,
  fingerprint        text,                          -- restaurant_id|city|offer_type|price_after or discount_percent/amount|min_order
  possible_duplicate boolean not null default false,
  first_seen_at      timestamptz not null default now(),
  last_seen_at       timestamptz not null default now(),
  alerted_at         timestamptz,                   -- set once, so one alert per offer
  hidden             boolean not null default false
);
create index if not exists offers_fingerprint on offers (fingerprint, first_seen_at desc);
create index if not exists offers_restaurant  on offers (restaurant_id, first_seen_at desc);
create index if not exists offers_search_trgm on offers using gin (search_text gin_trgm_ops);
create index if not exists offers_food_tags   on offers using gin (food_tags);

-- ───────────────────────── search helpers ─────────────────────────
-- Arabic/English normalization: lowercase, أ/إ/آ→ا, ة→ه, ى→ي, drop diacritics and tatweel.
create or replace function norm_text(t text) returns text language sql immutable as $$
  select trim(regexp_replace(
           regexp_replace(translate(lower(coalesce(t, '')), 'أإآةى', 'اااهي'),
                          '[\u064B-\u0652\u0640]', '', 'g'),
           '\s+', ' ', 'g'))
$$;

-- What people type → canonical food tag. Typos are handled by trigram similarity.
create table if not exists food_terms (
  term  text primary key,                           -- stored normalized
  tag   text not null
);
create index if not exists food_terms_trgm on food_terms using gin (term gin_trgm_ops);
insert into food_terms (term, tag) values
  ('pizza','pizza'), ('بيتزا','pizza'), ('بتزا','pizza'),
  ('burger','burger'), ('برجر','burger'), ('برقر','burger'), ('همبرجر','burger'),
  ('shawarma','shawarma'), ('شاورما','shawarma'), ('شاورمه','shawarma'),
  ('broasted','broasted'), ('بروستد','broasted'), ('fried chicken','broasted'), ('دجاج مقلي','broasted'),
  ('chicken','chicken'), ('دجاج','chicken'), ('فروج','chicken'),
  ('coffee','coffee'), ('قهوه','coffee'), ('كوفي','coffee'), ('latte','coffee'), ('لاتيه','coffee'),
  ('sushi','sushi'), ('سوشي','sushi'),
  ('pasta','pasta'), ('باستا','pasta'), ('مكرونه','pasta'),
  ('mandi','rice'), ('مندي','rice'), ('kabsa','rice'), ('كبسه','rice'), ('مضغوط','rice'), ('بخاري','rice'),
  ('sandwich','sandwich'), ('ساندويتش','sandwich'), ('سندويش','sandwich'),
  ('dessert','dessert'), ('حلا','dessert'), ('حلويات','dessert'), ('كيك','dessert'), ('دونات','dessert'),
  ('breakfast','breakfast'), ('فطور','breakfast'), ('فول','breakfast'), ('تميس','breakfast'),
  ('juice','juice'), ('عصير','juice'), ('عصيرات','juice'),
  ('grill','grill'), ('مشويات','grill'), ('مشاوي','grill'),
  ('seafood','seafood'), ('مأكولات بحريه','seafood'), ('سمك','seafood'), ('روبيان','seafood')
on conflict (term) do nothing;
update food_terms set term = norm_text(term) where term <> norm_text(term);

-- Keep offers.search_text in sync (restaurant, description, dishes, tags and their synonyms).
create or replace function offers_set_search_text() returns trigger language plpgsql as $$
begin
  new.search_text := norm_text(concat_ws(' ',
    new.restaurant_label,
    (select concat_ws(' ', r.name_ar, r.name_en, array_to_string(r.aliases, ' '))
       from restaurants r where r.id = new.restaurant_id),
    new.description_ar,
    array_to_string(new.items, ' '),
    array_to_string(new.food_tags, ' '),
    (select string_agg(term, ' ') from food_terms where tag = any(new.food_tags))));
  return new;
end $$;
drop trigger if exists offers_search_text on offers;
create trigger offers_search_text before insert or update on offers
  for each row execute function offers_set_search_text();

-- Does an offer match what the user typed? Exact words, synonyms, or close typos ("ppizza").
create or replace function offer_matches(p_search_text text, p_tags text[], p_query text)
returns boolean language sql stable as $$
  select p_query is null or norm_text(p_query) = ''
      or p_search_text like '%' || norm_text(p_query) || '%'
      or word_similarity(norm_text(p_query), p_search_text) >= 0.5
      or p_tags && array(select tag from food_terms
                          where similarity(term, norm_text(p_query)) >= 0.4)
$$;

-- ───────────────────────── offer ↔ source links (merge, never delete) ─────────────────────────
create table if not exists offer_sources (
  id           bigint generated always as identity primary key,
  offer_id     bigint not null references offers(id) on delete cascade,
  raw_item_id  bigint not null references raw_items(id),
  platform     platform_t not null,
  url          text,
  match_method text not null,                       -- 'new' | 'fingerprint' | 'ai_same' | 'ai_unsure' | 'manual_split'
  added_at     timestamptz not null default now(),
  unique (offer_id, raw_item_id)                    -- one post can hold several offers (a deals menu)
);
create index if not exists offer_sources_offer on offer_sources (offer_id);

-- ───────────────────────── config the collectors read (kept out of the public repo) ─────────────────────────
create table if not exists watch_lists (
  id        bigint generated always as identity primary key,
  kind      text not null check (kind in ('keyword','hashtag','telegram_channel','snap_username',
                                          'alert_feed','apify_query')),
  value     text not null,
  lang      text,                                   -- 'ar' | 'en'
  active    boolean not null default true,
  unique (kind, value)
);

create table if not exists search_queries (            -- rotation for the quota-limited search API
  id          bigint generated always as identity primary key,
  query       text not null unique,
  last_run_at timestamptz,
  active      boolean not null default true
);

create table if not exists settings (
  key    text primary key,                          -- 'budget', 'snapchat_enabled', 'audio_transcription'
  value  jsonb not null
);
insert into settings (key, value) values
  ('budget', '20'), ('snapchat_enabled', 'true'), ('audio_transcription', 'false'),
  ('apify_monthly_cap_usd', '4.5')
on conflict (key) do nothing;

-- ───────────────────────── monitoring ─────────────────────────
create table if not exists collector_runs (
  id           bigint generated always as identity primary key,
  collector    text not null,
  started_at   timestamptz not null default now(),
  finished_at  timestamptz,
  ok           boolean,
  items_found  int default 0,
  items_new    int default 0,
  error        text
);
create index if not exists collector_runs_recent on collector_runs (collector, started_at desc);

create table if not exists api_usage (                -- Apify $, search calls, Gemini calls per day
  day      date not null default current_date,
  service  text not null,                            -- 'apify' | 'brave' | 'gemini_flash' | ...
  units    numeric not null default 0,               -- calls, or USD for apify
  primary key (day, service)
);

-- Add to today's usage counter (search calls, Gemini calls, Apify USD).
create or replace function bump_usage(p_service text, p_units numeric default 1)
returns numeric language sql as $$
  insert into api_usage (day, service, units)
  values ((now() at time zone 'Asia/Riyadh')::date, p_service, p_units)
  on conflict (day, service) do update set units = api_usage.units + excluded.units
  returning units
$$;

-- Hand out a batch of raw items to process: pending ones plus failed ones under 5 attempts.
-- skip locked = two runs at once never get the same item.
create or replace function claim_raw_items(p_limit int default 50)
returns setof raw_items language sql as $$
  update raw_items r set status = 'processing', attempts = r.attempts + 1, claimed_at = now()
  where r.id in (
    select id from raw_items
    where status = 'pending' or (status = 'error' and attempts < 5)
       or (status = 'processing' and claimed_at < now() - interval '1 hour')   -- a run that crashed
    order by collected_at
    limit p_limit
    for update skip locked)
  returning r.*
$$;

-- Pipeline-only: the collectors call these with the service key; the website must not (008_security_fixes).
revoke execute on function claim_raw_items(int) from public, anon, authenticated;
revoke execute on function bump_usage(text, numeric) from public, anon, authenticated;
grant execute on function claim_raw_items(int) to service_role;
grant execute on function bump_usage(text, numeric) to service_role;

-- Images downloaded from Telegram / screenshots, served publicly for the dashboard thumbnails.
insert into storage.buckets (id, name, public) values ('media', 'media', true)
on conflict (id) do nothing;

-- ───────────────────────── budget math ─────────────────────────
-- The budget is what you PAY after the discount, not the menu price.
-- Example: 50% off, no cap, budget 50 → you can order up to 100 SAR and pay 50.

-- Least you must pay to use the offer at all (null = price unknown → "السعر غير واضح").
create or replace function offer_min_pay(
  p_type offer_type_t, p_price_after numeric, p_pct numeric, p_amount numeric,
  p_cap numeric, p_min_order numeric
) returns numeric language sql immutable as $$
  select case
    when p_type = 'percent' and p_pct is not null then
      coalesce(p_min_order, 0)
        - least(coalesce(p_min_order, 0) * p_pct / 100, coalesce(p_cap, 'infinity'::numeric))
    when p_type = 'amount_off' and p_amount is not null then
      greatest(coalesce(p_min_order, 0) - p_amount, 0)
    else p_price_after                               -- fixed price, 1+1 with item price, combo...
  end $$;

-- Largest order (before discount) you can place while paying at most p_budget.
--   percent p, cap C:  pay(X) = X − min(pX, C)  →  X = B/(1−p) while the cap isn't hit, else B + C
--   amount off D:      pay(X) = X − D           →  X = B + D
--   fixed price:       the item's original value, if it fits the budget
create or replace function offer_max_order(
  p_type offer_type_t, p_price_before numeric, p_price_after numeric, p_pct numeric,
  p_amount numeric, p_cap numeric, p_budget numeric
) returns numeric language sql immutable as $$
  select case
    when p_type = 'percent' and p_pct is not null and p_pct < 100 then
      case when p_cap is null or p_budget * p_pct / (100 - p_pct) <= p_cap
           then round(p_budget * 100 / (100 - p_pct), 2)
           else p_budget + p_cap end
    when p_type = 'amount_off' and p_amount is not null then p_budget + p_amount
    when p_price_after is not null and p_price_after <= p_budget then coalesce(p_price_before, p_price_after)
  end $$;

-- ───────────────────────── dashboard views ─────────────────────────
create or replace view offers_view as
select o.*,
       offer_min_pay(o.offer_type, o.price_after, o.discount_percent, o.discount_amount,
                     o.max_discount, o.min_order) as min_pay,
       coalesce(r.name_ar, o.restaurant_label) as restaurant_name,
       (o.ends_on is not null and o.ends_on < (now() at time zone 'Asia/Riyadh')::date) as expired,
       (o.first_seen_at >= date_trunc('day', now() at time zone 'Asia/Riyadh') at time zone 'Asia/Riyadh') as new_today,
       (select jsonb_agg(jsonb_build_object('platform', s.platform, 'url', s.url) order by s.added_at)
          from offer_sources s where s.offer_id = o.id) as sources,
       coalesce(r.favorite, false) as is_favorite
from offers o
left join restaurants r on r.id = o.restaurant_id
where not o.hidden;

-- Dashboard + alerts call this: offers you can use with your budget, with how much food it buys.
-- Example result: min_pay 0, max_order_value 100, you_save 50 → "بـ 50 ريال تطلب بقيمة 100".
-- p_query (optional): search box text, e.g. 'pizza', 'بيتزا', 'ppizza', 'البيك'.
drop function if exists offers_within_budget(numeric);
create or replace function offers_within_budget(p_budget numeric, p_query text default null)
returns table (offer jsonb, max_order_value numeric, you_save numeric)
language sql stable security invoker as $$
  select to_jsonb(v), m.max_order, m.max_order - m.pay
  from offers_view v
  cross join lateral (
    select x.max_order,
           case when v.offer_type in ('percent','amount_off') then least(p_budget, x.max_order)
                else v.price_after end as pay                -- what you actually pay at max_order
    from (select offer_max_order(v.offer_type, v.price_before, v.price_after, v.discount_percent,
                                 v.discount_amount, v.max_discount, p_budget) as max_order) x
  ) m
  where v.min_pay is not null and v.min_pay <= p_budget
    and m.max_order is not null and m.max_order >= coalesce(v.min_order, 0)
    and offer_matches(v.search_text, v.food_tags, p_query)
  order by (m.max_order - m.pay) desc, v.min_pay asc
$$;

-- Search inside the "السعر غير واضح" (unclear price) section, which has no budget math.
create or replace function unclear_offers(p_query text default null)
returns setof offers_view language sql stable security invoker as $$
  select * from offers_view v
  where v.min_pay is null and offer_matches(v.search_text, v.food_tags, p_query)
  order by v.first_seen_at desc
$$;

create or replace view collector_status as
select distinct on (collector) collector, started_at, finished_at, ok, items_new, error
from collector_runs order by collector, started_at desc;

-- ───────────────────────── Row Level Security ─────────────────────────
-- Collectors use the service_role key (bypasses RLS). The dashboard uses the anon key.
alter table restaurants    enable row level security;
alter table raw_items      enable row level security;   -- no anon access at all
alter table offers         enable row level security;
alter table offer_sources  enable row level security;
alter table watch_lists    enable row level security;   -- private lists: no anon access
alter table search_queries enable row level security;
alter table settings       enable row level security;
alter table collector_runs enable row level security;
alter table api_usage      enable row level security;

create policy "public read offers"      on offers         for select using (true);
create policy "public read sources"     on offer_sources  for select using (true);
create policy "public read restaurants" on restaurants    for select using (true);
create policy "public read runs"        on collector_runs for select using (true);
create policy "public read usage"       on api_usage      for select using (true);
create policy "public read settings"    on settings       for select using (key in ('budget'));
alter table food_terms enable row level security;
create policy "public read food terms"  on food_terms     for select using (true);

-- Owner writes (split duplicate, change budget): only logged-in users listed in owners.
create table if not exists owners (user_id uuid primary key);
alter table owners enable row level security;
create policy "owner sees self" on owners for select using (user_id = auth.uid());
create policy "owner write offers"   on offers        for all using (auth.uid() in (select user_id from owners));
create policy "owner write sources"  on offer_sources for all using (auth.uid() in (select user_id from owners));
create policy "owner write settings" on settings      for all using (auth.uid() in (select user_id from owners));
create policy "owner read lists"     on watch_lists   for all using (auth.uid() in (select user_id from owners));
create policy "owner write restaurants" on restaurants for update using (auth.uid() in (select user_id from owners));

-- Views run with the caller's rights so RLS applies.
alter view offers_view      set (security_invoker = true);
alter view collector_status set (security_invoker = true);

-- ───────────────────────── search by meaning (migration 009) ─────────────────────────

create or replace function search_core(p_query text) returns text language sql immutable as $$
  select coalesce(string_agg(w, ' '), '')
  from regexp_split_to_table(norm_text(p_query), '\s+') as w
  where w <> '' and w not in ('مطاعم','مطعم','عروض','عرض','خصم','خصومات','كود','كوبون','في','من','على','عند',
                              'ابي','ابغي','ابغا','افضل','ارخص','اليوم','الحين','قريب','مني','وجبات','وجبه','اكل','اكلات',
                              'الرياض','بالرياض','رياض','تبوك','بتبوك')
$$;

create table if not exists food_groups (
  word  text primary key,          -- normalized, what people type
  tags  text[] not null,           -- offers tagged with any of these
  terms text[] not null            -- or whose text holds any of these (normalized)
);
alter table food_groups enable row level security;
drop policy if exists "food groups readable" on food_groups;
create policy "food groups readable" on food_groups for select using (true);

insert into food_groups (word, tags, terms) values
  ('لحم',   '{meat,grill}', '{لحم,لحوم,لحمه,ستيك,كباب,كفته,حنيذ,مظبي,مفطح,مشاوي,مشويات,beef,steak,lamb,برجر لحم,بخاري}'),
  ('دجاج',  '{chicken,broasted}', '{دجاج,فراخ,بروستد,شيش طاووق,شوايه}'),
  ('رز',    '{rice}', '{رز,ارز,مندي,كبسه,بخاري,مضغوط,مظبي}'),
  ('مشاوي', '{grill}', '{مشاوي,مشويات,كباب,شيش طاووق,كفته}'),
  ('بحري',  '{seafood}', '{سمك,روبيان,بحريه}')
on conflict (word) do update set tags = excluded.tags, terms = excluded.terms;
-- the other spellings of the same groups
insert into food_groups (word, tags, terms)
  select a.alias, g.tags, g.terms from food_groups g
  join (values ('لحوم','لحم'),('لحمه','لحم'),('meat','لحم'),('beef','لحم'),('فراخ','دجاج'),('chicken','دجاج'),
               ('ارز','رز'),('مشويات','مشاوي'),('سمك','بحري')) as a(alias, grp) on g.word = a.grp
on conflict (word) do update set tags = excluded.tags, terms = excluded.terms;
insert into food_terms (term, tag) values ('meat', 'meat') on conflict (term) do nothing;

create or replace function offer_matches(p_search_text text, p_tags text[], p_query text)
returns boolean language sql stable as $$
  with q as (select search_core(p_query) as q)
  select (select q from q) = ''
      or p_search_text like '%' || (select q from q) || '%'
      or word_similarity((select q from q), p_search_text) >= 0.5
      or p_tags && array(select tag from food_terms where similarity(term, (select q from q)) >= 0.4)
      or exists (select 1 from food_groups g
                 where g.word = (select q from q)
                   and (p_tags && g.tags
                        or exists (select 1 from unnest(g.terms) t where p_search_text like '%' || t || '%')))
$$;

-- (migration 010)
-- 010: tighter food groups after real searches.
--  - "مشاوي" = kebab-type grills only: no "grill" tag (the AI put it on flame-grilled burgers).
--  - "لحم" no longer matches "ستيكرات" (word "ستيك" dropped; "steak" stays), and no "grill" tag.
--  - Offers already in the list get the new "meat" tag: beef burgers and grills with no chicken in them.
update food_groups set tags = '{meat}',
  terms = '{لحم,لحوم,لحمه,ستيك لحم,steak,beef,lamb,كباب,كفته,حنيذ,مظبي,مفطح,مشاوي,مشويات,برجر لحم,بخاري}'
  where word in ('لحم','لحوم','لحمه','meat','beef');
update food_groups set tags = '{}',
  terms = '{مشاوي,مشويات,مشوي,كباب,شيش,كفته,اوصال,تكه,فحم,شوايه}'
  where word in ('مشاوي','مشويات');

update offers set food_tags = array_append(food_tags, 'meat')
where not ('meat' = any(food_tags))
  and (food_tags && '{burger,grill}')
  and search_text !~ '(دجاج|فراخ|chicken|سمك|روبيان|قهوه|coffee)';

-- (migration 011: categories)

alter table offers add column if not exists category text not null default 'restaurants';
create index if not exists offers_category on offers (category);

-- Delivery-app offers saved before categories existed.
update offers set category = 'delivery'
where category = 'restaurants' and channel in ('jahez','hungerstation','keeta','mrsool','toyou','careem','thechefz')
  and restaurant_label in ('جاهز','هنقرستيشن','كيتا','مرسول','تويو','كريم','ذا شفز','ذا شفز');
update offers set category = 'cafes'
where category = 'restaurants' and food_tags && '{coffee,dessert}' and not food_tags && '{burger,pizza,shawarma,broasted,chicken,rice,grill,meat,sandwich,seafood,sushi,pasta}';

create or replace function category_words(c text) returns text language sql immutable as $$
  select case c
    when 'restaurants' then 'مطاعم مطعم مطاعم اكل وجبه وجبات'
    when 'cafes' then 'كافيهات وحلا كافيه كافيهات كوفي قهوه حلا حلويات مخبز مخابز كيك دونات'
    when 'delivery' then 'تطبيقات التوصيل توصيل جاهز هنقرستيشن كيتا مرسول تويو ذا شفز'
    when 'groceries' then 'سوبرماركت واسواق سوبرماركت هايبر اسواق سوق بقاله مقاضي تموينات بنده العثيم الدانوب كارفور التميمي لولو نستو'
    when 'cinema' then 'سينما وافلام سينما سينمات فيلم افلام فلم موفي فوكس ڤوكس امباير تذاكر سينما cinema movie movies film'
    when 'streaming' then 'مسلسلات واشتراكات مسلسل مسلسلات اشتراك اشتراكات نتفلكس شاهد ستارزبلاي ديزني يوتيوب سبوتيفاي netflix shahid spotify'
    when 'events' then 'فعاليات وترفيه فعاليه فعاليات حفله حفلات مهرجان موسم الرياض ملاهي ترفيه تذاكر مسرحيه معرض بوليفارد events'
    when 'electronics' then 'جوالات والكترونيات جوال جوالات ايفون سامسونج لابتوب الكترونيات شاشه سماعه سماعات بلايستيشن جرير اكسترا iphone laptop'
    when 'fashion' then 'ازياء وعطور وتجميل ملابس ازياء موضه عطر عطور تجميل مكياج احذيه ساعات شنط عبايات'
    when 'home' then 'بيت واثاث اثاث مفروشات اواني اجهزه منزليه سجاد مطبخ ديكور'
    when 'travel' then 'سفر وفنادق سفر طيران فندق فنادق منتجع رحلات تذاكر طيران حجز'
    when 'telecom' then 'اتصالات وانترنت باقه باقات انترنت شريحه stc موبايلي زين سلام'
    when 'cars' then 'سيارات وخدمات سياره سيارات كفرات صيانه سيارات زيت غسيل سيارات'
    when 'health' then 'صحه ولياقه نادي انديه جيم لياقه عياده عيادات بصريات اسنان صيدليه'
    when 'kids' then 'اطفال والعاب اطفال العاب اطفال العاب دمي قرطاسيه'
    else '' end
$$;

create or replace function offers_set_search_text() returns trigger language plpgsql as $$
begin
  new.search_text := norm_text(concat_ws(' ',
    new.restaurant_label,
    (select concat_ws(' ', r.name_ar, r.name_en, array_to_string(r.aliases, ' '))
       from restaurants r where r.id = new.restaurant_id),
    new.description_ar,
    array_to_string(new.items, ' '),
    array_to_string(new.food_tags, ' '),
    (select string_agg(term, ' ') from food_terms where tag = any(new.food_tags)),
    category_words(new.category)));
  return new;
end $$;
update offers set category = category;   -- refresh search_text for every offer

-- offers_view uses o.*: rebuild it (and the two functions that return it) so it carries category.
drop view if exists offers_view cascade;
create view offers_view as
select o.*,
       offer_min_pay(o.offer_type, o.price_after, o.discount_percent, o.discount_amount,
                     o.max_discount, o.min_order) as min_pay,
       coalesce(r.name_ar, o.restaurant_label) as restaurant_name,
       (o.ends_on is not null and o.ends_on < (now() at time zone 'Asia/Riyadh')::date) as expired,
       (o.first_seen_at >= date_trunc('day', now() at time zone 'Asia/Riyadh') at time zone 'Asia/Riyadh') as new_today,
       (select jsonb_agg(jsonb_build_object('platform', s.platform, 'url', s.url) order by s.added_at)
          from offer_sources s where s.offer_id = o.id) as sources,
       coalesce(r.favorite, false) as is_favorite,
       r.app_ios as restaurant_app_ios, r.app_android as restaurant_app_android, r.website as restaurant_website
from offers o
left join restaurants r on r.id = o.restaurant_id
where not o.hidden;
alter view offers_view set (security_invoker = true);

create or replace function unclear_offers(p_query text default null)
returns setof offers_view language sql stable security invoker as $$
  select * from offers_view v
  where v.min_pay is null and offer_matches(v.search_text, v.food_tags, p_query)
  order by v.first_seen_at desc
$$;

create or replace function offers_within_budget(
  p_budget numeric, p_query text default null, p_cards text[] default null,
  p_lat float8 default null, p_lon float8 default null, p_max_km float8 default null)
returns table (offer jsonb, max_order_value numeric, you_save numeric, distance_km float8)
language sql stable security invoker as $$
  select to_jsonb(v), m.max_order, m.max_order - m.pay, d.km
  from offers_view v
  cross join lateral (
    select x.max_order,
           case when v.offer_type in ('percent','amount_off') then least(p_budget, x.max_order)
                else v.price_after end as pay
    from (select offer_max_order(v.offer_type, v.price_before, v.price_after, v.discount_percent,
                                 v.discount_amount, v.max_discount, p_budget) as max_order) x
  ) m
  cross join lateral (
    select case when p_lat is null or v.restaurant_id is null then null
                else nearest_branch_km(v.restaurant_id, p_lat, p_lon) end as km
  ) d
  where v.min_pay is not null and v.min_pay <= p_budget
    and m.max_order is not null and m.max_order >= coalesce(v.min_order, 0)
    and offer_matches(v.search_text, v.food_tags, p_query)
    and (v.payment_method is null or p_cards is null or cardinality(p_cards) = 0 or v.payment_method = any(p_cards))
    and (p_max_km is null or d.km is null or d.km <= p_max_km)
  order by (m.max_order - m.pay) desc, d.km asc nulls last, v.min_pay asc
$$;

grant select on offers_view to anon, authenticated;
grant execute on function unclear_offers(text) to anon, authenticated, service_role;
grant execute on function offers_within_budget(numeric, text, text[], float8, float8, float8) to anon, authenticated, service_role;
grant execute on function category_words(text) to anon, authenticated, service_role;
