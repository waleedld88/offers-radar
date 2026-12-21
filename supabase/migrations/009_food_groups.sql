-- 009: search by meaning. «مطاعم لحم بالرياض» = the food "meat", not a restaurant called that.
--  - search_core() drops words that carry no subject (مطاعم، عروض، بالرياض…)
--  - food_groups: a group word → the tags and words that mean it. "لحم" = any dish with meat
--    (a beef burger, kabsa, bukhari, grills), never raw meat.
--  - offer_matches() uses both. Same words as pipeline/foodwords.py.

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
