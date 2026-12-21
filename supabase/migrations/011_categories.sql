-- 011: offers on anything, not only restaurants. Each offer has a category; searching a category word
-- («افلام», «سوبرماركت», «جوالات») finds every offer in it. Same ids and words as pipeline/categories.py.
-- Safe to re-run.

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
