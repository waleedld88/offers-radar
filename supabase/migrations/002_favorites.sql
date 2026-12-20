-- Favorite restaurants: any offer from these is alerted, whatever the budget.
alter table restaurants add column if not exists favorite boolean not null default false;
create index if not exists restaurants_favorite on restaurants (id) where favorite;

-- Same view as before, plus is_favorite at the end.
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
alter view offers_view set (security_invoker = true);

-- Starring a restaurant from the dashboard (logged-in owner only).
drop policy if exists "owner write restaurants" on restaurants;
create policy "owner write restaurants" on restaurants for update
  using (auth.uid() in (select user_id from owners));
