[app]
title = EMerger Pay
package.name = emergerpay
package.domain = org.emerger
source.dir = .
source.include_exts = py,png,jpg,kv,ttf,txt
source.exclude_dirs = tests,tools,bin,.buildozer,.git,emergerpay/server,android
source.exclude_patterns = emergerpay/assets/fonts/NotoSansTamil-Regular.ttf
version = 0.2.0

# pyzbar + libzbar decode QR codes from camera frames; plyer posts notifications.
# PDF export uses Pillow on Android (ReportLab's p4a recipe downloads from a non-GitHub host).
requirements = python3,kivy==2.3.1,pillow,pyzbar,libzbar,plyer,pyjnius,android

icon.filename = %(source.dir)s/emergerpay/assets/icon.png
presplash.filename = %(source.dir)s/emergerpay/assets/presplash.png
android.presplash_color = #0f6b5c
orientation = portrait
fullscreen = 0


android.permissions = CAMERA, INTERNET, ACCESS_NETWORK_STATE, POST_NOTIFICATIONS, VIBRATE, FOREGROUND_SERVICE
android.api = 34
android.build_tools_version = 34.0.0
android.skip_update = True
# Android 8+ (PRD compatibility NFR)
android.minapi = 26
android.archs = arm64-v8a, armeabi-v7a
android.allow_backup = False
# <queries> so Android 11+ lets us list installed UPI apps
android.extra_manifest_xml = ./android/extra_manifest.xml
# Java helpers: reminder alarms + notifications, export sharing (built by android/helpers/build.sh)
android.add_aars = android/emergerpay-helpers.aar
android.add_gradle_repositories = flatDir { dirs 'libs' }
# Appear in the Share menu for receipt screenshots / text
android.manifest.intent_filters = android/share_intent_filters.xml
# One app instance: a share opens the running app instead of a second copy
android.manifest.launch_mode = singleTask
# On-device text recognition for receipt screenshots (offline, bundled model)
android.gradle_dependencies = com.google.mlkit:text-recognition:16.0.1
android.accept_sdk_license = True
android.enable_androidx = True

[buildozer]
log_level = 2
warn_on_root = 1
