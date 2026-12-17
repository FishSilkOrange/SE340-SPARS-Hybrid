#!/usr/bin/env bash
# Source .local/se340build/env or supply JDK 17, Android SDK + NDK and Gradle 7.3.3.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
cd "$here/../.."
pin=2127ad480d0466d1289c1386c6cf1eb761a85c37
test "$(git -C code/upstream rev-parse HEAD)" = "$pin"
test -z "$(git -C code/upstream status --porcelain)"
mkdir -p .local
work=$(mktemp -d "$PWD/.local/timing.XXXXXX")
echo "Building under $work"
tar -C code/upstream --exclude=.idea --exclude=.gradle --exclude=.cxx --exclude=local.properties --exclude=build -cf - Spars | tar -C "$work" -xf -
cd "$work"
GIT_CEILING_DIRECTORIES="$(dirname "$work")" git apply "$here/timing.patch"
cd Spars/prf
gradle --console=plain --no-daemon -Pandroid.injected.build.abi=x86_64 :app:assembleRelease -x :app:lintVitalRelease "$@"
apk="$PWD/app/build/outputs/apk/release/app-release.apk"
python3 "$here/../phase1/check_apk.py" "$apk"
echo "APK: $apk"
