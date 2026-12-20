-- Where to order: a link from the post itself, plus the restaurant's own app and website.
-- Safe to re-run.

alter table offers      add column if not exists order_url   text;   -- link in the post (app/menu/order page)
alter table restaurants add column if not exists app_ios     text;   -- App Store link of the restaurant's own app
alter table restaurants add column if not exists app_android text;   -- Google Play link
alter table restaurants add column if not exists website     text;   -- order page or website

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

grant select on offers_view to anon, authenticated;
grant execute on all functions in schema public to anon, authenticated, service_role;
