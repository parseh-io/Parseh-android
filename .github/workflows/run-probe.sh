#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail

serial=emulator-5554
report="$RUNNER_TEMP/probe-report.txt"
if [[ "${TARGET_IMAGE:-}" == google_apis_ps16k ]]; then
    test "$(adb -s "$serial" shell getconf PAGE_SIZE | tr -d '\r')" = 16384
fi
adb -s "$serial" shell wm size
adb -s "$serial" shell wm density
adb -s "$serial" shell getprop ro.build.fingerprint
case "$PROBE" in
  Playback)
    status=0
    python3 diagnostics/webview/run.py upstream --serial "$serial" 2>&1 | tee "$report" || status=$?
    if [[ -n ${GITHUB_STEP_SUMMARY:-} ]]; then
      sed -n 's/^Playback result /- YouTube /p' "$report" >> "$GITHUB_STEP_SUMMARY"
    fi
    exit "$status"
    ;;
  Packages)
    shopt -s nullglob
    apks=(diagnostics/python/build/outputs/apk/debug/*.apk)
    test "${#apks[@]}" -eq 1
    apk="${apks[0]}"
    stat -c 'Probe APK size: %s bytes' "$apk"
    adb -s "$serial" install -t "$apk"
    adb -s "$serial" shell am instrument -w io.parseh.probe/.PackageProbe | tr -d '\r' | tee "$report"
    # ADB can exit successfully for a failed or crashed instrumentation.
    grep -Fx 'INSTRUMENTATION_CODE: -1' "$report"
    sed -n 's/^INSTRUMENTATION_RESULT: features=//p' "$report" |
      jq -es 'length == 1 and .[0].all_passed == true'
    ;;
  *)
    echo "Unknown diagnostic: $PROBE" >&2
    exit 2
    ;;
esac
