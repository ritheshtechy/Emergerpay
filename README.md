# EMerger

Pay in any UPI app, share the receipt to EMerger, and see where every rupee goes.

![EMerger screens](docs/screens.png)

## How it works

1. Pay in Google Pay, PhonePe, Paytm, BHIM or any bank's UPI app, as usual.
2. On the payment success screen, tap **Share** and choose **EMerger**.
3. EMerger opens on **Add from receipt** and reads the screenshot on the phone (Google ML Kit, offline; the image never leaves the phone). If the share carried only text, that's read instead. You can also tap **Upload screenshot** to pick a saved screenshot, or **Enter it myself**.
4. A **What was this expense?** popup shows the amount and who was paid, filled in and editable, plus the UPI ID, date and UPI reference.
5. Pick a category, add a note if you like, and tap **Confirm**. The expense is saved with its receipt screenshot.

**Paid in cash?** Tap **Cash expense** next to **Add from receipt**: enter the amount, what it was for and a category, then **Save**.

**Your own categories.** In the expense popup tap **Edit** (or **+ New**) beside Category to add a category or remove ones you don't use. Removed categories stay on past expenses, and adding the same name again brings one back. The same is in **Settings → Manage categories** (Remove / Restore).

**Reading screenshots.** The reader decodes the screenshot itself, puts see-through backgrounds on a solid colour, enlarges small images and, when no digits are found, reads a black-on-white copy again (dark mode). If nothing can be read, the reason and the image size go to **Settings → Error log**.

Then use **History** (search and filters), **Insights** (monthly total, category breakdown, top payees, budgets with 80% and 100% alerts), **Payees**, and CSV/PDF **export**.

