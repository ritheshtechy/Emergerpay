#!/usr/bin/env bash
# Builds a release APK signed with YOUR key: bin/EMerger.apk
#
# The key and its passwords come from environment variables, so they are never
# written into the project:
#   export EMERGER_KEYSTORE=/path/outside/the/project/emerger-release.jks
#   export EMERGER_KEY_ALIAS=emerger
#   read -rs EMERGER_KEYSTORE_PASSWORD && export EMERGER_KEYSTORE_PASSWORD   # typed, not shown
#   (optional) export EMERGER_KEY_PASSWORD=...   # if the key has its own password; else same as above
#   tools/build_release.sh
#
# Every update MUST be signed with the same key, or it won't install over the
# old app. Lose the key = you can never update the app again. Back it up.
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT=$(pwd)

die() { echo "error: $*" >&2; exit 1; }
: "${EMERGER_KEYSTORE:?set EMERGER_KEYSTORE to your .jks file (see SETUP.md)}"
: "${EMERGER_KEY_ALIAS:?set EMERGER_KEY_ALIAS (e.g. emerger)}"
: "${EMERGER_KEYSTORE_PASSWORD:?set EMERGER_KEYSTORE_PASSWORD}"
[ -f "$EMERGER_KEYSTORE" ] || die "no key file at $EMERGER_KEYSTORE"
KS=$(realpath "$EMERGER_KEYSTORE")
case "$KS" in "$ROOT"/*) die "keep the key OUTSIDE the project folder (it must never be committed)";; esac

VERSION=$(python3 -c "import emergerpay; print(emergerpay.__version__)")
grep -q "^version = $VERSION\$" buildozer.spec || die "buildozer.spec version doesn't match emergerpay/__init__.py ($VERSION)"
grep -q '^SUPABASE_URL = ""' emergerpay/config.py && echo "warning: SUPABASE_URL is empty: no update notices or online ads in this build" >&2

# Build tools installed by tools/setup_build_machine.sh
if [ -x "$HOME/.emerger-build/bin/buildozer" ]; then
  export VIRTUAL_ENV="$HOME/.emerger-build"     # = activated: buildozer then skips "pip --user"
  export PATH="$VIRTUAL_ENV/bin:$PATH"
fi
command -v buildozer >/dev/null || die "buildozer not found: run tools/setup_build_machine.sh first"
# Gradle 8.14 (used by the Android build) runs on Java 17-24. Codespaces default to a
# newer Java, which makes the final packaging fail in about a second: use Java 21.
java_major() { "${1:-java}" -version 2>&1 | sed -n 's/.*version "\([0-9]*\).*/\1/p' | head -1; }
J21=$(ls -d /usr/lib/jvm/java-21-openjdk-* 2>/dev/null | head -1)
CUR=$(java_major "${JAVA_HOME:+$JAVA_HOME/bin/}java")
if [ -n "$J21" ] && { [ -z "$CUR" ] || [ "$CUR" -lt 17 ] || [ "$CUR" -gt 24 ]; }; then
  export JAVA_HOME="$J21"
  export PATH="$JAVA_HOME/bin:$PATH"
fi
CUR=$(java_major "${JAVA_HOME:+$JAVA_HOME/bin/}java")
{ [ -n "$CUR" ] && [ "$CUR" -ge 17 ] && [ "$CUR" -le 24 ]; } || \
  die "Java $CUR found; the Android build needs Java 17-24 (run tools/setup_build_machine.sh)"
