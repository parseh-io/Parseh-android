#!/usr/bin/env bash
# Exercise the production build with a disposable CI certificate on a fresh emulator.
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail
serial=${1:-emulator-5554}
unsigned=${2:-unsigned/app-release-unsigned.apk}
sdk_tools="$ANDROID_HOME/build-tools/37.0.0"
test "$(adb -s "$serial" shell getprop ro.kernel.qemu | tr -d '\r')" = 1
packages=$(adb -s "$serial" shell pm list packages io.parseh.app | tr -d '\r')
if grep -Fxq 'package:io.parseh.app' <<< "$packages"; then
  echo "Parseh is already installed on $serial. Use a fresh emulator." >&2
  exit 1
fi
badging=$("$sdk_tools/aapt" dump badging "$unsigned")
grep -q "^package: name='io.parseh.app' " <<< "$badging"
if grep -Fxq application-debuggable <<< "$badging"; then
  echo 'This test requires the non-debuggable production APK.' >&2
  exit 1
fi

directory=$(mktemp -d "${RUNNER_TEMP:-${TMPDIR:-/tmp}}/release-smoke.XXXXXXXX")
installed=false
cleanup() {
  if [[ $installed == true ]]; then
    adb -s "$serial" uninstall io.parseh.app || true
  fi
  rm -rf -- "$directory"
}
trap cleanup EXIT
keytool -genkeypair -keystore "$directory/test.p12" -storepass ephemeral-ci \
  -alias fixture -keyalg RSA -validity 1 -dname 'CN=Temporary CI release smoke test'
"$sdk_tools/apksigner" sign --ks "$directory/test.p12" --ks-pass pass:ephemeral-ci \
  --out "$directory/test.apk" "$unsigned"
adb -s "$serial" install --no-incremental "$directory/test.apk"
installed=true
adb -s "$serial" shell am start -W -n io.parseh.app/.MainActivity
for attempt in {1..40}; do
  if adb -s "$serial" shell uiautomator dump /data/local/tmp/parseh-window.xml >/dev/null 2>&1; then
    adb -s "$serial" shell cat /data/local/tmp/parseh-window.xml > "$directory/window.xml"
    if python3 - "$directory/window.xml" <<'PY'
import sys
from xml.etree import ElementTree

root = ElementTree.parse(sys.argv[1]).getroot()
for view in root.findall(".//node[@class='android.webkit.WebView']"):
    for control in view.iter("node"):
        labels = (control.get("text", ""), control.get("content-desc", ""))
        actionable = control.get("enabled") == "true" and control.get("clickable") == "true"
        if actionable and any(label.strip().split()[:1] == ["Books"] for label in labels):
            print("Books is accessible in the production WebView.")
            sys.exit(0)
sys.exit(1)
PY
    then
      echo 'PASS: the signed production variant launched and displayed the mobile hub.'
      exit 0
    fi
  fi
  sleep 2
done
echo 'The signed production variant did not display the mobile hub.' >&2
adb -s "$serial" logcat -d -s AndroidRuntime:E chromium:E Parseh:E
exit 1
