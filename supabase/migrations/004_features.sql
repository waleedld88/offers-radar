-- All 10 feature ideas: data and logic. Buttons/screens come with the dashboard (phase 3) and bot (phase 5).

-- ① Bank / wallet offers, ⑩ birthday rewards
alter table offers add column if not exists payment_method text;     -- 'alrajhi','snb','stc_bank','urpay','mokafaa','tamara','tabby','mada','visa',...
alter table offers add column if not exists birthday_reward boolean not null default false;

-- ② Branch locations, for "near me"
create table if not exists restaurant_branches (
  id             bigint generated always as identity primary key,
  restaurant_id  bigint not null references restaurants(id) on delete cascade,
  city           city_t not null,
  name           text,
  lat            double precision not null,
  lon            double precision not null,
  osm_id         text unique
);
create index if not exists restaurant_branches_restaurant on restaurant_branches (restaurant_id);

create or replace function km_between(lat1 float8, lon1 float8, lat2 float8, lon2 float8)
returns float8 language sql immutable as $$
  select 6371 * 2 * asin(sqrt(power(sin(radians(lat2 - lat1) / 2), 2)
         + cos(radians(lat1)) * cos(radians(lat2)) * power(sin(radians(lon2 - lon1) / 2), 2)))
$$;

create or replace function nearest_branch_km(p_restaurant bigint, p_lat float8, p_lon float8)
returns float8 language sql stable as $$
  select min(km_between(p_lat, p_lon, b.lat, b.lon)) from restaurant_branches b where b.restaurant_id = p_restaurant
$$;

-- ⑦ Saved alerts: "tell me when pizza ≤ 25"
create table if not exists saved_alerts (
  id          bigint generated always as identity primary key,
  label       text not null,            -- shown in the alert: "بيتزا بأقل من 25"
  query       text,                     -- food/restaurant filter, same matching as the dashboard
  max_pay     numeric(10,2) not null,
  city        city_t,                   -- null = any city
  active      boolean not null default true,
  created_at  timestamptz not null default now()
);

-- ⑧ Savings tracker
create table if not exists offer_uses (
  id            bigint generated always as identity primary key,
  offer_id      bigint not null references offers(id) on delete cascade,
  used_at       timestamptz not null default now(),
  saved_amount  numeric(10,2)
);

-- ⑨ "Still working / ended" votes; 2 more "ended" than "working" hides the offer
create table if not exists offer_feedback (
  id          bigint generated always as identity primary key,
  offer_id    bigint not null references offers(id) on delete cascade,
  vote        text not null check (vote in ('working', 'ended')),
  voter       text not null,            -- Telegram user id or 'dashboard'
  created_at  timestamptz not null default now(),
  unique (offer_id, voter)
);

create or replace function hide_if_ended() returns trigger language plpgsql as $$
begin
  if (select count(*) filter (where vote = 'ended') - count(*) filter (where vote = 'working')
        from offer_feedback where offer_id = new.offer_id) >= 2 then
    update offers set hidden = true where id = new.offer_id;
  end if;
  return new;
end $$;
drop trigger if exists offer_feedback_hide on offer_feedback;
create trigger offer_feedback_hide after insert or update on offer_feedback
  for each row execute function hide_if_ended();

-- ③④ Alert settings (you'll change these from the dashboard/bot)
insert into settings (key, value) values
  ('alert_mode', '"smart"'),        -- smart: instant only for favorites, saved alerts, big deals; rest in the daily digest. all: everything instantly
  ('digest_hour', '12'),            -- daily digest time, Riyadh
  ('quiet_hours', '[0, 8]'),        -- no instant alerts from 00:00 to 08:00
  ('big_deal_percent', '40'),       -- "big deal" = you save at least 40%
  ('my_cards', '[]'),               -- ① e.g. ["alrajhi","stc_bank"]; empty = show all
  ('home_location', 'null'),        -- ② {"lat":24.7,"lon":46.6,"label":"حي النرجس"}
  ('max_distance_km', 'null')       -- ② hide offers whose nearest branch is farther
on conflict (key) do nothing;

-- The view gains the new offer columns: recreate it and the function that returns it.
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
       coalesce(r.favorite, false) as is_favorite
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

-- Budget search, now also filtering by your cards ① and distance ②.
drop function if exists offers_within_budget(numeric, text);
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

-- Access: branches are public map data; the rest is private (collectors use the secret key).
alter table restaurant_branches enable row level security;
alter table saved_alerts        enable row level security;
alter table offer_uses          enable row level security;
alter table offer_feedback      enable row level security;
drop policy if exists "public read branches" on restaurant_branches;
create policy "public read branches" on restaurant_branches for select using (true);
drop policy if exists "owner saved alerts" on saved_alerts;
create policy "owner saved alerts" on saved_alerts for all using (auth.uid() in (select user_id from owners));
drop policy if exists "owner uses" on offer_uses;
create policy "owner uses" on offer_uses for all using (auth.uid() in (select user_id from owners));
drop policy if exists "owner feedback" on offer_feedback;
create policy "owner feedback" on offer_feedback for all using (auth.uid() in (select user_id from owners));

grant all on restaurant_branches, saved_alerts, offer_uses, offer_feedback to service_role;
grant usage on all sequences in schema public to service_role, authenticated;
grant select on restaurant_branches, offers_view to anon, authenticated;
grant select, insert, update, delete on saved_alerts, offer_uses, offer_feedback to authenticated;
grant execute on all functions in schema public to anon, authenticated, service_role;
