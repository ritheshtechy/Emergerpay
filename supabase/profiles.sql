-- EMerger 0.0.3+: user profiles (name + email, no login) and daily usage counts.
-- 0.0.5 adds ad counts: how many times each person saw / tapped the banner and the popup ad.
-- Paste all of this into Supabase → SQL Editor → New query → Run. Safe to run again.
--
-- What it makes:
--   app_users  one row per person: 5-digit code, name, email, which terms they accepted.
--   app_usage  per person per day: how many times the app was opened, how many expenses added,
--              how many times the banner / popup ad was shown and tapped.
--              Counts only: no amounts, payees, UPI IDs, notes or screenshots ever reach here.
--
-- Privacy and safety:
--   * The app's public key can NOT read, list or change these tables (row level security,
--     no policies, no grants). Only you, signed in to Supabase, can see them (Table Editor).
--   * The app can only call the four functions below. Each phone has a secret token; the
--     table keeps only its SHA-256, and every change needs the token, so one person can't
--     change or delete someone else's profile.
--   * delete_profile removes the person and all their usage counts (Settings → Profile →
--     Delete my profile in the app), as the Privacy Policy promises.

-- ------------------------------------------------------------------- tables
create table if not exists public.app_users (
  code          text primary key check (code ~ '^[1-9][0-9]{4}$'),          -- 10000 to 99999
  token_hash    text not null unique check (token_hash ~ '^[0-9a-f]{64}$'),
  name          text not null check (length(name) between 2 and 60),
  email         text not null check (length(email) <= 120 and email ~* '^[^@\s]+@[^@\s]+\.[a-z]{2,}$'),
  terms_version text not null check (length(terms_version) <= 20),
  app_version   text not null default '' check (length(app_version) <= 20),
  accepted_at   timestamptz not null default now(),
  created_at    timestamptz not null default now(),
  updated_at    timestamptz not null default now()
);

create table if not exists public.app_usage (
  code    text not null references public.app_users(code) on delete cascade,
  day     date not null,
  opens   int  not null default 0 check (opens between 0 and 10000),
  entries int  not null default 0 check (entries between 0 and 10000),
  primary key (code, day)
);
-- 0.0.5: ad counts (older apps send none: they stay 0)
alter table public.app_usage add column if not exists banner_views  int not null default 0 check (banner_views  between 0 and 10000);
alter table public.app_usage add column if not exists popup_views   int not null default 0 check (popup_views   between 0 and 10000);
alter table public.app_usage add column if not exists banner_clicks int not null default 0 check (banner_clicks between 0 and 10000);
alter table public.app_usage add column if not exists popup_clicks  int not null default 0 check (popup_clicks  between 0 and 10000);

alter table public.app_users enable row level security;
alter table public.app_usage enable row level security;
revoke all on public.app_users, public.app_usage from anon, authenticated;

-- A handy view for you (Table Editor / SQL): everyone with their totals of the last 30 days.
create or replace view public.app_users_summary with (security_invoker = true) as
  select u.code, u.name, u.email, u.app_version, u.created_at,
         coalesce(sum(a.opens) filter (where a.day > current_date - 30), 0)   as opens_30_days,
         coalesce(sum(a.entries) filter (where a.day > current_date - 30), 0) as entries_30_days,
         max(a.day) as last_seen,
         coalesce(sum(a.banner_views)  filter (where a.day > current_date - 30), 0) as banner_views_30_days,
         coalesce(sum(a.banner_clicks) filter (where a.day > current_date - 30), 0) as banner_clicks_30_days,
         coalesce(sum(a.popup_views)   filter (where a.day > current_date - 30), 0) as popup_views_30_days,
         coalesce(sum(a.popup_clicks)  filter (where a.day > current_date - 30), 0) as popup_clicks_30_days
  from public.app_users u left join public.app_usage a on a.code = u.code
  group by u.code;
revoke all on public.app_users_summary from anon, authenticated;

-- Ads per person, all time: who saw and who tapped the ads (newest activity first).
create or replace view public.ad_stats_by_user with (security_invoker = true) as
  select u.code, u.name, u.email,
         coalesce(sum(a.banner_views), 0)  as banner_views,
         coalesce(sum(a.banner_clicks), 0) as banner_clicks,
         coalesce(sum(a.popup_views), 0)   as popup_views,
         coalesce(sum(a.popup_clicks), 0)  as popup_clicks,
         max(a.day) filter (where a.banner_clicks > 0 or a.popup_clicks > 0) as last_click_day,
         -- true: taps without matching views, or capped days: probably not a real person
         coalesce(bool_or(a.banner_clicks > a.banner_views or a.popup_clicks > a.popup_views
                          or a.banner_clicks >= 50 or a.popup_clicks >= 10), false) as suspicious
  from public.app_users u left join public.app_usage a on a.code = u.code
  group by u.code
  order by last_click_day desc nulls last, coalesce(sum(a.banner_views) + sum(a.popup_views), 0) desc;
