-- LineSmart browser push: one row per device a signed-in user turned notifications on for (line alerts, extra channel).
-- Repo migration. Run in Supabase after 20261027_line_alerts.sql. Safe to re-run.
-- Does not read or write pro_access or any existing table.
--
-- Design
--  * public.push_subscriptions has RLS: a signed-in user can select, insert and delete only their own rows
--    (user_id = auth.uid()). There is no update policy or grant. Inserts are limited to the subscription columns,
--    and a BEFORE INSERT trigger stamps user_id = auth.uid(), so a user can't add a row for anyone else.
--  * anon has no access (no grants, no policies).
--  * endpoint is unique (one row per browser subscription). p256dh and auth are the subscription's encryption keys
--    as sent by the browser (base64url).
--  * last_used_at and failure_count are kept by the server-side checker (404/410 endpoints get pruned); users can't
--    write them.
--  * The line_alerts checker reads subscriptions server-side through key-gated RPCs added by the push PR (PR A);
--    those functions are not part of this file.

create table if not exists public.push_subscriptions (
  id             uuid primary key default gen_random_uuid(),
  user_id        uuid not null default auth.uid() references auth.users (id) on delete cascade,
  endpoint       text not null unique check (endpoint ~ '^https://' and char_length(endpoint) between 12 and 2048),
  p256dh         text not null check (p256dh ~ '^[A-Za-z0-9_-]{80,120}={0,2}$'),
  auth           text not null check (auth ~ '^[A-Za-z0-9_-]{16,64}={0,2}$'),
  user_agent     text check (char_length(user_agent) <= 300 and user_agent !~ '[<>[:cntrl:]]'),
  created_at     timestamptz not null default now(),
  last_used_at   timestamptz,
  failure_count  int not null default 0 check (failure_count >= 0)
);
create index if not exists push_subscriptions_user_idx on public.push_subscriptions (user_id);

alter table public.push_subscriptions enable row level security;
-- Supabase grants everything on new public tables to anon/authenticated by default: take it all back, then grant
-- only what the policies below need.
revoke all on table public.push_subscriptions from public, anon, authenticated;
grant select, delete on table public.push_subscriptions to authenticated;
grant insert (endpoint, p256dh, auth, user_agent) on table public.push_subscriptions to authenticated;

drop policy if exists push_subscriptions_select_own on public.push_subscriptions;
drop policy if exists push_subscriptions_insert_own on public.push_subscriptions;
drop policy if exists push_subscriptions_delete_own on public.push_subscriptions;
create policy push_subscriptions_select_own on public.push_subscriptions for select to authenticated using (user_id = (select auth.uid()));
create policy push_subscriptions_insert_own on public.push_subscriptions for insert to authenticated with check (user_id = (select auth.uid()));
create policy push_subscriptions_delete_own on public.push_subscriptions for delete to authenticated using (user_id = (select auth.uid()));

-- Stamp the owner and reset server-managed columns on insert.
create or replace function public.push_subscriptions_before_insert()
returns trigger
language plpgsql security definer set search_path = ''
as $$
begin
  if auth.uid() is null then raise exception 'not authenticated' using errcode = '42501'; end if;
  new.user_id := auth.uid();
  new.created_at := now();
  new.last_used_at := null;
  new.failure_count := 0;
  return new;
end $$;
revoke all on function public.push_subscriptions_before_insert() from public, anon, authenticated;
drop trigger if exists push_subscriptions_before_insert on public.push_subscriptions;
create trigger push_subscriptions_before_insert before insert on public.push_subscriptions
  for each row execute function public.push_subscriptions_before_insert();
