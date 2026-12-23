# EMerger security

EMerger never moves money and never asks for a UPI PIN, card or bank login. What it protects is people's spending history: amounts, who they paid and receipt screenshots.

**The app has no password or login. EMerger's own code connects to the internet to download ads and update notices, and to store the user's profile (name, email, 5-digit code) and daily counts of app opens and expenses added in Supabase (see Profiles below). Amounts, payees, UPI IDs, notes and screenshots never leave the phone.** Receipts are read on the device and the data lives in the app's private storage, so the biggest privacy risk, data on a server, doesn't exist.

One caveat: Google's ML Kit library, which reads the screenshots offline, adds the INTERNET permission to the app and may send Google anonymous usage statistics. It doesn't send your screenshots or text. Mention this in the privacy policy and the Play Data safety form.

The backend in `emergerpay/server/` (OTP login and cloud backup) **isn't used by the app**. It's kept, hardened, for a possible future account feature. Its section below only applies if you turn accounts back on.

## What is protected

### Backend (`emergerpay/server/`, not used by the app now)
- **Production mode by default** (`EMP_ENV=production`). The server refuses to start with settings that are unsafe on the internet:
  - the console SMS sender, which writes login codes to logs;
  - the dev OTP shortcut, which returns codes in responses.

  The API docs (`/docs`, `/openapi.json`) are hidden.
- **Login codes:** 6 digits, expire after 5 minutes, stored only as a salted hash, compared in constant time.
  - **5 tries per code:** a bug where failed tries were rolled back, making guessing unlimited, is fixed and tested.
  - **Wrong codes:** 10 wrong codes in an hour lock that number for an hour.
- **SMS abuse limits** (SMS-bombing a victim, or running up your SMS bill):
  - per number: 1 code per 30 s, 5 per hour, 10 per day;
  - per IP address: 20 per hour, 100 per day;
  - whole server: `EMP_OTP_DAILY_CAP` codes per day (default 2,000).
- **Request limits:** 240 requests per minute per IP, bodies up to 1 MB, 500 records per sync, 50,000 records per user.
- **Strict input checks:** every synced field has a type, pattern and length limit, and statuses must come from a fixed list. Control characters are stripped. All SQL is parameterised.
- **Sessions:** random 256-bit tokens, stored only as hashes. They expire after 90 days, with at most 10 per user (oldest dropped). Logout and account deletion remove them.
- **Headers:** HSTS, `nosniff`, `X-Frame-Options: DENY`, `Cache-Control: no-store`, no referrer, no server banner.
- **Data deletion:** account deletion (DPDP Act) removes the user, their records, sessions and OTP history.
- **Less to attack:** the unused payee-reporting endpoints were removed.
- **Container:** runs as an unprivileged user, with pinned dependencies (`emergerpay/server/requirements.txt`).

