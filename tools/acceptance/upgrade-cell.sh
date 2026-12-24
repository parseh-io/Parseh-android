#!/usr/bin/env bash
# The upgrade cell (tests/android/upgrade_cell.py): the previous published build, updated in place by the build
# under check on a fresh emulator, keeps the device's name, a studio document and its draft, a book and a shared item.
# Usage: tools/acceptance/upgrade-cell.sh SERIAL UNSIGNED_APK SENDER_APK PARSEH_CHECKOUT [PREVIOUS_TAG]
#   UNSIGNED_APK      the release (or provisional) APK under check, unsigned
#   PARSEH_CHECKOUT   Parseh at the payload's commit: its tests/app_add_fixtures.py makes the book
#   PREVIOUS_TAG      default: the highest android-* tag whose build number is below the one under check
# The previous APK is the release check's kept unsigned build of that tag, build/release-check/<tag>/
# app-release-unsigned.apk, held to the SHA-256 its host.json recorded (byte for byte the APK GitHub built and
# tools/sign-candidate.sh signed). Only when it is not kept is the published parseh-android.apk downloaded, once, into
# build/release-check/<tag>/published/ and held to its .sha256. Both APKs are signed with one throwaway key made
# for this run, so the update is the same signer's, as it is for a person's phone; the key is deleted at the end.
# PARSEH_CHECK_CACHE moves build/release-check (a worktree can read the main checkout's kept builds).
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail
if [[ $# != 4 && $# != 5 ]]; then
  sed -n 4,8p "$0" | sed 's/^# \{0,1\}//' >&2
  exit 2
fi
serial=$1 current=$(realpath "$2") sender=$(realpath "$3") checkout=$(realpath "$4") tag=${5:-}
cd "$(dirname "$0")/../.."
root=$PWD
cache=${PARSEH_CHECK_CACHE:-$root/build/release-check}
sdk_tools="$ANDROID_HOME/build-tools/37.0.0"
test "$(adb -s "$serial" shell getprop ro.kernel.qemu | tr -d '\r')" = 1

badging=$("$sdk_tools/aapt" dump badging "$current")
code=$(sed -n "s/^package: name='io.parseh.app' versionCode='\([0-9]*\)'.*/\1/p" <<< "$badging")
current_name=$(sed -n "s/^package: .* versionName='\([^']*\)'.*/\1/p" <<< "$badging")
[[ $code =~ ^[1-9][0-9]*$ ]] || { echo "$current is not Parseh's APK" >&2; exit 1; }
if grep -Fxq application-debuggable <<< "$badging"; then
  echo 'The upgrade cell needs the non-debuggable production APK.' >&2
  exit 1
fi
if [[ -z $tag ]]; then
  tag=$(git tag -l 'android-*' | python3 -B -c "
import sys; sys.path.insert(0, 'tests/android'); from upgrade_cell import previous_tag
print(previous_tag(sys.stdin.read().split(), $code) or '')")
fi
[[ -n $tag ]] || { echo "No android-* tag below build $code to update from." >&2; exit 1; }

directory=$(mktemp -d "${TMPDIR:-/tmp}/upgrade-cell.XXXXXXXX")
cleanup() {
  adb -s "$serial" uninstall io.parseh.app >/dev/null 2>&1 || true
  adb -s "$serial" uninstall org.example.parsehsender >/dev/null 2>&1 || true
  adb -s "$serial" shell 'rm -f /sdcard/Download/upg-*' >/dev/null 2>&1 || true
  adb -s "$serial" shell rm -f /data/local/tmp/webview-command-line >/dev/null 2>&1 || true
  rm -rf -- "$directory"
}
trap cleanup EXIT

kept=$(python3 -B -c "
import sys; sys.path.insert(0, 'tests/android'); from upgrade_cell import kept_previous
path, source = kept_previous(sys.argv[1], sys.argv[2]); print(path or '-', source or '-')" "$cache" "$tag")
read -r previous source <<< "$kept"
if [[ $previous == - ]]; then
  published="$cache/$tag/published"
  if ! (cd "$published" 2>/dev/null && sha256sum -c --status parseh-android.apk.sha256); then
    mkdir -p "$published"
    gh release download "$tag" -p 'parseh-android.apk*' -D "$published" --clobber -R parseh-io/Parseh-android
    (cd "$published" && sha256sum -c --status parseh-android.apk.sha256)
  fi
  previous="$published/parseh-android.apk"
  source="the published parseh-android.apk of $tag ($(cut -d' ' -f1 "$published/parseh-android.apk.sha256"))"
fi
previous_name=$("$sdk_tools/aapt" dump badging "$previous" | sed -n "s/^package: .* versionName='\([^']*\)'.*/\1/p")
payload=$(unzip -p "$current" assets/parseh.zip > "$directory/parseh.zip" &&
  unzip -p "$directory/parseh.zip" '*/.parseh-release.json' | python3 -c 'import json,sys; print(json.load(sys.stdin)["version"])')
echo "Updating from $tag: $source"
echo "Under check: $current_name, $(sha256sum "$current" | cut -d' ' -f1)"

mkdir "$directory/fixtures"
(cd "$directory/fixtures" && PYTHONDONTWRITEBYTECODE=1 python3 -B "$checkout/tests/app_add_fixtures.py" . > /dev/null)
keytool -genkeypair -keystore "$directory/test.p12" -storepass ephemeral-check -alias fixture -keyalg RSA \
  -validity 1 -dname 'CN=Temporary upgrade cell' 2>/dev/null
for pair in "previous:$previous" "current:$current"; do
  "$sdk_tools/apksigner" sign --ks "$directory/test.p12" --ks-pass pass:ephemeral-check \
    --out "$directory/${pair%%:*}.apk" "${pair#*:}"
done
python3 -Bu tests/android/upgrade_cell.py --serial "$serial" \
  --previous "$directory/previous.apk" --previous-name "$previous_name" \
  --current "$directory/current.apk" --current-name "$current_name" --current-payload "$payload" \
  --sender "$sender" --book "$directory/fixtures/de-book.zip" ${UPGRADE_DIAGNOSTICS:+--diagnostics "$UPGRADE_DIAGNOSTICS"}