EMerger never moves money and never asks for a UPI PIN or bank details. There is **no password or login**: on first start the user creates a profile with just a name and email, accepts the Terms & Privacy Policy, gets a 5-digit code and sees a step-by-step tutorial. Expenses, payment details and screenshots stay on the phone. Only the name, email, code and daily *counts* of app opens and expenses added go to Supabase (`supabase/profiles.sql`); never amounts, payees, UPI IDs or screenshots. (Google's ML Kit text reader may send anonymous usage statistics.)

### Why it doesn't pay QR codes itself
Earlier versions handed payments from a scanned QR to the user's UPI app. Under UPI rules, apps that aren't licensed UPI apps are refused for most payments: person-to-person ("limit exceeded" in Google Pay, "declined for security reasons" in PhonePe) and small QR-only merchants ("payment through a link is not allowed for this merchant"). So EMerger tracks payments made in any UPI app instead. Paying from inside EMerger would need a licence as a UPI app (a TPAP, with a PSP bank partner).

## Security

See **[SECURITY.md](SECURITY.md)** for the protections and the go-live checklist (backend deployment, signed release build, privacy policy).

## What's in the repo

```
main.py                         app entry point (Buildozer packages this)
buildozer.spec                  Android build settings
android/helpers/                 Java helpers; ShareActivity puts EMerger in the Share menu (images and text)
android/helpers/                Java: reminder alarms + notifications, export sharing/Downloads
android/emergerpay-helpers.aar  the built helpers (rebuild with android/helpers/build.sh)
emergerpay/
  core/                         plain Python, no UI (unit tested)
    receipt.py                  reads amount, payee, UPI ID, reference, date, status from receipt text
    service.py                  record_receipt (dedupe by UPI reference), record_cash, add/remove categories, refunds, deletes
    image_prep.py               cleaned-up copy of a screenshot for a second read
    storage.py                  local-first SQLite ledger (User, Payee, Payment, Expense, Category, Budget)
    categories.py               16 default categories + merchant category code mapping
    insights.py                 monthly summary, category breakdown, top payees, budgets
    export.py                   CSV / PDF export (ReportLab, or Pillow on Android)
    security.py                 app lock PIN (salted PBKDF2, lockout)
    reminders.py                daily "tag your spends" reminder
    sync.py                     backup/sync client for the server
    upi.py, status.py           UPI helpers and payment-status rules (used by the ledger)
  platform/
    android.py                  pyjnius: Share intents, ML Kit OCR, alarms, notifications, sharing,
                                device unlock, gallery picker
    desktop.py                  desktop version for development (OCR via Tesseract if installed)
  ui/                           Kivy screens: home, add from receipt, history, details, insights,
                                categories, budgets, payees, settings, lock
  server/                       FastAPI backend (OTP login, backup/sync); not used by the app now
  assets/                       icon, splash, EMergerSans font (Roboto + Noto Sans Tamil)
tests/                          pytest suite (core, receipts, server/sync, Android code via stand-ins)
tools/ui_full_test.py           end-to-end UI test that taps through every screen and button
tools/build_tamil_font.py       rebuilds the merged font
```

The Android package ID stays `org.emerger.emergerpay`, so new versions install over existing ones and keep their data.

## Run it

```bash
pip install -r requirements.txt
```

**Tests.** `tests/test_android_platform.py` also needs a JDK and `pyjnius`: it runs the Android code through pyjnius against stand-in Android classes.

```bash
python -m pytest
```

**Full UI test.** It taps through everything: adding receipts (screenshot, text, upload, manual, duplicate, while locked), the kept receipt in details, history filters, refund and delete, insights, budgets, categories, payees, reminders, exports, screen privacy, app lock, language, error log and deleting data.

```bash
xvfb-run -a python tools/ui_full_test.py screenshots/
```

**Backend (not used by the app now; development).** `EMP_DEV_OTP=1` returns the OTP in the response, so you can test without an SMS gateway. Production mode (the default) refuses both settings; see SECURITY.md.

```bash
EMP_ENV=development EMP_DEV_OTP=1 uvicorn emergerpay.server.app:create_app --factory --port 8000
```

**App on desktop.** Use **Add from receipt → Upload screenshot** (reads the image with Tesseract if installed) or **Enter it myself**.

```bash
python main.py
```

**Android APK.**

```bash
pip install buildozer cython
buildozer android debug
```

The APK lands in `bin/`. It is about 67 MB, mostly the offline text-recognition model, runs on Android 8+ (API 26–34), and covers `arm64-v8a` and `armeabi-v7a`. Notes from building it:
- `android.build_tools_version = 34.0.0` is pinned, because buildozer otherwise picks a preview build-tools release.
- With two architectures, python-for-android recreates its build venv over the old one and breaks pip (`cannot import name 'capture_logging'`). The fix is to add `shutil.rmtree('venv', ignore_errors=True)` before `python -m venv venv` in `.buildozer/android/platform/python-for-android/pythonforandroid/build.py`.
- After removing a requirement, delete its files from `build/python-installs/emergerpay` and `build/libs_collections/emergerpay` under `.buildozer/android/platform/build-*`. python-for-android otherwise keeps bundling them.
- If Gradle fails with HTTP 429 from Maven Central, or at `:packageDebug` (an intermittent packaging error), run the build again.

## Known limits and next steps

- **Not yet tested on many real phones.** How accurately ML Kit reads each UPI app's receipt layout, and whether each app's Share sends an image or text, still needs checking on devices. Every field can be corrected in the popup before confirming.
- **One action per payment.** Sharing the receipt is manual. Automatic capture would come from payment notifications (needs Notification access) or bank SMS (needs Google Play's "SMS-based money management" approval).
- **No cloud backup** (no accounts): users keep copies with Export. The hardened backend in `emergerpay/server/` can bring back optional accounts later.
- **Accessibility:** Kivy doesn't work properly with TalkBack.
- **Tamil:** shown as "Coming soon" in Settings › Language (only the main labels are translated so far). To turn it on, add "ta" to `AVAILABLE` in `emergerpay/ui/i18n.py`.
- **iOS:** not built.
- **Encryption at rest:** the database relies on Android's file-based encryption.

## Known issues

- **Some Google Pay receipts aren't read (0.6.0).** A dark-mode Google Pay receipt for ₹1 came back with no text at all, so the amount and "Paid to" stay empty and must be typed in. Receipts from other UPI apps are read. Next step: share that receipt again and check **Settings → Error log**, which records the image size and the reader's reason.

## Going live

**[SETUP.md](SETUP.md)**: Supabase (update notices + ads), your signing key, signed release builds
(`tools/build_release.sh`), GitHub Releases for the APK, and the website on Vercel (`site/`).

## Ads (myjobhunter.in)

EMerger shows a slim ad banner under the title of every page (not on the lock screen) and, once a day when the app is opened, a popup ad. The popup can be closed after a 10-second countdown. Tapping either ad opens its link in the browser. The popup is never shown over an expense being added.

**Changing the ads without updating the app.** The app reads `https://myjobhunter.in/emerger/ads.json`. Upload the three files in `website/emerger/` to that folder on myjobhunter.in:

| File | What it is |
|---|---|
| `ads.json` | which pictures to show, where a tap goes, popup countdown (3–30 s) |
| `banner.png` | the banner, 1080 × 156 px (about 7 : 1) |
| `popup.png` | the popup, 1080 × 1350 px (4 : 5) |

To change an ad, upload a picture with a **new file name** (e.g. `banner-jan.png`) and put that name in `ads.json`. Phones check the file at most every 6 hours, so new ads appear within a few hours. Set `"enabled": false` to switch all ads off. Pictures and links must be https addresses on myjobhunter.in; anything else is ignored. PNG, JPEG, WebP or GIF, up to 1 MB each.

**With Supabase set up** (see SETUP.md) the ads come from the Supabase `ads` table instead, and pictures from its `ads` storage bucket.

Until the file has been read (first start, offline, file not uploaded yet) the built-in ads in `emergerpay/assets/ads/` are shown. `python tools/make_ad_banners.py` redraws them.
