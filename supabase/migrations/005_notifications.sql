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

-- Staging (single user): the dashboard can read notifications and mark them read.
drop policy if exists "read notifications" on notifications;
create policy "read notifications" on notifications for select using (true);
drop policy if exists "mark read" on notifications;
create policy "mark read" on notifications for update using (true) with check (true);
-- A browser can register itself for push; nobody can read the list except the collectors (secret key).
drop policy if exists "subscribe" on push_subscriptions;
create policy "subscribe" on push_subscriptions for insert with check (true);

grant all on notifications, push_subscriptions to service_role;
grant select on notifications to anon, authenticated;
grant update (read_at) on notifications to anon, authenticated;
grant insert on push_subscriptions to anon, authenticated;
grant usage on all sequences in schema public to anon, authenticated, service_role;
