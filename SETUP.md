# Going live: Supabase, Vercel, GitHub Releases

How it fits together:

| Part | What it does | Cost |
|---|---|---|
| **Supabase** | Two small tables: the **latest version** (update notices) and the **ads**. A storage folder for the ad pictures. | Free |
| **GitHub Releases** | Hosts the APK file people download. | Free |
| **Vercel** | Hosts the website (`site/`). | Free |

The app and the website only **read** Supabase. Only you, signed in to Supabase, can change anything.
The app never sends anything about the user or their expenses.

---

## 1. Supabase (one time, about 10 minutes)

1. Sign up at **supabase.com** (Continue with GitHub) → **New project**. Pick a name (e.g. `emerger`), a strong database password (save it), region **Mumbai** (closest to India).
2. Left menu → **SQL Editor** → **New query** → paste everything from [`supabase/setup.sql`](supabase/setup.sql) → **Run**.
   It creates the tables, makes them read-only for the public, and makes a picture folder called `ads`.
   Then run `supabase/profiles.sql` the same way (version 0.0.3 and later): it stores user profiles (name, email, 5-digit code) and daily usage counts. Only you can see them: Table Editor → `app_users`, `app_usage`, or the `app_users_summary` view.
3. Left menu → **Storage** → bucket **ads** → **Upload file** → upload `website/emerger/banner.png` and `website/emerger/popup.png` from this repository.
   Click each file → **Get URL** → copy it.
4. Left menu → **Table Editor** → **ads** → for the `banner` and `popup` rows, paste the copied link into **image_url** (replacing `YOUR-PROJECT…`). Set **link** to where a tap should go.
5. Left menu → **Project Settings** → **API Keys**. Copy:
   - the **Project URL** (`https://xxxx.supabase.co`, under Data API / General), and
   - the **publishable** key (`sb_publishable_…`; on older projects the **anon public** key).
   **Never** use or share the `secret` / `service_role` key.
6. Put them in two places (or send them to Claude to do it):
   - `emergerpay/config.py` → `SUPABASE_URL = "https://xxxx.supabase.co"` and `SUPABASE_KEY = "sb_publishable_…"`
   - `site/config.js` → `supabaseUrl` and `supabaseKey`

The public key is meant to be public (it is inside the app). With `setup.sql` it can only read.

> Free Supabase projects pause after a week with no activity. App users checking for updates keep it
> active; if it ever pauses, the app keeps showing the last ads it saved, and you resume the project
> with one click in the dashboard.

---

## 2. Your signing key (one time — the most important step)

Every update must be signed with the **same key**, or Android refuses to install it over the old app.
**If you lose the key, you can never update the app again.** If someone else gets it, they can make
fake "updates" of EMerger.

Create it on a computer with Java (or in **GitHub Codespaces** in your browser: repository page →
**Code** → **Codespaces** → **Create codespace** → **Terminal**):

```bash
keytool -genkeypair -v -keystore emerger-release.jks -alias emerger -keyalg RSA -keysize 4096 -validity 10000
```

It asks for a password (use a long one) and your name/city. Then:

- Keep `emerger-release.jks` **outside** the project folder. Never commit it, email it or paste it in a chat.
- EMerger's official key fingerprint (SHA-256) is
  `70:95:B3:80:CB:4E:46:33:7B:CE:A5:8D:30:82:98:3E:23:94:D6:C5:1D:95:EB:A4:6B:14:87:EC:54:4F:FB:D6`.
  `tools/build_release.sh` refuses to produce an APK signed with any other key.
- Back it up in two places (e.g. a password manager and an offline USB drive), together with the password.
- In Codespaces: right-click the file → **Download**, then delete it from the codespace.

---

## 3. Build the signed APK

On Linux, WSL (Windows) or a Codespace, from the repository folder:

