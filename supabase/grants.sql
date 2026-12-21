-- Table permissions. Newer Supabase projects don't grant these automatically.
-- Row Level Security (in schema.sql) still decides which rows anon/authenticated can see or change.
grant usage on schema public to anon, authenticated, service_role;

grant all on all tables    in schema public to service_role;
grant all on all sequences in schema public to service_role;
grant execute on all functions in schema public to service_role;

grant select on all tables in schema public to anon, authenticated;
grant insert, update, delete on all tables in schema public to authenticated;
grant usage on all sequences in schema public to authenticated;
grant execute on all functions in schema public to anon, authenticated;

alter default privileges in schema public grant all on tables to service_role;
alter default privileges in schema public grant all on sequences to service_role;
alter default privileges in schema public grant execute on functions to service_role;
alter default privileges in schema public grant select on tables to anon, authenticated;

-- Exceptions to the blanket grants above (see migrations/008_security_fixes.sql):
-- pipeline-only functions are for the service key, not the website.
revoke execute on function claim_raw_items(int) from public, anon, authenticated;
revoke execute on function bump_usage(text, numeric) from public, anon, authenticated;
-- notifications and push subscriptions are the owner's only (RLS decides which owner rows).
do $$ begin
  if to_regclass('public.notifications') is not null then
    revoke all on notifications from anon;
    revoke insert, delete, update on notifications from authenticated;
    grant update (read_at) on notifications to authenticated;
  end if;
  if to_regclass('public.push_subscriptions') is not null then
    revoke all on push_subscriptions from anon;
    revoke delete, update on push_subscriptions from authenticated;
    grant update (endpoint, p256dh, auth, user_agent) on push_subscriptions to authenticated;
  end if;
end $$;
