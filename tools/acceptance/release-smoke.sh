#!/usr/bin/env bash
# Exercise the production build with a throwaway certificate on a fresh emulator.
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

directory=$(mktemp -d "${TMPDIR:-/tmp}/release-smoke.XXXXXXXX")
installed=false
cleanup() {
  if [[ $installed == true ]]; then
    adb -s "$serial" uninstall io.parseh.app || true
  fi
  rm -rf -- "$directory"
}
trap cleanup EXIT
keytool -genkeypair -keystore "$directory/test.p12" -storepass ephemeral-check \
  -alias fixture -keyalg RSA -validity 1 -dname 'CN=Temporary release smoke test'
"$sdk_tools/apksigner" sign --ks "$directory/test.p12" --ks-pass pass:ephemeral-check \
  --out "$directory/test.apk" "$unsigned"
adb -s "$serial" install --no-incremental "$directory/test.apk"
installed=true
# Read the page as the upgrade cell does (tests/android/screen.py): the WebView keeps its accessibility tree where the
# image allows it, Android's "not responding" is waited out, and a page whose tree stays bare is reopened once.
status=0
python3 -B - "$serial" "$(dirname "$0")/../../tests/android" <<'PY' || status=$?
import subprocess, sys, time
sys.path.insert(0, sys.argv[2])
from screen import Screen
serial = sys.argv[1]
def reopen():
    subprocess.run(["adb", "-s", serial, "shell", "am", "force-stop", "io.parseh.app"], check=False)
    subprocess.run(["adb", "-s", serial, "shell", "am", "start", "-W", "-n", "io.parseh.app/.MainActivity"],
                   check=False, capture_output=True)
screen = Screen(serial, log=lambda line: print(line, flush=True), reopen=reopen)
screen.keep_web_accessibility()
began = time.monotonic()
subprocess.run(["adb", "-s", serial, "shell", "am", "start", "-W", "-n", "io.parseh.app/.MainActivity"], check=True)
try:
    books = screen.wait("Books", timeout=240)
except AssertionError as error:
    print(f"The signed production variant did not display the mobile hub: {error}", file=sys.stderr)
    sys.exit(1)
if not (books.clickable or any(n.clickable and n.label.startswith("Books ") for n in screen.nodes())):
    print("Books is shown but cannot be touched.", file=sys.stderr)
    sys.exit(1)
print(f"PASS: the signed production variant launched and displayed the mobile hub ({time.monotonic() - began:.0f} s).",
      flush=True)
PY
adb -s "$serial" shell rm -f /data/local/tmp/webview-command-line >/dev/null 2>&1 || true
if (( status )); then
  adb -s "$serial" logcat -d -s AndroidRuntime:E chromium:E Parseh:E | tail -40
fi
exit "$status"
