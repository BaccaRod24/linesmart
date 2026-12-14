-- Browser push for line alerts. After 20261214_push_subscriptions.sql.
-- Key-gated, same LINE_ALERTS_KEY as the email checker. Returns no emails.
-- If push_subscriptions is not in this database yet, both RPCs return empty and the checker keeps going.
-- line_alerts_fire also returns the fired alerts' notification text when status is ok.
-- The private VAPID key is not stored here.

create or replace function public.line_alerts_push_targets(p_key text, p_alert_ids uuid[])
returns table (alert_id uuid, endpoint text, p256dh text, auth text)
language plpgsql security definer set search_path = ''
as $$
begin
  if not public.line_alerts_key_ok(p_key) then raise exception 'forbidden' using errcode = '42501'; end if;
  if to_regclass('public.push_subscriptions') is null then return; end if;
  return query
    select a.id, s.endpoint, s.p256dh, s.auth
    from public.line_alerts a
    join public.push_subscriptions s on s.user_id = a.user_id
    where a.id = any (coalesce(p_alert_ids, array[]::uuid[]));
end $$;

create or replace function public.line_alerts_push_prune(p_key text, p_endpoints text[])
returns int
language plpgsql security definer set search_path = ''
as $$
declare n int := 0;
begin
  if not public.line_alerts_key_ok(p_key) then raise exception 'forbidden' using errcode = '42501'; end if;
  if to_regclass('public.push_subscriptions') is null then return 0; end if;
  delete from public.push_subscriptions s where s.endpoint = any (coalesce(p_endpoints, array[]::text[]));
  get diagnostics n = row_count;
  return n;
end $$;

revoke all on function public.line_alerts_push_targets(text, uuid[]) from public;
revoke all on function public.line_alerts_push_prune(text, text[]) from public;
grant execute on function public.line_alerts_push_targets(text, uuid[]) to anon, authenticated;
grant execute on function public.line_alerts_push_prune(text, text[]) to anon, authenticated;

-- Same body as 20261027_line_alerts.sql, plus fired[] on an ok send.
-- fired items are {id, title, body, url}. body is the email subject line (the move), not an address.
create or replace function public.line_alerts_fire(p_key text, p_hits jsonb)
returns jsonb
language plpgsql security definer set search_path = ''
as $$
declare
  s public.line_alert_settings;
  h jsonb; a public.line_alerts;
  v_key text; v_to text; v_val numeric; v_px numeric; v_mail jsonb; v_req bigint;
  sent int := 0; ucap int := 0; gcap int := 0; bad int := 0; gone int := 0; n_global int; n_user int;
  fired jsonb := '[]'::jsonb;
begin
  if not public.line_alerts_key_ok(p_key) then raise exception 'forbidden' using errcode = '42501'; end if;
  select * into s from public.line_alert_settings where id = 1;
  if not s.enabled then return jsonb_build_object('status', 'disabled'); end if;
  select decrypted_secret into v_key from vault.decrypted_secrets where name = 'newsletter_resend_key' limit 1;
  if v_key is null or v_key = '' then return jsonb_build_object('status', 'no_resend_key'); end if;
  if jsonb_typeof(p_hits) <> 'array' or jsonb_array_length(p_hits) > 100 then raise exception 'bad_hits' using errcode = '22023'; end if;
  perform pg_advisory_xact_lock(hashtext('line_alerts_fire'));
  select count(*) into n_global from public.line_alert_sends where at > now() - interval '24 hours';

  for h in select * from jsonb_array_elements(p_hits) loop
    if jsonb_typeof(h -> 'value') <> 'number' or coalesce(h ->> 'id', '') !~ '^[0-9a-f-]{36}$' then bad := bad + 1; continue; end if;
    select * into a from public.line_alerts l where l.id = (h ->> 'id')::uuid and l.status = 'active' and l.starts_at > now() for update;
    if a.id is null then gone := gone + 1; continue; end if;
    v_val := (h ->> 'value')::numeric;
    v_px := case when jsonb_typeof(h -> 'price') = 'number' and abs((h ->> 'price')::numeric) between 100 and 100000 then round((h ->> 'price')::numeric) end;
    if not public.line_alert_condition(a, h ->> 'book', v_val) then bad := bad + 1; continue; end if;
    if n_global >= s.global_daily_cap then gcap := gcap + 1; continue; end if;
    select count(*) into n_user from public.line_alert_sends where user_id = a.user_id and at > now() - interval '24 hours';
    if n_user >= s.user_daily_cap then ucap := ucap + 1; continue; end if;
    select u.email into v_to from auth.users u where u.id = a.user_id;
    if v_to is null or v_to = '' then gone := gone + 1; continue; end if;
    v_mail := public.line_alert_email(a, h ->> 'book', v_val, v_px, null);
    v_req := net.http_post(
      url     := 'https://api.resend.com/emails',
      headers := jsonb_build_object('Authorization', 'Bearer ' || v_key, 'Content-Type', 'application/json',
                                    'Idempotency-Key', 'ls-alert-' || a.id::text),
      body    := jsonb_build_object('from', s.from_addr, 'to', jsonb_build_array(v_to), 'reply_to', s.reply_to,
                                    'subject', v_mail ->> 'subject', 'html', v_mail ->> 'html', 'text', v_mail ->> 'text',
                                    'tags', jsonb_build_array(jsonb_build_object('name', 'type', 'value', 'line-alert'))),
      timeout_milliseconds := 5000);
    update public.line_alerts set status = 'fired', fired_at = now(), fired_book = h ->> 'book', fired_value = v_val,
      fired_price = v_px, net_request_id = v_req where id = a.id;
    insert into public.line_alert_sends (user_id, alert_id) values (a.user_id, a.id);
    fired := fired || jsonb_build_array(jsonb_build_object(
      'id', a.id,
      'title', 'Line alert',
      'body', left(coalesce(v_mail ->> 'subject', 'Line alert'), 180),
      'url', s.site_url || '/#/g/' || a.league || '/' || a.game_id));
    sent := sent + 1; n_global := n_global + 1;
  end loop;
  return jsonb_build_object('status', 'ok', 'sent', sent, 'user_capped', ucap, 'global_capped', gcap, 'rejected', bad, 'gone', gone, 'fired', fired);
end $$;