revoke all on public.ad_stats_by_user from anon, authenticated;

-- Ads per day, everyone together: impressions, clicks, and how many people saw / tapped.
create or replace view public.ad_stats_by_day with (security_invoker = true) as
  select day,
         sum(banner_views)  as banner_views,
         sum(banner_clicks) as banner_clicks,
         sum(popup_views)   as popup_views,
         sum(popup_clicks)  as popup_clicks,
         count(*) filter (where banner_views + popup_views > 0)   as people_who_saw,
         count(*) filter (where banner_clicks + popup_clicks > 0) as people_who_tapped
  from public.app_usage
  group by day
  order by day desc;
revoke all on public.ad_stats_by_day from anon, authenticated;

-- 0.0.6: sign-up brake per sender. Keeps only a SHA-256 of the sender's internet address and the
-- time, for one day, so one sender can't block or use up sign-ups for everyone.
create table if not exists public.signup_log (
  ip_hash text not null,
  at      timestamptz not null default now()
);
create index if not exists signup_log_at on public.signup_log (at);
create index if not exists signup_log_ip on public.signup_log (ip_hash, at);
alter table public.signup_log enable row level security;
revoke all on public.signup_log from anon, authenticated;

-- ---------------------------------------------------------------- functions
create or replace function public._emerger_hash(p_token text) returns text
language sql immutable set search_path = '' as $$
  select encode(sha256(convert_to(p_token, 'UTF8')), 'hex')
$$;
revoke all on function public._emerger_hash(text) from public, anon, authenticated;

-- New profile; returns the person's 5-digit code (the one the phone suggested if it's free).
-- Calling it again from the same phone returns the same code.
create or replace function public.register_user(p_token text, p_name text, p_email text, p_code text,
                                                p_terms text, p_version text default '')
returns text language plpgsql security definer set search_path = '' as $$
declare
  h text;
  c text;
  ip text;
  iph text;
  tries int := 0;