```bash
tools/setup_build_machine.sh        # one time: system packages + build tools
export EMERGER_KEYSTORE=/path/outside/the/project/emerger-release.jks
export EMERGER_KEY_ALIAS=emerger
read -rs EMERGER_KEYSTORE_PASSWORD && export EMERGER_KEYSTORE_PASSWORD
tools/build_release.sh
```

The first build downloads the Android tools and takes 30–60 minutes; later builds take a few minutes.
Result: **`bin/EMerger.apk`**, signed with your key. The script prints the key's SHA-256 fingerprint:
write it down. It must be the same for every release.

> **Moving from the test builds:** the test APKs shared so far (0.5–0.8, numbered higher than 0.0.1) were signed with a temporary
> test key. Phones that have one must **export their data, uninstall, and install the signed version
> once**. From then on, updates install over the top and keep the data.

---

## 4. Publish the APK (GitHub Releases)

1. GitHub → repository → **Releases** → **Draft a new release**.
2. **Choose a tag**: `v0.0.1` (the version number) → **Create new tag**. Title: `EMerger 0.0.1`.
3. Attach `bin/EMerger.apk`. **The file name must be exactly `EMerger.apk`.**
4. Write what's new → **Publish release**.

This link always downloads the newest release, so it never needs changing:
`https://github.com/ritheshtechy/Emergerpay/releases/latest/download/EMerger.apk`

(The repository is public, so anyone can download it. That is what you want for the APK.)

---

## 5. The website on Vercel (one time)

1. Sign up at **vercel.com** (Continue with GitHub).
2. **Add New → Project** → import **Emergerpay** → **Root Directory: `site`** → Framework Preset: **Other** → **Deploy**.
3. You get an address like `https://emergerapp.vercel.app` (Project → Settings → Domains to change it or add your own domain).
4. In `site/index.html`, `site/robots.txt` and `site/sitemap.xml`, replace `https://emergerapp.vercel.app`
   with your real address. The contact email is set in `emergerpay/config.py` (CONTACT_EMAIL) and
   `site/index.html`; after changing it run `python tools/make_legal_pages.py`.
   Every push to GitHub redeploys the site automatically.
5. For search: **Google Search Console** → add your address → submit `/sitemap.xml`.

The site's Download button, version and size come live from Supabase (`app_release`).

---

## Everyday: change the ads

1. Supabase → **Storage** → **ads** → upload the new picture **with a new file name** (e.g. `banner-jan.png`).
   Banner: about 1080 × 156 px. Popup: about 1080 × 1350 px. PNG/JPEG/WebP, under 1 MB.
2. **Get URL** → copy.
3. **Table Editor** → **ads** → paste it into **image_url** of the row; change **link** if needed → save.

Phones pick it up within about 6 hours (the next time the app checks). To stop all ads: set **enabled**
to `false` on both rows. Popup countdown: **seconds** (3–30).

Rules the app enforces: pictures must be https links on your Supabase project (or myjobhunter.in);
links must be https.

---

## Everyday: release an update

1. Raise the version in **both** `emergerpay/__init__.py` and `buildozer.spec` (e.g. `0.0.1` → `0.0.2`).
2. Build: `tools/build_release.sh` (step 3) → `bin/EMerger.apk`.
3. Publish a GitHub release `v0.0.2` with `EMerger.apk` attached (step 4).
4. Supabase → **Table Editor** → **app_release** → set:
   - **latest_version**: `0.0.2`
   - **notes**: what's new (shown in the app and on the website)
   - **size_mb**: the APK size
   - **apk_url**: keep the `…/releases/latest/download/EMerger.apk` link
   - **min_version**: only if old versions must stop working. Anyone below it gets a notice that
     can't be closed until they update. Otherwise leave it.

Users get **"Update available"** the next time they open the app (within about 6 hours), at most once a
day. Settings → **Check for updates** checks straight away. Android always asks the user to tap
**Install**: apps outside the Play Store can't update themselves silently.
