#!/usr/bin/env bash
# One time, on a fresh Ubuntu/Debian machine (GitHub Codespaces, WSL, a Linux PC):
# installs what building the EMerger APK needs. Then run tools/build_release.sh.
set -euo pipefail
SUDO=""
[ "$(id -u)" -eq 0 ] || SUDO="sudo"
$SUDO apt-get update
$SUDO apt-get install -y git zip unzip openjdk-21-jdk-headless autoconf automake libtool libltdl-dev \
  pkg-config zlib1g-dev libncurses-dev libffi-dev libssl-dev cmake build-essential python3-venv python3-pip
# Build tools in their own environment (newer Ubuntu refuses system-wide pip installs).
VENV="$HOME/.emerger-build"
python3 -m venv "$VENV"
"$VENV/bin/pip" install --quiet --upgrade pip
"$VENV/bin/pip" install --quiet "buildozer==1.6.0" "cython==0.29.37" setuptools pillow
echo
echo "Ready. Next: tools/build_release.sh (see SETUP.md step 3)."
