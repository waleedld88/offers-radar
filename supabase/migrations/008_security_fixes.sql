-- 008: security fixes from the red-team pass. Paste into the Supabase SQL editor and run. Safe to re-run.
-- If you ever re-run grants.sql, 004, 005 or 006 later, run this file again after them.
--
--  1. push_subscriptions: only the signed-in owner can register a phone/browser for push (was: anyone).
--  2. notifications: only the owner can read them and mark them read (was: anyone, even without signing in).
--  3. claim_raw_items / bump_usage are for the collectors (service key) only, not callable from the website.

-- ── 1. push subscriptions: owner only ──
drop policy if exists "subscribe" on push_subscriptions;
drop policy if exists "owner subscribes" on push_subscriptions;
drop policy if exists "owner sees subscriptions" on push_subscriptions;
drop policy if exists "owner updates subscription" on push_subscriptions;
create policy "owner subscribes" on push_subscriptions for insert to authenticated
  with check (auth.uid() in (select user_id from owners));
-- select + update are needed for "upsert" (the same phone subscribing again just refreshes its keys)
create policy "owner sees subscriptions" on push_subscriptions for select to authenticated
  using (auth.uid() in (select user_id from owners));
create policy "owner updates subscription" on push_subscriptions for update to authenticated
  using (auth.uid() in (select user_id from owners)) with check (auth.uid() in (select user_id from owners));

revoke all on push_subscriptions from anon;
revoke all on push_subscriptions from authenticated;
grant select, insert on push_subscriptions to authenticated;
grant update (endpoint, p256dh, auth, user_agent) on push_subscriptions to authenticated;
grant all on push_subscriptions to service_role;

-- Push endpoints are always https (the collectors also check the host is a real push service).
alter table push_subscriptions drop constraint if exists push_endpoint_https;
alter table push_subscriptions add constraint push_endpoint_https check (endpoint ~ '^https://') not valid;

-- Rows added before this fix may come from anyone. To start clean, run this line once by hand,
-- then press "فعّل إشعارات الجوال" again on your phone:
--   delete from push_subscriptions;

-- ── 2. notifications: owner only ──
drop policy if exists "read notifications" on notifications;
drop policy if exists "mark read" on notifications;
create policy "read notifications" on notifications for select to authenticated
  using (auth.uid() in (select user_id from owners));
create policy "mark read" on notifications for update to authenticated
  using (auth.uid() in (select user_id from owners)) with check (auth.uid() in (select user_id from owners));

revoke all on notifications from anon;
revoke all on notifications from authenticated;
grant select on notifications to authenticated;
grant update (read_at) on notifications to authenticated;
grant all on notifications to service_role;

-- ── 3. pipeline-only functions: collectors (service_role) only ──
-- The website calls only offers_within_budget and unclear_offers (and the helpers they use), so those stay.
-- Functions are executable by PUBLIC by default, so revoke from public too.
revoke execute on function claim_raw_items(int) from public, anon, authenticated;
revoke execute on function bump_usage(text, numeric) from public, anon, authenticated;
grant execute on function claim_raw_items(int) to service_role;
grant execute on function bump_usage(text, numeric) to service_role;