echo "Using Java $CUR"
# First build on this machine: let buildozer install the Android SDK parts
# (buildozer.spec skips SDK updates to keep later builds fast and repeatable).
if ! ls -d "$HOME"/.buildozer/android/platform/android-sdk/build-tools/* >/dev/null 2>&1; then
  echo "First build here: downloading the Android SDK/NDK (this takes a while)..."
  export APP_ANDROID_SKIP_UPDATE=False
fi

export P4A_RELEASE_KEYSTORE="$KS"
export P4A_RELEASE_KEYALIAS="$EMERGER_KEY_ALIAS"
export P4A_RELEASE_KEYSTORE_PASSWD="$EMERGER_KEYSTORE_PASSWORD"
export P4A_RELEASE_KEYALIAS_PASSWD="${EMERGER_KEY_PASSWORD:-$EMERGER_KEYSTORE_PASSWORD}"

# python-for-android bug: building two architectures re-runs "venv" over an
# upgraded one and breaks pip. Recreate it each time (applied once p4a is downloaded).
patch_p4a() {
  local f=.buildozer/android/platform/python-for-android/pythonforandroid/build.py
  [ -f "$f" ] || return 0
  grep -q "shutil.rmtree('venv', ignore_errors=True)" "$f" && return 0
  python3 - "$f" <<'PY'
import sys
p = sys.argv[1]
s = open(p).read()
old = "        shprint(host_python, '-m', 'venv', 'venv')"
if old in s:
    s = s.replace(old, "        shutil.rmtree('venv', ignore_errors=True)\n" + old, 1)
    open(p, "w").write(s)
    print("patched python-for-android (venv rebuild)")
PY
}

mkdir -p bin      # not in git: missing on a fresh copy

# The opening screen shows the version: redraw it for this one.
PY="${VIRTUAL_ENV:+$VIRTUAL_ENV/bin/}python3"
if "$PY" -c "import PIL" 2>/dev/null; then
  "$PY" tools/make_presplash.py
else
  echo "warning: Pillow missing (run tools/setup_build_machine.sh): the opening screen may show an old version" >&2
fi

# Install exactly the SDK parts this app is built with. Left to itself, buildozer picks
# the newest build tools (sometimes a preview that doesn't install) and then fails with
# "Aidl not found". Runs once the SDK has been downloaded (after the first try on a new machine).
ensure_sdk() {
  local sdk="$HOME/.buildozer/android/platform/android-sdk"
  local sm="$sdk/tools/bin/sdkmanager"
  [ -x "$sm" ] || return 0
  if [ ! -d "$sdk/build-tools/34.0.0" ] || [ ! -d "$sdk/platforms/android-34" ] || [ ! -d "$sdk/platform-tools" ]; then
    echo "Installing Android build tools 34.0.0 and platform 34..."
    yes | "$sm" --sdk_root="$sdk" "platform-tools" "platforms;android-34" "build-tools;34.0.0" > bin/sdk-install.log 2>&1 || true
  fi
  if [ -d "$sdk/build-tools/34.0.0" ] && [ -d "$sdk/platforms/android-34" ]; then
    export APP_ANDROID_SKIP_UPDATE=True      # have what we need: don't look for "newer"
  fi
}

# Gradle's packaging step sometimes fails once and works on the next try.
ok=""
for try in 1 2 3 4 5; do
  patch_p4a
  ensure_sdk
  if buildozer android release < <(yes) > "bin/release-build.log" 2>&1; then ok=1; break; fi
  echo "build try $try failed (see bin/release-build.log), retrying..." >&2
done
[ -n "$ok" ] || die "release build failed: see bin/release-build.log"

APK=$(ls -t bin/*-"$VERSION"-*-release.apk 2>/dev/null | head -1)
[ -n "$APK" ] || die "no signed release APK found in bin/"
APKSIGNER=$(ls -d "$HOME"/.buildozer/android/platform/android-sdk/build-tools/*/apksigner | sort -V | tail -1)
CERTS=$("$APKSIGNER" verify --print-certs "$APK") || die "APK isn't signed"
echo "$CERTS" | grep -E "Signer #1 certificate (DN|SHA-256)"
# EMerger's official signing key (SHA-256 of its certificate). Updates only install
# over the app when signed with this key, so refuse anything else.
OFFICIAL_SHA256=7095b380cb4e46337bcea58d3082983e2394d6c51d95eba46b1487ec544ffbd6
GOT=$(echo "$CERTS" | sed -n 's/^Signer #1 certificate SHA-256 digest: //p')
if [ "$GOT" != "$OFFICIAL_SHA256" ] && [ "${EMERGER_ALLOW_OTHER_KEY:-}" != "1" ]; then
  rm -f "$APK"
  die "this APK is signed with a different key ($GOT), not EMerger's official key ($OFFICIAL_SHA256). Wrong .jks file?"
fi
cp "$APK" bin/EMerger.apk
echo
echo "Signed release APK: bin/EMerger.apk (version $VERSION, $(du -m bin/EMerger.apk | cut -f1) MB)"
echo "SHA-256 of the file: $(sha256sum bin/EMerger.apk | cut -d' ' -f1)"
echo
echo "After uploading it (gh release create v$VERSION bin/EMerger.apk ...), update Supabase:"
echo "  Table Editor > app_release: latest_version = $VERSION,"
echo "  apk_sha256 = $(sha256sum bin/EMerger.apk | cut -d' ' -f1)"
echo "  (the app checks the downloaded update against this before installing it)"
