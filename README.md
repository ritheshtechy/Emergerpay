# EMerger Pay

Scan any UPI QR, pay through your own UPI app, and tag every rupee with an expense category.

This repository is a full Python implementation of the EMerger Pay PRD (v0.1):

- **Mobile app** in [Kivy](https://kivy.org), packaged for Android with Buildozer.
- **Backend API** in FastAPI: OTP login, ledger backup and sync, and the list of payees users have reported.
- **Core library** in plain Python with no UI imports. It holds the UPI logic, ledger, rules, insights and export, and has unit tests.

EMerger Pay never holds money and never asks for a UPI PIN. It reads the QR code and launches the user's UPI app (GPay, PhonePe, Paytm, BHIM…) with a `upi://pay` intent. When the user returns, it works out the payment status and asks what the payment was for.

![screens](docs/screens_1.png)
![screens](docs/screens_2.png)

## Add any UPI payment from its receipt

Pay in any UPI app (Google Pay, PhonePe, Paytm, BHIM, bank apps). On its success screen tap **Share** and choose **EMerger Pay**. The app opens on **Add from receipt** and reads the screenshot on the phone (Google ML Kit, offline). It then asks **What was this expense?** with the amount and payee filled in and editable. Pick a category, tap **Confirm**, and it's saved. You can also tap **Upload screenshot** to pick a saved screenshot. The same receipt can't be added twice (matched by UPI reference), and a receipt for a payment you started from EMerger Pay completes that pending entry instead of adding a new one. Code: `core/receipt.py` (reading the text), `PaymentService.record_receipt`, `ui/receipt_import.py`, and `take_shared`/`ocr_image` in `platform/android.py`.

## Layout

```
main.py                         app entry point (Buildozer packages this)
buildozer.spec                  Android build config
android/extra_manifest.xml      <queries> so Android 11+ can list UPI apps
android/helpers/                Java: reminder alarms + notifications, export sharing/Downloads
android/emergerpay-helpers.aar  the built helpers (rebuild with android/helpers/build.sh)
emergerpay/
  core/                         platform-independent logic (fully tested)
    upi.py                      QR parsing/validation, intent URI, response parsing, INR formatting
    status.py                   PRD section 5 status resolution rules
    service.py                  scan -> pending -> handoff -> resolve -> categorize flow
    storage.py                  local-first SQLite ledger (User, Payee, Payment, Expense, Category, Budget)
    categories.py               16 default categories + merchant category code mapping
    insights.py                 monthly summary, category breakdown, top payees, budgets
    export.py                   CSV / PDF export
    security.py                 app lock PIN (salted PBKDF2, lockout)
    reminders.py                uncategorized + pending reminders
    sync.py                     stdlib HTTP client + push/pull/restore
    qr_decode.py                QR decoding from images (pyzbar, OpenCV fallback)
    upi_apps.py                 known UPI apps, packages, iOS schemes
  platform/
    android.py                  pyjnius: intents, startActivityForResult, FLAG_SECURE, device auth, torch,
                                camera, reminders, sharing
    desktop.py                  desktop dev platform with a simulated UPI app
  ui/                           Kivy screens, widgets, category bottom sheet, i18n (English, Tamil)
  server/                       FastAPI backend
  assets/                       icon, splash, EMergerSans font (Roboto + Noto Sans Tamil)
tests/                          pytest suite (core, server, sync)
tools/ui_full_test.py           end-to-end UI test: taps through every screen and button
tools/ui_smoke.py               quick headless run that saves screenshots
tools/build_tamil_font.py       rebuilds the merged font
```

## Run it

```bash
pip install -r requirements.txt
```

**Tests**

```bash
python -m pytest
```

**Backend.** `EMP_DEV_OTP=1` returns the OTP in the API response so you can log in without an SMS gateway.

```bash
EMP_DEV_OTP=1 uvicorn emergerpay.server.app:create_app --factory --port 8000
```

**App on desktop.** There is no UPI app on a desktop, so "Pay with UPI app" opens a *simulated UPI app*. In it you choose what the UPI app returns: success, failure, cancel or no response. Every other step runs the real code. To scan a QR on desktop, use *Gallery* (an image file) or *Paste link* (a `upi://pay?...` string).

```bash
EMP_API_URL=http://127.0.0.1:8000 python main.py
```

**Full UI test.** This starts a local backend and taps through every screen and button: login, all payment outcomes, retry, history filters, detail actions, the category sheet, budgets, categories, settings, app lock, exports, sync, logout and deleting data. It prints each failure with the step that caused it.

```bash
xvfb-run -a python tools/ui_full_test.py screenshots/
```

**Android APK** (on Linux or macOS with the Android build tooling that Buildozer installs):

```bash
pip install buildozer cython
buildozer android debug
```

```bash
buildozer android deploy run logcat
```

In the app, set the backend address under **Server settings** on the login screen, or under Settings → Backup server. Without a server, choose **Use without an account**; everything except backup works.

The APK lands in `bin/`. It is about 47 MB, holds native code for `arm64-v8a` and `armeabi-v7a`, and runs on Android 8+ (API 26–34). Notes from building it:

- `android.build_tools_version = 34.0.0` is pinned, because buildozer otherwise picks a preview build-tools release that fails to install.
- With two architectures, the current python-for-android recreates its build venv over the old one for the second architecture. That overlays pip versions and breaks pip (`cannot import name 'capture_logging'`). The fix is to add `shutil.rmtree('venv', ignore_errors=True)` before `python -m venv venv` in `.buildozer/android/platform/python-for-android/pythonforandroid/build.py`. Building a single architecture also avoids it.
- ReportLab is left out of the Android build because its p4a recipe downloads from hg.reportlab.com. PDF export falls back to Pillow there.
- If Gradle fails with HTTP 429 from Maven Central, run the build again. It resumes from cache.

## How the PRD maps to the code

| PRD | Where |
|---|---|
| FR-1 mobile + OTP login | `server/app.py` (`/auth/otp/*`), `ui/screens.py` LoginScreen |
| FR-2 app lock (biometrics / PIN) | `core/security.py`, LockScreen; device biometrics via `KeyguardManager` confirm-credential |
| FR-3/4 camera scan, flashlight, gallery | ScanScreen + `core/qr_decode.py`; torch via `CameraManager` |
| FR-5/6 parse + validate UPI fields | `core/upi.py` `parse_upi_qr` |
| FR-7 suspicious QR warnings | `PaymentService.scan` / `amount_warnings`: duplicates, large amounts, reported payees, personal UPI IDs |
| FR-8/9 amount keypad (locked if QR has an amount), note ≤ 50 chars | AmountScreen, `parse_amount`, `clean_note` |
| FR-10/11 confirm, Pending record written before handoff | ConfirmScreen, `PaymentService.create_pending` |
| FR-12 UPI intent, preferred app | `platform/android.py` `launch_upi`; preferred app saved in settings |
| FR-13 status resolution | `core/status.py` (the exact section 5 rules), StatusCheckScreen, ResultScreen |
| FR-14 restore Pending payments after the app is killed | `App.check_open_payments` on start |
| FR-15 one-tap retry | `PaymentService.retry` |
| FR-16/17/18 category sheet, suggestions, skip | `ui/category_sheet.py`, `PaymentService.suggest_categories` (same payee → MCC → most used; top 4 chips + More) |
| FR-19 custom categories, Personal/Business | CategoriesScreen |
| FR-20 history: search + filters + edit | HistoryScreen, DetailScreen, `Storage.list_payments` |
| FR-21 monthly summary | InsightsScreen, `core/insights.py` |
| FR-22 budgets with 80% / 100% alerts | BudgetsScreen, `budget_alerts` |
| FR-23 CSV / PDF export | `core/export.py`, Settings |
| FR-24 saved payees | PayeesScreen, favourites strip on Home |
| Edge cases (section 10) | duplicate scan within 2 min, fixed amount can't be edited, offline-first, draft categories, refunds excluded from totals, no UPI app installed |
| NFRs | local-first SQLite (WAL, `synchronous=FULL`), screenshot blocking on the confirm screen, root warning, DPDP export + delete, English + Tamil |

## Known limits and next steps

- **UPI apps restrict payments started by other apps.** On a real phone, Google Pay ("limit exceeded") and PhonePe ("declined for security reasons") refused payments handed over by EMerger Pay. This is their policy for apps that aren't licensed UPI apps, and code alone can't change it. The app reduces it by sending a scanned QR exactly as scanned (it adds only the amount, when the QR has none). When a payment is declined it offers **Pay directly in UPI app**: it copies the UPI ID, opens the UPI app normally, then asks whether the payment went through and lets you tag it. Small "QR-only" merchants (PhonePe `Q…@ybl`, Paytm `paytmqr…`, BharatPe) can't be paid through a link from another app at all: under UPI rules they accept payment only by QR scan ("payment through a link is not allowed for this merchant"). For those, for person QRs, and for any payee whose hand-off was declined before, the app leads with paying inside the UPI app. Making in-app payment reliable needs a PSP/TPAP partnership (PRD Phase 4).
- **Phase 0 feasibility still has to be done on real phones.** The intent flow is written to the NPCI deep-link spec and to how UPI apps behave in practice. A debug APK builds successfully (see above), but it has not been installed on a device or tested against GPay, PhonePe, Paytm or BHIM. Some apps block intent payments to personal UPI IDs (PRD section 5). The app warns about this, but only device testing shows what actually happens.
- **iOS is not implemented.** That matches the PRD, where iOS is Phase 3. The core already handles it: `platform="ios"` always asks the user for the status. A kivy-ios platform module and app-scheme launching would still be needed.
- **SMS verification** (Phase 3, opt-in) is not implemented. Instead, the user can tap *Mark verified* after checking their bank SMS.
- **OTP SMS:** `server/sms.py` has only a console sender. Plug in a DLT-registered Indian SMS gateway before launch.
- **Encryption at rest:** the ledger lives in the app's private storage and relies on Android file-based encryption. For field-level encryption, switch to SQLCipher.
- **Reminders** use Android's inexact alarms (Doze-friendly, no special permission), so they can arrive a few minutes late. They survive a reboot.
- **Tamil:** only the main labels are translated, and switching language needs an app restart.
