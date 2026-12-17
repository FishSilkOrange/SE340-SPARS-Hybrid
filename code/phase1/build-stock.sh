#!/usr/bin/env bash
# Usage from project root: bash code/phase1/build-stock.sh [--offline]
# JAVA_HOME=JDK 17, ANDROID_HOME=Android SDK, Gradle 7.3.3 available on PATH.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
: "${ANDROID_HOME:?Set ANDROID_HOME to the Android SDK}"
: "${JAVA_HOME:?Set JAVA_HOME to a JDK 17 installation}"
export PATH="$JAVA_HOME/bin:$PATH"
cd "$here/../experiment/Spars/prf"
python3 "$here/check_sources.py"
gradle --console=plain --no-daemon -Pandroid.injected.build.abi=x86_64 :app:assembleDebug "$@"
python3 "$here/check_sources.py"
python3 "$here/check_apk.py" app/build/outputs/apk/debug/app-debug.apk
