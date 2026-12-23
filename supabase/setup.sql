-- EMerger: Supabase setup. Paste all of this into Supabase → SQL Editor → New query → Run.
-- Safe to run again: it only creates what's missing.
--
-- What it makes:
--   app_release  one row: the latest app version, the APK download link and its SHA-256, "what's new",
--                and the lowest version still allowed (users below it must update).
--   ads          two rows: 'banner' (top of every page) and 'popup' (once a day).
--   storage      a public bucket "ads" for the ad pictures.
--
-- The app and the website can only READ these. Only you, signed in to Supabase,
-- can change them (Table Editor / Storage).

-- ---------------------------------------------------------------- app_release
create table if not exists public.app_release (
  id             int primary key default 1 check (id = 1),         -- always exactly one row
  latest_version text not null check (latest_version ~ '^\d+\.\d+\.\d+$'),
  min_version    text not null default '0.0.0' check (min_version ~ '^\d+\.\d+\.\d+$'),
  apk_url        text not null check (apk_url like 'https://%'),
  notes          text not null default '' check (length(notes) <= 500),
  size_mb        int  not null default 70 check (size_mb between 1 and 500),
  updated_at     timestamptz not null default now()
);

insert into public.app_release (id, latest_version, min_version, apk_url, notes, size_mb)
values (1, '0.0.1', '0.0.0',
        'https://github.com/ritheshtechy/Emergerpay/releases/latest/download/EMerger.apk',
        'First release.', 70)
on conflict (id) do nothing;

-- 0.0.4 one-tap update: the APK's SHA-256 (tools/build_release.sh prints it). The app checks the
-- downloaded file against it before opening Android's installer. Empty = only Android's own
-- signature check.
alter table public.app_release add column if not exists apk_sha256 text not null default ''
  check (apk_sha256 ~ '^([0-9a-f]{64})?$');

-- ------------------------------------------------------------------------ ads
create table if not exists public.ads (
  slot       text primary key check (slot in ('banner', 'popup')),
  image_url  text not null check (image_url like 'https://%'),
  link       text not null check (link like 'https://%'),
  seconds    int  not null default 10 check (seconds between 3 and 30),   -- popup countdown
  enabled    boolean not null default true,
  updated_at timestamptz not null default now()
);

-- Replace YOUR-PROJECT below with your project's id (Settings → General → Project ID),
-- after uploading banner.png and popup.png to the "ads" bucket.
insert into public.ads (slot, image_url, link, seconds, enabled) values
  ('banner', 'https://YOUR-PROJECT.supabase.co/storage/v1/object/public/ads/banner.png',
             'https://myjobhunter.in/', 10, true),
  ('popup',  'https://YOUR-PROJECT.supabase.co/storage/v1/object/public/ads/popup.png',
             'https://myjobhunter.in/', 10, true)
on conflict (slot) do nothing;

-- Keep updated_at current when you edit a row.
create or replace function public.touch_updated_at() returns trigger
language plpgsql set search_path = '' as $$
begin
  new.updated_at := now();
  return new;
end $$;

drop trigger if exists app_release_touch on public.app_release;
create trigger app_release_touch before update on public.app_release
  for each row execute function public.touch_updated_at();
drop trigger if exists ads_touch on public.ads;
create trigger ads_touch before update on public.ads
  for each row execute function public.touch_updated_at();

-- ------------------------------------------------------- read-only public access
alter table public.app_release enable row level security;
alter table public.ads enable row level security;

drop policy if exists "Anyone can read the release" on public.app_release;
create policy "Anyone can read the release" on public.app_release
  for select to anon, authenticated using (true);

drop policy if exists "Anyone can read ads" on public.ads;
create policy "Anyone can read ads" on public.ads
  for select to anon, authenticated using (true);

-- No insert/update/delete policies: the public key can't change anything.
revoke insert, update, delete, truncate on public.app_release, public.ads from anon, authenticated;
grant select on public.app_release, public.ads to anon, authenticated;

-- -------------------------------------------------------------------- storage
-- Public bucket: anyone can view the pictures by their link; only you can upload.
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('ads', 'ads', true, 1048576, array['image/png', 'image/jpeg', 'image/webp', 'image/gif'])
on conflict (id) do update set public = true, file_size_limit = 1048576,
  allowed_mime_types = array['image/png', 'image/jpeg', 'image/webp', 'image/gif'];
