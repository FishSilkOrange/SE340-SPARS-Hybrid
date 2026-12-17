#!/usr/bin/env bash
set -euo pipefail
if (( $# < 2 )); then
    echo "Usage: STRATEGY=Serial|AABB|Hybrid collect.sh APK output_dir [scene ...]" >&2
    exit 2
fi
apk=$(realpath "$1")
out=$2
shift 2
if (( $# == 0 )); then
    set -- separate hole overlap multi contact tiny alpha text margin2 desktop-X5 shopping-X5 desktop-XT shopping-XT
fi
adb=${ADB_EXE:-adb.exe}
if [[ "${STRATEGY:-}" != "Serial" && "${STRATEGY:-}" != "AABB" && "${STRATEGY:-}" != "Hybrid" ]]; then
    echo "Set STRATEGY to Serial, AABB or Hybrid" >&2
    exit 2
fi
serial=emulator-5580
package=com.android.prf
scene_key=${SPARS_SCENE_KEY:-scene}
stats_tag=${SPARS_STATS_TAG:-SPARS_P5}
finished_pattern=${SPARS_FINISHED_PATTERN:-"event.*done"}
android() { timeout 40 "$adb" -s "$serial" "$@"; }
mkdir -p "$out"
timeout 90 "$adb" -s "$serial" wait-for-device
[[ "$(android emu avd name | tr -d '\r' | sed -n '1p')" == SE340_Pixel_9_Pro_Fold_35 ]]
boot_deadline=$((SECONDS + 300))
until [[ "$(android shell getprop sys.boot_completed | tr -d '\r')" == 1 ]]; do
    if (( SECONDS >= boot_deadline )); then
        echo "Android did not complete boot" >&2
        exit 1
    fi
    sleep 3
done
[[ "$(android shell getprop ro.build.version.sdk | tr -d '\r')" == 35 ]]
[[ "$(android shell cmd device_state print-state | tr -d '\r')" == 2 ]]
{
    date -Iseconds
    (cd "$(dirname "$apk")" && sha256sum "$(basename "$apk")")
    echo "strategy=$STRATEGY"
    android shell wm size
    android shell cat /sys/devices/system/cpu/online
    android shell dumpsys SurfaceFlinger --display-id
} > "$out/device.txt"
display=$(awk '/HWC display 0/{print $2;exit}' "$out/device.txt")
[[ "$display" =~ ^[0-9]+$ ]]
if [[ "${REUSE_DIAGNOSTIC_APK:-0}" != 1 ]]; then
    timeout 180 "$adb" -s "$serial" install -r -t "$(wslpath -w "$apk")" | tee "$out/install.txt"
fi
android shell input keyevent KEYCODE_WAKEUP
android shell wm dismiss-keyguard
for scene in "$@"; do
    [[ "$scene" =~ ^((desktop|shopping|services)-(X5|XT)|separate|hole|overlap|multi|contact|tiny|alpha|text|margin2)$ ]] || exit 2
    run="$out/$scene"
    if [[ -e "$run" ]]; then
        archive="$out/../attempts/$(basename "$out")"
        mkdir -p "$archive"
        mv -T --no-clobber "$run" "$archive/$scene-$(date +%s%N)"
    fi
    mkdir "$run"
    echo "Collecting $scene"
    android shell am force-stop "$package"
    android shell am start -W -n "$package/.MainActivity" --es "$scene_key" "$scene" --es strategy "$STRATEGY" | tee "$run/start.txt"
    pid=
    for ((attempt=0; attempt<12; attempt++)); do
        pid=$(android shell pidof "$package" | tr -d '\r\n' || true)
        if [[ "$pid" =~ ^[0-9]+$ ]]; then break; fi
        sleep 2
    done
    [[ "$pid" =~ ^[0-9]+$ ]]
    printf '%s\n' "$pid" > "$run/pid.txt"
    # Filter by PID to distinguish activity restarts, never clear device-wide logcat.
    complete=0
    for ((attempt=0; attempt<270; attempt++)); do
        android logcat -d --pid="$pid" -v raw -s "$stats_tag:V" > "$run/diagnostics.log"
        if grep -Eq "$finished_pattern" "$run/diagnostics.log"; then complete=1; break; fi
        active=$(android shell pidof "$package" | tr -d '\r\n' || true)
        if [[ "$active" != "$pid" ]]; then break; fi
        sleep 0.5
    done
    if (( complete )); then
        python3 - "$run/diagnostics.log" "$scene" "$STRATEGY" <<'CHECK'
import json,sys
from pathlib import Path
events = [json.loads(s) for s in Path(sys.argv[1]).read_text().splitlines()
          if s.strip() and not s.startswith("---------")]
frames = [e for e in events if e["event"]=="frame"]
if ([e["frame"] for e in frames] != list(range(1,7)) or
    any((e["scene"],e["strategy"]) != tuple(sys.argv[2:]) for e in frames) or
    sum(e["event"]=="done" for e in events)!=1):
    sys.exit("Incomplete validation stream or incorrect scene/strategy")
for name,field in [("submit","tasks"),("test","checks")]:
    offset = 0
    for e in events:
        if e["event"]!=name: continue
        if e["offset"]!=offset: sys.exit("Missing "+name+" chunk")
        offset += len(e["rows"])
    if offset!=frames[-1][field]: sys.exit("Incomplete "+name+" trace")
CHECK
        sleep 1
    fi
    android shell dumpsys activity activities | awk '/mResumedActivity|topResumedActivity/' > "$run/foreground.txt"
    android exec-out screencap -p -d "$display" > "$run/screen.png"
    if (( ! complete )) || [[ "$(android shell pidof "$package" | tr -d '\r\n' || true)" != "$pid" ]] ||
       ! grep -q "$package" "$run/foreground.txt"; then
        android logcat -d -t 800 AndroidRuntime:E prf-android:W ActivityTaskManager:W '*:S' > "$run/failure-logcat.txt"
        echo "Incomplete diagnostic run: $scene" >&2
        exit 1
    fi
done
android shell am force-stop "$package"
