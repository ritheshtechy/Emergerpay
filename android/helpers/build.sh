#!/bin/bash
# Builds android/emergerpay-helpers.aar (Java helpers + manifest entries).
#   ANDROID_JAR=~/.buildozer/android/platform/android-sdk/platforms/android-34/android.jar ./build.sh
set -euo pipefail
cd "$(dirname "$0")"
ANDROID_JAR=${ANDROID_JAR:-$HOME/.buildozer/android/platform/android-sdk/platforms/android-34/android.jar}
out=$(mktemp -d)
mkdir -p "$out/classes" "$out/aar"
javac -nowarn -source 8 -target 8 -bootclasspath "$ANDROID_JAR" -d "$out/classes" $(find src -name '*.java') 2>&1 \
  | grep -v "warning: \[options\]" || true
test -f "$out/classes/org/emerger/helpers/Reminders.class"
(cd "$out/classes" && jar cf "$out/aar/classes.jar" .)
cp AndroidManifest.xml "$out/aar/"
: > "$out/aar/R.txt"
rm -f ../emergerpay-helpers.aar
(cd "$out/aar" && jar cfM "$OLDPWD/../emergerpay-helpers.aar" AndroidManifest.xml classes.jar R.txt)
rm -rf "$out"
echo "built android/emergerpay-helpers.aar"
