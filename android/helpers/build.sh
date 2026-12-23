#!/bin/bash
# Builds android/emergerpay-helpers.aar (Java helpers + manifest entries).
#   ANDROID_JAR=~/.buildozer/android/platform/android-sdk/platforms/android-34/android.jar ./build.sh
set -euo pipefail
cd "$(dirname "$0")"
ANDROID_JAR=${ANDROID_JAR:-$HOME/.buildozer/android/platform/android-sdk/platforms/android-34/android.jar}
out=$(mktemp -d)
mkdir -p "$out/classes" "$out/aar"
# ML Kit is only needed to compile ReceiptOcr; Gradle adds it to the app at build time
# (android.gradle_dependencies). Its jars come from Gradle's cache after one app build.
CACHE=${GRADLE_CACHE:-$HOME/.gradle/caches/modules-2/files-2.1}
mkdir -p "$out/deps"
CP=""
for a in com.google.mlkit/vision-common com.google.mlkit/vision-interfaces com.google.mlkit/text-recognition \
         com.google.mlkit/common com.google.android.gms/play-services-tasks \
         com.google.android.gms/play-services-mlkit-text-recognition \
         com.google.android.gms/play-services-mlkit-text-recognition-common \
         com.google.android.gms/play-services-base com.google.android.gms/play-services-basement \
         androidx.lifecycle/lifecycle-common com.google.android.odml/image; do
  art=$(find "$CACHE/${a%%/*}/${a##*/}" \( -name '*.aar' -o -name '*.jar' \) -not -name '*sources*' 2>/dev/null \
        | sort -V | tail -1)
  if [ -z "$art" ]; then echo "missing $a in $CACHE: run 'buildozer android debug' once first" >&2; exit 1; fi
  d="$out/deps/${a##*/}"; mkdir -p "$d"
  case "$art" in
    *.aar) (cd "$d" && unzip -q -o "$art" classes.jar) ;;
    *) cp "$art" "$d/classes.jar" ;;
  esac
  CP="$CP:$d/classes.jar"
done
javac -nowarn -source 8 -target 8 -bootclasspath "$ANDROID_JAR" -classpath "${CP#:}" -d "$out/classes" \
  $(find src -name '*.java') 2>&1 | grep -v "warning: \[options\]\|^Picked up\|^Note:" || true
test -f "$out/classes/org/emerger/helpers/ReceiptOcr.class"
test -f "$out/classes/org/emerger/helpers/Reminders.class"
test -f "$out/classes/org/emerger/helpers/BiometricGate.class"
test -f "$out/classes/org/emerger/helpers/ShareActivity.class"
test -f "$out/classes/org/emerger/helpers/UpdateInstaller.class"
(cd "$out/classes" && jar cf "$out/aar/classes.jar" .)
cp AndroidManifest.xml "$out/aar/"
: > "$out/aar/R.txt"
rm -f ../emergerpay-helpers.aar
(cd "$out/aar" && jar cfM "$OLDPWD/../emergerpay-helpers.aar" AndroidManifest.xml classes.jar R.txt)
rm -rf "$out"
echo "built android/emergerpay-helpers.aar"
