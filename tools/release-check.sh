#!/usr/bin/env bash
# Run every release check for a tag on this machine and record the result.
# tools/sign-candidate.sh signs only a draft whose unsigned APK is the one checked here.
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail
if [[ $# != 1 ]]; then
  echo 'Usage: tools/release-check.sh android-aX.Y.Z-BUILD' >&2
  exit 2
fi
tag=$1
[[ "$tag" =~ ^android-[[:alnum:]._-]+-[1-9][0-9]*$ ]]
cd "$(dirname "$0")/.."
root=$PWD
commit=$(git rev-parse --verify "refs/tags/$tag^{commit}")
: "${ANDROID_HOME:?Set ANDROID_HOME to the Android SDK}" "${JAVA_HOME:?Set JAVA_HOME to JDK 21}"
export ANDROID_SDK_ROOT=$ANDROID_HOME
export PATH="$JAVA_HOME/bin:$ANDROID_HOME/platform-tools:$ANDROID_HOME/emulator:$ANDROID_HOME/cmdline-tools/latest/bin:$PATH"
tools="$ANDROID_HOME/build-tools/37.0.0"

missing=()
for program in git gh jq curl unzip tar python3 adb emulator avdmanager ffmpeg xelatex dvisvgm pdftoppm kpsewhich; do
  command -v "$program" >/dev/null || missing+=("$program")
done
[[ -x "$tools/apksigner" && -x "$tools/zipalign" ]] || missing+=("build-tools;37.0.0")
[[ -d "$ANDROID_HOME/system-images/android-36/google_apis/x86_64" ]] || missing+=("system-images;android-36;google_apis;x86_64")
for style in siunitx.sty physics.sty; do kpsewhich "$style" >/dev/null || missing+=("$style"); done
if (( ${#missing[@]} )); then
  echo "Install first: ${missing[*]}" >&2
  exit 1
fi
for port in 5554 5556; do
  if adb devices | grep -q "^emulator-$port"; then
    echo "emulator-$port is already running. Stop it first: the check needs fresh emulators." >&2
    exit 1
  fi
done

cache="$root/build/release-check"
out="$cache/$tag"
rm -rf -- "$out"
git worktree prune
mkdir -p "$out/cells"
record="$out/record.txt"
note() { printf '%s %s\n' "$(date -u +%FT%TZ)" "$*" | tee -a "$record"; }
cleanup() {
  for port in 5554 5556; do adb -s "emulator-$port" emu kill >/dev/null 2>&1 || true; done
  git -C "$root" worktree remove --force "$out/source" >/dev/null 2>&1 || true
}
trap cleanup EXIT
note "Release check of $tag at $commit"

# 1. Build from a clean checkout of the tag, exactly as GitHub does.
git worktree add --detach "$out/source" "$commit" >/dev/null
digest=$(jq -er .sha256 gradle/wheelhouse.lock)
wheels="$cache/wheels-$digest"
if [[ ! -s "$wheels/wheelhouse/models/spacy_ontonotes.zip" ]]; then
  rm -rf -- "$wheels" && mkdir -p "$wheels"
  (cd "$out/source" && RUNNER_TEMP="$wheels" bash .github/workflows/stage-wheels.sh)
fi
gradle_args=(--no-daemon "-PandroidWheels=$wheels/wheelhouse")
if [[ -n "${PARSEH_BUILD_PYTHON:-}" ]]; then gradle_args+=("-PbuildPython=$PARSEH_BUILD_PYTHON"); fi
note "Building release, debug and share-sender APKs"
(cd "$out/source" && SOURCE_DATE_EPOCH=0 PYTHONHASHSEED=0 ./gradlew "${gradle_args[@]}" \
  :app:assembleRelease :app:assembleDebug :tests:sender:assembleDebug) > "$out/build.log" 2>&1 || {
  note "FAIL: build (see $out/build.log)"; exit 1; }
unsigned="$out/app-release-unsigned.apk"
app="$out/app-debug.apk"
sender="$out/sender-debug.apk"
cp "$out/source/app/build/outputs/apk/release/app-release-unsigned.apk" "$unsigned"
cp "$out/source/app/build/outputs/apk/debug/app-debug.apk" "$app"
cp "$out/source/tests/sender/build/outputs/apk/debug/sender-debug.apk" "$sender"
unsigned_sha=$(sha256sum "$unsigned" | cut -d' ' -f1)
note "Unsigned release APK $unsigned_sha"

# 2. Host checks.
host() {
  local name=$1; shift
  if (cd "$out/source" && "$@") >> "$out/host.log" 2>&1; then note "PASS: $name"; else note "FAIL: $name (see $out/host.log)"; exit 1; fi
}
host "unit tests" python3 -B -m unittest discover -s tests
host "interrupted private-tree update" python3 -B tests/android/storage_update.py "$app"
host "payload matches parseh.lock" bash -c \
  "test \"\$(unzip -p '$unsigned' assets/parseh.zip | sha256sum | cut -d' ' -f1)\" = \"\$(jq -r .sha256 parseh.lock)\""
host "16 KB zip alignment" "$tools/zipalign" -c -P 16 4 "$unsigned"
host "16 KB ELF alignment" python3 -B tools/native_alignment.py "$unsigned"
host "release identity" python3 tools/release_apk.py "$tag" "$unsigned"

# 3. The computer side of the device suites: Parseh's own fixtures at the pinned commit, and its job tools.
upstream_commit=$(unzip -p "$unsigned" assets/parseh.zip > "$out/parseh.zip" && unzip -p "$out/parseh.zip" '*/.parseh-release.json' | jq -er .commit)
[[ "$upstream_commit" =~ ^[0-9a-f]{40}$ ]]
mkdir -p "$out/upstream"
gh api "repos/parseh-io/Parseh/tarball/$upstream_commit" | tar -xz -C "$out/upstream" --strip-components=1
venv="$cache/venv"
if [[ ! -x "$venv/bin/python" ]]; then
  python3 -m venv "$venv"
  "$venv/bin/pip" install -q 'websockets==15.0.1' cryptography numpy pillow 'PyMuPDF>=1.24'
fi

# 4. Four device cells on fresh emulators: phone and tablet in parallel, each upright then sideways.
export ANDROID_AVD_HOME="$cache/avd"
mkdir -p "$ANDROID_AVD_HOME"
for pair in phone:pixel_7 tablet:pixel_tablet; do
  name=parseh_check_${pair%%:*}
  if [[ ! -f "$ANDROID_AVD_HOME/$name.ini" ]]; then
    echo no | avdmanager -s create avd -n "$name" -k 'system-images;android-36;google_apis;x86_64' \
      -d "${pair#*:}" -p "$ANDROID_AVD_HOME/$name.avd" >/dev/null
    printf 'disk.dataPartition.size=10G\n' >> "$ANDROID_AVD_HOME/$name.avd/config.ini"
  fi
done

cell() {
  local avd=$1 port=$2 label=$3 orientation=$4 deny=$5 timeout=$6
  local serial="emulator-$port" log="$out/cells/$label-$orientation.log"
  emulator -avd "$avd" -port "$port" -wipe-data -no-window -no-boot-anim -no-snapshot -noaudio \
    -gpu software -feature -Vulkan > "$out/cells/$label-$orientation.emulator.log" 2>&1 &
  local pid=$!
  timeout 300 adb -s "$serial" wait-for-device || { echo "emulator did not appear" >> "$log"; kill "$pid"; return 1; }
  local waited=0
  until [[ "$(adb -s "$serial" shell getprop sys.boot_completed 2>/dev/null | tr -d '\r')" == 1 ]]; do
    sleep 5; waited=$((waited + 5))
    (( waited < 600 )) || { echo "boot timed out" >> "$log"; kill "$pid"; return 1; }
  done
  for scale in window_animation_scale transition_animation_scale animator_duration_scale; do
    adb -s "$serial" shell settings put global "$scale" 0.0
  done
  local status=0
  SERIAL=$serial ORIENTATION=$orientation DENY_NOTIFICATIONS=$deny TIMEOUT_WORKER=$timeout \
    APP=$app SENDER=$sender UNSIGNED=$unsigned UPSTREAM="$out/upstream" PYTHON="$venv/bin/python" SOURCE="$out/source" \
    bash tools/acceptance/run-cell.sh > "$log" 2>&1 || status=$?
  adb -s "$serial" emu kill >/dev/null 2>&1 || true
  wait "$pid" 2>/dev/null || true
  return "$status"
}
lane() {
  local avd=$1 port=$2 label=$3 upright_args=$4 sideways_args=$5 result=0
  if cell "$avd" "$port" "$label" upright $upright_args; then note "PASS: $label upright"; else note "FAIL: $label upright (see $out/cells/$label-upright.log)"; result=1; fi
  if cell "$avd" "$port" "$label" sideways $sideways_args; then note "PASS: $label sideways"; else note "FAIL: $label sideways (see $out/cells/$label-sideways.log)"; result=1; fi
  return "$result"
}
note "Running the four device cells"
# The phone covers the hourly worker's timeout upright and refused notifications sideways, as before in CI.
lane parseh_check_phone 5554 phone "false true" "true false" & phone=$!
lane parseh_check_tablet 5556 tablet "false false" "false false" & tablet=$!
result=0
wait "$phone" || result=1
wait "$tablet" || result=1
if (( result )); then
  note "FAIL: release check of $tag"
  exit 1
fi
jq -n --arg tag "$tag" --arg commit "$commit" --arg unsigned "$unsigned_sha" \
  --arg debug "$(sha256sum "$app" | cut -d' ' -f1)" --arg finished "$(date -u +%FT%TZ)" \
  '{tag: $tag, commit: $commit, unsigned_sha256: $unsigned, debug_sha256: $debug, finished: $finished, result: "pass"}' > "$out/record.json"
note "PASS: release check of $tag. Unsigned SHA-256 $unsigned_sha"