begin
  if p_token is null or length(p_token) < 32 or length(p_token) > 100 then
    raise exception 'bad token';
  end if;
  h := public._emerger_hash(p_token);
  select code into c from public.app_users where token_hash = h;
  if c is not null then
    return c;
  end if;
  -- Brakes on scripted sign-ups (0.0.6). The app keeps the profile on the phone and quietly
  -- tries again later, so a real person never sees these.
  --  * per sender (internet address, as Supabase's gateway reports it): 30 an hour. Generous,
  --    because many phones on one mobile network or Wi-Fi share an address.
  --  * everyone together: 10,000 a day, so even many senders need 9+ days to use up the 90,000 codes.
  ip := coalesce(
          nullif(btrim(split_part(coalesce(
            current_setting('request.headers', true)::json->>'cf-connecting-ip',
            current_setting('request.headers', true)::json->>'x-forwarded-for', ''), ',', 1)), ''),
          'unknown');
  iph := public._emerger_hash('ip:' || ip);
  delete from public.signup_log where at < now() - interval '1 day';
  if (select count(*) from public.signup_log where ip_hash = iph and at > now() - interval '1 hour') >= 30 then
    raise exception 'too many sign-ups from this network, try again later';
  end if;
  if (select count(*) from public.signup_log) >= 10000 then
    raise exception 'too many sign-ups today, try again later';
  end if;
  insert into public.signup_log (ip_hash) values (iph);
  c := case when p_code ~ '^[1-9][0-9]{4}$' then p_code end;
  while c is null or exists (select 1 from public.app_users where code = c) loop
    tries := tries + 1;
    if tries > 200 then
      raise exception 'no free code';
    end if;
    c := (10000 + floor(random() * 90000))::int::text;
  end loop;
  insert into public.app_users (code, token_hash, name, email, terms_version, app_version)
  values (c, h, btrim(p_name), lower(btrim(p_email)), left(coalesce(p_terms, ''), 20),
          left(coalesce(p_version, ''), 20));
  return c;
end $$;

-- Change name / email / accepted terms. Returns false if this phone isn't known (register again).
create or replace function public.update_profile(p_token text, p_name text, p_email text,
                                                 p_terms text, p_version text default '')
returns boolean language plpgsql security definer set search_path = '' as $$
declare
  t_old text;
begin
  select terms_version into t_old from public.app_users where token_hash = public._emerger_hash(p_token);
  if not found then
    return false;
  end if;
  update public.app_users
     set name = btrim(p_name), email = lower(btrim(p_email)),
         terms_version = left(coalesce(p_terms, ''), 20), app_version = left(coalesce(p_version, ''), 20),
         accepted_at = case when t_old is distinct from p_terms then now() else accepted_at end,
         updated_at = now()
   where token_hash = public._emerger_hash(p_token);
  return true;
end $$;

-- Ad counts are capped per day at what a real person can reach (0.0.6): banner shown 500,
-- popup shown 5 (it opens once a day), banner tapped 50, popup tapped 10. More is never real.
-- Daily counts: p_days = [{"day":"2026-12-20","opens":3,"entries":2,"banner_views":5,
--   "popup_views":1,"banner_clicks":0,"popup_clicks":1}, ...] (last 60 days only).
create or replace function public.report_usage(p_token text, p_days jsonb)
returns int language plpgsql security definer set search_path = '' as $$
declare
  c text;
  n int := 0;
  r jsonb;
begin
  select code into c from public.app_users where token_hash = public._emerger_hash(p_token);
  if c is null or jsonb_typeof(p_days) <> 'array' or jsonb_array_length(p_days) > 60 then
    return 0;
  end if;
  for r in select * from jsonb_array_elements(p_days) loop
    if (r->>'day') ~ '^\d{4}-\d{2}-\d{2}$'
       and (r->>'day')::date between current_date - 60 and current_date + 1 then
      insert into public.app_usage (code, day, opens, entries, banner_views, popup_views, banner_clicks, popup_clicks)
      values (c, (r->>'day')::date,
              least(greatest(coalesce((r->>'opens')::int, 0), 0), 10000),
              least(greatest(coalesce((r->>'entries')::int, 0), 0), 10000),
              least(greatest(coalesce((r->>'banner_views')::int, 0), 0), 500),
              least(greatest(coalesce((r->>'popup_views')::int, 0), 0), 5),
              least(greatest(coalesce((r->>'banner_clicks')::int, 0), 0), 50),
              least(greatest(coalesce((r->>'popup_clicks')::int, 0), 0), 10))
      on conflict (code, day) do update set
        opens = excluded.opens, entries = excluded.entries,
        -- older apps (0.0.4 and before) send no ad counts: keep what a newer app sent
        banner_views  = greatest(public.app_usage.banner_views,  excluded.banner_views),
        popup_views   = greatest(public.app_usage.popup_views,   excluded.popup_views),
        banner_clicks = greatest(public.app_usage.banner_clicks, excluded.banner_clicks),
        popup_clicks  = greatest(public.app_usage.popup_clicks,  excluded.popup_clicks);
      n := n + 1;
    end if;
  end loop;
  return n;
end $$;

-- For you (SQL Editor), not the app: delete profiles made by scripts, to free their codes:
--   select public.purge_unused_profiles();
-- A profile that never sent a single count in 7 days was never opened on a phone (the app sends
-- its first count right after signing up). If a real one is removed anyway, the app simply signs
-- up again by itself.
create or replace function public.purge_unused_profiles(p_days int default 7)
returns int language plpgsql security definer set search_path = '' as $$
declare
  n int;
begin
  delete from public.app_users u
   where u.created_at < now() - make_interval(days => greatest(p_days, 7))
     and not exists (select 1 from public.app_usage a where a.code = u.code);
  get diagnostics n = row_count;
  return n;
end $$;
revoke all on function public.purge_unused_profiles(int) from public, anon, authenticated;

-- Delete the person and all their usage counts.
create or replace function public.delete_profile(p_token text)
returns boolean language plpgsql security definer set search_path = '' as $$
begin
  delete from public.app_users where token_hash = public._emerger_hash(p_token);
  return true;
end $$;

revoke all on function public.register_user(text, text, text, text, text, text) from public;
revoke all on function public.update_profile(text, text, text, text, text) from public;
revoke all on function public.report_usage(text, jsonb) from public;
revoke all on function public.delete_profile(text) from public;
grant execute on function public.register_user(text, text, text, text, text, text) to anon, authenticated;
grant execute on function public.update_profile(text, text, text, text, text) to anon, authenticated;
grant execute on function public.report_usage(text, jsonb) to anon, authenticated;
grant execute on function public.delete_profile(text) to anon, authenticated;
