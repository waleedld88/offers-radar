-- owners had RLS on and no policy, so `auth.uid() in (select user_id from owners)` was always false
-- for a signed-in user: the owner could never be recognised. Each user may read only their own row.
drop policy if exists "owner sees self" on owners;
create policy "owner sees self" on owners for select using (user_id = auth.uid());
