[app]
title = EMerger
package.name = emergerpay
package.domain = org.emerger
source.dir = .
source.include_exts = py,png,jpg,kv,ttf,txt
source.exclude_dirs = tests,tools,bin,.buildozer,.git,emergerpay/server,android,website,docs,site,supabase
source.exclude_patterns = emergerpay/assets/fonts/NotoSansTamil-Regular.ttf
version = 0.0.6

# Pillow: receipt screenshots and PDF export. (ReportLab's p4a recipe downloads from a non-GitHub host.)
requirements = python3,kivy==2.3.1,pillow,plyer,pyjnius,android,certifi

icon.filename = %(source.dir)s/emergerpay/assets/icon.png
presplash.filename = %(source.dir)s/emergerpay/assets/presplash.png
android.presplash_color = #062B25
orientation = portrait
fullscreen = 0


# EMerger itself needs no network. (Google ML Kit's library adds INTERNET when the manifests are
# merged, for its anonymous usage statistics; receipt reading itself runs offline on the phone.)
android.permissions = INTERNET, POST_NOTIFICATIONS, VIBRATE
android.api = 34
android.build_tools_version = 34.0.0
android.skip_update = True
# Android 8+ (PRD compatibility NFR)
android.minapi = 26
android.archs = arm64-v8a, armeabi-v7a
android.allow_backup = False
# Java helpers: reminders, notifications, export sharing, receipt OCR, fingerprint prompt and the
# Share-menu receiver (built by android/helpers/build.sh)
android.add_aars = android/emergerpay-helpers.aar
android.add_gradle_repositories = flatDir { dirs 'libs' }
# The Share-menu target is org.emerger.helpers.ShareActivity (android/helpers/AndroidManifest.xml):
# it copies the receipt and opens EMerger in its OWN task, so the UPI app stays separate.
# One app instance: a share opens the running app instead of a second copy
android.manifest.launch_mode = singleTask
# On-device text recognition for receipt screenshots (offline, bundled model)
android.gradle_dependencies = com.google.mlkit:text-recognition:16.0.1
android.accept_sdk_license = True
# Release builds: an APK you sign with YOUR keystore (see SECURITY.md); Play Store needs "aab".
android.release_artifact = apk
android.enable_androidx = True

[buildozer]
log_level = 2
warn_on_root = 1