### Android app
- **Profiles (supabase/profiles.sql):** the only upload. The public key cannot read or list the `app_users` / `app_usage` tables (RLS on, no policies, grants revoked); the app can only call four SECURITY DEFINER functions. Each phone holds a random 32-byte token; Supabase stores only its SHA-256, and update / usage / delete calls must present it, so nobody can change or delete another person's profile. Codes are unique (primary key, retry on clash); a brake limits sign-ups to 60 a minute. Delete my profile removes the row and its usage counts (cascade). Tested against PostgreSQL 16.
- **Downloads:** the ads and the latest-version row (below). ML Kit also uses the INTERNET permission (usage statistics only).
- **Supabase (update notices + ads):** the app and website only READ two tables (`app_release`, `ads`) with the project's public key. `supabase/setup.sql` turns on row-level security with select-only policies and revokes insert/update/delete from the public roles (tested on PostgreSQL). The app refuses a `secret`/`service_role` key in its settings, only accepts an `https://<project>` address, caps replies at 64 KB, and accepts ad pictures only from the project's host (or myjobhunter.in) and links/APK links only over https. Update notices open the APK link in the browser; Android still asks the user to install, and only an APK signed with the same key installs over the app. Anyone with your Supabase login controls the ads and update notices: use a strong password and two-factor sign-in.
- **Official signing certificate (SHA-256):** `70:95:B3:80:CB:4E:46:33:7B:CE:A5:8D:30:82:98:3E:23:94:D6:C5:1D:95:EB:A4:6B:14:87:EC:54:4F:FB:D6`. Genuine EMerger APKs are signed with this key; anyone can check with `apksigner verify --print-certs EMerger.apk`. The build script refuses other keys.
- **Signing key:** made by you and kept outside the repository (`*.jks`, `*.keystore` are git-ignored; `tools/build_release.sh` refuses a key inside the project and reads passwords from environment variables).
- **Ads (myjobhunter.in):** the app reads `https://myjobhunter.in/emerger/ads.json` at most every 6 hours and downloads the images it names. Only https addresses on myjobhunter.in / www.myjobhunter.in are accepted, for the file, the images, redirects and the tap-through links. The file is capped at 32 KB, each image at 1 MB / 4 megapixels, and images are re-encoded as plain PNG before display. Nothing about the user is sent (a plain `EMerger-app` user agent). If the file is missing or broken, the last good ads, or the built-in ones, are shown. Whoever can edit that file on the website controls what every user sees, so protect that website account.
- **If accounts return (server connection rules already in the code):**
  - HTTPS only; plain `http` is allowed only for a server on the same machine during development.
  - Certificates are checked against the bundled certifi list, which Android's Python lacks.
  - Release builds use a fixed server address, which users can't change.
- **Data on the phone:** stays in the app's private storage, with Android backups off (`allowBackup=false`). Receipt screenshots are kept privately and deleted with the expense or by "Delete my data".
- **Files and text shared from other apps** are treated as untrusted:
  - files over 25 MB are refused;
  - images over 40 megapixels are refused before decoding ("decompression bombs");
  - text is capped at 20,000 characters;
  - text shown on screen is escaped.
- **Screen privacy (on by default):** EMerger's screens are hidden from screenshots, screen recording and the recent-apps view.
- **Lock-screen privacy:** reminder notifications are private, so a secured lock screen shows only "You have a reminder".
- **App lock:** a 4–6 digit PIN, stored only as a salted PBKDF2 hash with 200,000 rounds. Lockouts grow with repeated failures: 30 s, 2 min, 10 min, 30 min, 1 h. Device fingerprint or screen lock can also unlock.
- **Rooted devices:** the app warns that other apps may be able to read its data.
- **Components:** only the main screen and its Share-menu entry are exported. The file provider and reminder receiver are private.
- **Automated checks:** `bandit` reports no medium or high findings. The tests cover the security rules: `tests/test_server_security.py`, `tests/test_app_security.py`, the app-lock tests, and the Android stand-in tests.

## Go-live checklist

### 1. Backend (only if you turn accounts back on)
- [ ] Create an **MSG91** account. Register a DLT sender ID and an OTP template whose OTP variable is the code.
- [ ] Deploy with `render.yaml` (Render) or the `Dockerfile` (any container host). Use a **paid plan with a persistent disk**; the free plan loses the database on restart.
- [ ] Set the secrets in the host's dashboard, never in the repository: `MSG91_AUTH_KEY`, `MSG91_TEMPLATE_ID`. Keep `EMP_ENV=production`.
- [ ] **Send one real OTP to your own number.** The MSG91 integration follows MSG91's documented v5 API but couldn't be tested here.
- [ ] Use your own domain with HTTPS (Render provides the certificate). Check `https://<your-domain>/health` returns `{"ok": true}` and `/docs` returns 404.
- [ ] Set `FORWARDED_ALLOW_IPS` to your host's load-balancer range if documented. `*` is fine only when the server can be reached only through the host's proxy (as on Render).
- [ ] Turn on encrypted daily backups of `/data/emerger.db`, and test restoring one.
- [ ] Set up uptime monitoring on `/health` and an alert on SMS spend.
- [ ] Monthly: update pinned dependencies and run `pip-audit -r emergerpay/server/requirements.txt`.

