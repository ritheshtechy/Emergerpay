# EMerger security

EMerger never moves money and never asks for a UPI PIN, card or bank login. What it protects is people's spending history: amounts, who they paid, receipt screenshots, and their mobile number. This file lists the protections, the steps to take before going live, and the risks that remain.

## What is protected

### Backend (`emergerpay/server/`)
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
- **Server connection:**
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

### 1. Backend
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
- [ ] In `emergerpay/config.py` set `API_URL = "https://<your-domain>"` and `ALLOW_SERVER_CHANGE = False`.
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
- [ ] Publish a **privacy policy** that says:
  - what is collected: mobile number, name, expenses, and receipt data (screenshots stay on the phone);
  - why it's collected;
  - how long it's kept;
  - how to delete it ("Delete my data").

  This meets the DPDP Act 2023 requirements of consent, purpose and erasure.
- [ ] Fill in Google Play's **Data safety** form to match.
- [ ] Name a contact for security reports (for example `security@<your-domain>`) in the store listing.

## Risks that remain

- **SMS OTP** can be defeated by SIM swap or SMS interception. That's acceptable for an expense tracker that can't move money, but don't add payment features on top of it.
- **The login token** sits in the app's private database. It's safe on a normal phone, but readable on a rooted one (the app warns). Moving it into the Android Keystore would be a further step.
- **No certificate pinning:** the app trusts any certificate authority in the certifi list. Pinning protects against a mis-issued certificate, but you have to update the app whenever you change certificates.
- **Rate limits** use a single-process server. They reset on restart, and per-IP limits rely on the host's proxy headers. To run several servers, move the limits to Redis and the database to PostgreSQL.
- **The server database** is protected by the host's disk encryption, not by EMerger itself.
- **Receipt reading** runs entirely on the phone (ML Kit, offline), so screenshots are never uploaded.
