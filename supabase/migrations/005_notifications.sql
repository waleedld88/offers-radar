-- Notifications inside the dashboard (🔔 list) and phone push (Web Push), instead of Telegram.

create table if not exists notifications (
  id          bigint generated always as identity primary key,
  offer_id    bigint references offers(id) on delete cascade,
  kind        text not null check (kind in ('offer', 'digest', 'system')),
  title       text not null,
  body        text not null,
  created_at  timestamptz not null default now(),
  read_at     timestamptz
);
create index if not exists notifications_recent on notifications (created_at desc);

-- One row per browser/phone that allowed notifications on the dashboard.
create table if not exists push_subscriptions (
  id          bigint generated always as identity primary key,
  endpoint    text not null unique,
  p256dh      text not null,
  auth        text not null,
  user_agent  text,
  created_at  timestamptz not null default now(),
  last_ok_at  timestamptz
);

alter table notifications      enable row level security;
alter table push_subscriptions enable row level security;

-- Owner only (tightened in 008_security_fixes.sql): only the signed-in owner reads notifications, marks
-- them read and registers a phone for push. The collectors use the service key.
drop policy if exists "read notifications" on notifications;
create policy "read notifications" on notifications for select to authenticated
  using (auth.uid() in (select user_id from owners));
drop policy if exists "mark read" on notifications;
create policy "mark read" on notifications for update to authenticated
  using (auth.uid() in (select user_id from owners)) with check (auth.uid() in (select user_id from owners));
drop policy if exists "subscribe" on push_subscriptions;

grant all on notifications, push_subscriptions to service_role;
grant select on notifications to authenticated;
grant update (read_at) on notifications to authenticated;
grant usage on all sequences in schema public to authenticated, service_role;
-- push_subscriptions policies and grants: see 008_security_fixes.sql
