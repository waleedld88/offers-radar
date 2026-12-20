-- Offers that only work in the restaurant's own app, and/or only on your first order.
alter table offers add column if not exists new_users_only boolean not null default false;  -- "أول طلب" / new customers
alter table offers add column if not exists app_only boolean not null default false;        -- "حمّل التطبيق" / in-app only

-- offers_view uses o.*; new columns change its shape, so drop and recreate it (and the function returning it).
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

grant select on offers_view to anon, authenticated, service_role;
grant execute on function unclear_offers(text) to anon, authenticated, service_role;
