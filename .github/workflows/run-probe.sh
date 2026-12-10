#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail

serial=${ANDROID_SERIAL:-emulator-5554}
report="$RUNNER_TEMP/probe-report.txt"

# Read Android's evidence while the disposable emulator is still running.
package_failure() {
    local status=$?
    if (( status == 0 )); then return; fi
    set +e
    local directory="$RUNNER_TEMP/probe-failure"
    mkdir -p "$directory"
    timeout 15 adb -s "$serial" logcat -b crash -v threadtime -d > "$directory/crash.txt" 2>&1
    timeout 15 adb -s "$serial" shell dumpsys activity exit-info io.parseh.probe > "$directory/exit-info.txt" 2>&1
    timeout 20 adb -s "$serial" logcat -b main -b system -b events -v threadtime -d > "$directory/logcat.txt" 2>&1
    timeout 10 adb -s "$serial" shell df -h /data > "$directory/storage.txt" 2>&1
    timeout 10 adb -s "$serial" shell cat /proc/meminfo > "$directory/meminfo.txt" 2>&1
    cat "$directory/exit-info.txt"
    tail -n 100 "$directory/crash.txt"
    exit "$status"
}
if [[ "${TARGET_IMAGE:-}" == google_apis_ps16k ]]; then
    test "$(adb -s "$serial" shell getconf PAGE_SIZE | tr -d '\r')" = 16384
fi
adb -s "$serial" shell wm size
adb -s "$serial" shell wm density
adb -s "$serial" shell getprop ro.build.fingerprint
case "$PROBE" in
  Playback)
    status=0
    python3 diagnostics/webview/run.py --app app/build/outputs/apk/debug/app-debug.apk --serial "$serial" 2>&1 | tee "$report" || status=$?
    if [[ -n ${GITHUB_STEP_SUMMARY:-} ]]; then
      sed -n 's/^Playback result /- YouTube /p' "$report" >> "$GITHUB_STEP_SUMMARY"
    fi
    exit "$status"
    ;;
  Packages)
    trap package_failure EXIT
    shopt -s nullglob
    apks=(diagnostics/python/build/outputs/apk/debug/*.apk)
    test "${#apks[@]}" -eq 1
    apk="${apks[0]}"
    stat -c 'Probe APK size: %s bytes' "$apk"
    adb -s "$serial" install --no-incremental -t "$apk"
    adb -s "$serial" shell am instrument -w io.parseh.probe/.PackageProbe | tr -d '\r' | tee "$report"
    # ADB can exit successfully for a failed or crashed instrumentation.
    grep -Fx 'INSTRUMENTATION_CODE: -1' "$report"
    sed -n 's/^INSTRUMENTATION_RESULT: features=//p' "$report" |
      jq -es 'length == 1 and .[0].all_passed == true and
        (.[0].features | keys == ["chinese", "heic", "identity", "jpeg", "pdf_svg", "server_import"] and all(.[]; . == "pass"))'
    ;;
  *)
    echo "Unknown diagnostic: $PROBE" >&2
    exit 2
    ;;
esac