### 2. App release build
- [ ] In `emergerpay/config.py` set `ALLOW_SERVER_CHANGE = False` (it only matters if accounts return).
- [ ] Create your signing key **once, on your own computer**. Back it up somewhere safe and never commit it: losing it means you can never update the app.

  ```bash
  keytool -genkeypair -v -keystore emerger-release.keystore -alias emerger -keyalg RSA -keysize 4096 -validity 10000
  ```
- [ ] Build a signed release:

  ```bash
  export P4A_RELEASE_KEYSTORE=$HOME/keys/emerger-release.keystore
  export P4A_RELEASE_KEYSTORE_PASSWD='...'
  export P4A_RELEASE_KEYALIAS=emerger
  export P4A_RELEASE_KEYALIAS_PASSWD='...'
  buildozer android release
  ```

  For Google Play, set `android.release_artifact = aab` and enroll in **Play App Signing**.
- [ ] **Never publish a `-debug.apk`.** Debug builds let anyone with USB access read the app's data. Check with `aapt dump xmltree <apk> AndroidManifest.xml | grep debuggable`: there must be no output.
- [ ] Bump `version` in `buildozer.spec` and `emergerpay/__init__.py` for every release.

### 3. Privacy and legal (India)
- [ ] Publish a **privacy policy** that says plainly:
  - EMerger collects none of your data;
  - all data stays on the phone;
  - receipts are read on the device;
  - Google's ML Kit may send anonymous usage statistics;
  - "Delete my data" erases everything.
- [ ] Fill in Google Play's **Data safety** form to match.
- [ ] Name a contact for security reports (for example `security@<your-domain>`) in the store listing.

## Security review, 0.0.6 (December 2026)

Fixed:
- **Profiles made by scripts:** `select public.purge_unused_profiles();` (owner only) deletes
  profiles that never sent a single count, to free their codes.
- **Fake ad numbers:** daily counts are capped at what a person can reach (banner 500 views /
  50 taps, popup 5 views / 10 taps); `ad_stats_by_user.suspicious` marks odd profiles.
- **CSV formula injection:** cells starting with `= + - @` (or tab / CR, or full-width forms)
  get a leading `'`, so Excel / Sheets show them as text (`core/export.csv_safe`).
- **Shared links to EMerger's own files:** the share receiver (Java and Python) reads only
  `content://` links served by another app; `file://` links and EMerger's own providers are refused.
- **Made-up share details:** the launcher screen accepts a shared file only from `cache/shared/`
  (written by `ShareActivity`) and shows only EMerger's own error messages.

Still open:
- **Sign-up limit (kept as in 0.0.5, by choice):** one shared limit of 60 sign-ups a minute.
  Someone with a script could keep it full (blocking new sign-ups) or use up the 90,000 codes.
  Real users keep working meanwhile; their profile reaches Supabase later.
- **Old picture and TLS libraries** in the build (python-for-android defaults: libpng 1.6.37,
  libjpeg-turbo 2.0.1, OpenSSL 3.3.1). Plan: pin current versions, rebuild, retest.
- **Emails aren't verified;** anyone can sign up with someone else's address.
- **Support:** ask for both the 5-digit code and the email before changing or deleting a profile.

## Risks that remain

- **No backup:** if the phone is lost or the app uninstalled, the data is gone. Users can keep copies with Export (CSV/PDF), which they choose where to save.
- **Rooted phones:** another app with root access could read EMerger's database and screenshots (the app warns when the phone looks rooted).
- **Exports in Downloads** can be read by other apps the user has given file access to. They're created only when the user taps Export.
- **If accounts return:**
  - SMS OTP can be defeated by SIM swap.
  - The login token would sit in app storage (the Android Keystore would be stronger).
  - The rate limits assume one server process.
