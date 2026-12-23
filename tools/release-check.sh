#!/usr/bin/env bash
# Run every release check for a tag on this machine and record the result.
# tools/sign-candidate.sh signs only a draft whose unsigned APK is the one checked here.
# SPDX-License-Identifier: GPL-3.0-or-later
set -Eeuo pipefail
# --retry --cause TEXT keeps the checked build and reruns only the device cells that have not passed. TEXT says
# what made them red; the record keeps it beside the red, and a check has at most one retry.
# --host-only stops after the build and the host checks, starts no emulator, and writes a record whose result is
# "host-only" (device_cells "not run"), never "pass": tools/sign-candidate.sh signs it only with --accept-host-only.
# It is for a build whose app code is the last fully checked build's and whose only change is the pinned Parseh
# archive; docs/validation-<version>.md must say which build that was.
# Every attempt, its cells, their PASS counts, their reds and the subjects they did not reach (UNCHECKED lines) are
# kept under build/release-check/<tag>/attempts/ and in record.json (tools/release_record.py).
retry=false
host_only=false
cause=
if [[ "${1:-}" == --retry ]]; then
  retry=true; shift
  if [[ "${1:-}" == --cause && -n "${2:-}" && -n "${2// /}" ]]; then cause=$2; shift 2; else
    echo '--retry needs --cause "what made the cell red", which the record keeps beside the red.' >&2
    exit 2
  fi
fi
if [[ "${1:-}" == --host-only ]]; then host_only=true; shift; fi
if [[ $retry == true && $host_only == true ]]; then
  echo '--retry reruns device cells and --host-only runs none: use one of them.' >&2
  exit 2
fi
variant=release
if [[ ${1:-} == --provisional && $# == 5 ]]; then
  variant=provisional
  archive=$(realpath "$2")
  sha=$3
  fixtures=$(realpath "$4")
  [[ $sha =~ ^[0-9a-f]{64}$ && $(sha256sum "$archive" | cut -d' ' -f1) == "$sha" ]]
  shift 4
fi
if [[ $# != 1 ]]; then
  echo 'Usage: tools/release-check.sh [--retry --cause TEXT | --host-only] [--provisional ZIP SHA256 CHECKOUT] android-aX.Y.Z-BUILD' >&2
  exit 2
fi
tag=$1
[[ "$tag" =~ ^android-[[:alnum:]._-]+-[1-9][0-9]*$ ]]
cd "$(dirname "$0")/.."
root=$PWD
commit=$(git rev-parse --verify "refs/tags/$tag^{commit}")
source tools/android-env.sh
tools="$ANDROID_HOME/build-tools/37.0.0"

missing=()
for program in git gh jq curl unzip tar python3 adb emulator avdmanager ffmpeg xelatex dvisvgm pdftoppm kpsewhich; do
  command -v "$program" >/dev/null || missing+=("$program")
done
[[ -x "$tools/apksigner" && -x "$tools/zipalign" ]] || missing+=("build-tools;37.0.0")
emulator_version=$(emulator -version 2>/dev/null | sed -n 's/^Android emulator version \([0-9.]*\).*/\1/p' | head -1 || true)
[[ "$(printf '%s\n' 37.3.10 "$emulator_version" | sort -V | head -1)" == 37.3.10 ]] || missing+=("emulator 37.3.10 or later")
[[ -d "$ANDROID_HOME/system-images/android-36/google_apis/x86_64" ]] || missing+=("system-images;android-36;google_apis;x86_64")
for style in siunitx.sty physics.sty; do kpsewhich "$style" >/dev/null || missing+=("$style"); done
# The translator's Java is held to the reference on the real converted models (docs/translator.md).
opusmt_dist=$(realpath -m "${PARSEH_OPUSMT_DIST:-$root/../Parseh-translator-models/dist}")
[[ -f "$opusmt_dist/opus-mt-tr-en/encoder_model.int8.onnx" ]] || missing+=("the OPUS-MT models at $opusmt_dist (set PARSEH_OPUSMT_DIST)")
if (( ${#missing[@]} )); then
  echo "Install first: ${missing[*]}" >&2
  exit 1
fi
# PARSEH_CHECK_PORTS="phone tablet" moves the two emulators off ports another emulator already uses.
read -r phone_port tablet_port <<< "${PARSEH_CHECK_PORTS:-5554 5556}"
if [[ $host_only == false ]]; then
  for port in "$phone_port" "$tablet_port"; do
    if adb devices | grep -q "^emulator-$port"; then
      echo "emulator-$port is already running. Stop it first: the check needs fresh emulators." >&2
      exit 1
    fi
  done
fi

cache="$root/build/release-check"
out="$cache/$tag"
if [[ $variant == provisional ]]; then out="$cache/provisional-$tag"; fi
unsigned="$out/app-$variant-unsigned.apk"
app="$out/app-debug.apk"
sender="$out/sender-debug.apk"
if [[ $retry == true ]]; then
  if [[ $variant == release ]]; then sha=$(jq -er .sha256 "$out/source/parseh.lock"); fi
  jq -e --arg commit "$commit" '.commit == $commit' "$out/host.json" >/dev/null 2>&1 &&
    [[ "$(sha256sum "$unsigned" | cut -d' ' -f1)" == "$(jq -r .unsigned_sha256 "$out/host.json")" ]] || {
    echo "Nothing to retry: run tools/release-check.sh $tag first." >&2
    exit 1
  }
  if [[ $variant == provisional ]]; then
    [[ $(sha256sum "$out/parseh.zip" | cut -d' ' -f1) == "$sha" ]]
  fi
  rm -f "$out/record.json"
else
  rm -rf -- "$out"
fi
mkdir -p "$out/cells"
record="$out/record.txt"
records() { python3 -B "$root/tools/release_record.py" "$@"; }
mode=full
if [[ $retry == true ]]; then mode=retry; fi
if [[ $host_only == true ]]; then mode=host-only; fi
records begin "$out" --mode "$mode" --commit "$commit" ${cause:+--cause "$cause"}
note() { printf '%s %s\n' "$(date -u +%FT%TZ)" "$*" | tee -a "$record"; }
cleanup() {
  if [[ $host_only == true ]]; then return 0; fi   # it started no emulator, so it stops none
  for port in "$phone_port" "$tablet_port"; do adb -s "emulator-$port" emu kill >/dev/null 2>&1 || true; done
}
trap cleanup EXIT
trap 'note "FAIL: release check stopped at line $LINENO: $BASH_COMMAND"' ERR
if [[ $retry == true ]]; then
  note "Retrying the device cells of $tag that have not passed"
else
note "Release check of $tag at $commit"

# 1. Build from a clean clone of the tag, exactly as GitHub does. A real .git directory
#    lets the Android build record the commit in META-INF/version-control-info.textproto.
git clone -q --no-checkout "$root" "$out/source"
git -C "$out/source" checkout -q --detach "$commit"
digest=$(jq -er .sha256 gradle/wheelhouse.lock)
wheels="$cache/wheels-$digest"
if [[ ! -s "$wheels/wheelhouse/models/spacy_ontonotes.zip" ]]; then
  rm -rf -- "$wheels" && mkdir -p "$wheels"
  (cd "$out/source" && RUNNER_TEMP="$wheels" bash .github/workflows/stage-wheels.sh)
fi
gradle_args=(--no-daemon "-PandroidWheels=$wheels/wheelhouse")
if [[ -n "${PARSEH_BUILD_PYTHON:-}" ]]; then gradle_args+=("-PbuildPython=$PARSEH_BUILD_PYTHON"); fi
if [[ $variant == provisional ]]; then
  gradle_args+=("-PparsehArchive=$archive" "-PparsehSha256=$sha")
else
  sha=$(jq -er .sha256 "$out/source/parseh.lock")
fi
note "Building $variant, debug and share-sender APKs"
(cd "$out/source" && SOURCE_DATE_EPOCH=0 PYTHONHASHSEED=0 ./gradlew "${gradle_args[@]}" \
  ":app:assemble${variant^}" :app:assembleDebug :tests:sender:assembleDebug) > "$out/build.log" 2>&1 || {
  note "FAIL: build (see $out/build.log)"; exit 1; }
cp "$out/source/app/build/outputs/apk/$variant/app-$variant-unsigned.apk" "$unsigned"
cp "$out/source/app/build/outputs/apk/debug/app-debug.apk" "$app"
cp "$out/source/tests/sender/build/outputs/apk/debug/sender-debug.apk" "$sender"
unsigned_sha=$(sha256sum "$unsigned" | cut -d' ' -f1)
note "Unsigned $variant APK $unsigned_sha"

# 2. Host checks.
host() {
  local name=$1; shift
  if (cd "$out/source" && "$@") >> "$out/host.log" 2>&1; then note "PASS: $name"; else note "FAIL: $name (see $out/host.log)"; exit 1; fi
}
host "unit tests" python3 -B -m unittest discover -s tests
# The reports must exist, hold at least one test, and none skipped or failed (a missing report is red).
host "translator against the reference" bash -c "SOURCE_DATE_EPOCH=0 PYTHONHASHSEED=0 ./gradlew ${gradle_args[*]} \
  :app:testDebugUnitTest -PopusmtDist='$opusmt_dist' && python3 -B '$root/tools/release_record.py' junit app/build/test-results/testDebugUnitTest"
host "interrupted private-tree update" python3 -B tests/android/storage_update.py "$app"
host "payload matches $variant checksum" bash -c \
  "test \"\$(unzip -p '$unsigned' assets/parseh.zip | sha256sum | cut -d' ' -f1)\" = \"$sha\""
host "16 KB zip alignment" "$tools/zipalign" -c -P 16 4 "$unsigned"
host "16 KB ELF alignment" python3 -B tools/native_alignment.py "$unsigned"
if [[ $variant == provisional ]]; then
  host "provisional identity" python3 -c 'from tools.release_apk import check_identity; import sys; check_identity(*sys.argv[1:])' \
    "$unsigned" "$tag" "$(basename "$archive" .zip | cut -d- -f2)" "$sha"
else
  host "release identity" python3 tools/release_apk.py "$tag" "$unsigned"
fi

# 3. The computer side of the device suites: Parseh's own fixtures at the pinned commit, and its job tools.
upstream_commit=$(unzip -p "$unsigned" assets/parseh.zip > "$out/parseh.zip" && unzip -p "$out/parseh.zip" '*/.parseh-release.json' | jq -er .commit)
[[ "$upstream_commit" =~ ^[0-9a-f]{40}$ ]]
# A git fetch, not GitHub's tarball: the tarball leaves out tests/, which Parseh marks export-ignore.
git init -q "$out/upstream"
if [[ $variant == provisional ]]; then
  [[ $(git -C "$fixtures" rev-parse HEAD) == "$upstream_commit" ]]
  git -C "$out/upstream" fetch -q --depth 1 "$fixtures" HEAD
else
  git -C "$out/upstream" fetch -q --depth 1 https://github.com/parseh-io/Parseh.git "$upstream_commit"
fi
git -C "$out/upstream" checkout -q --detach FETCH_HEAD
test -f "$out/upstream/tests/app_add_fixtures.py"
jq -n --arg commit "$commit" --arg unsigned "$unsigned_sha" '{commit: $commit, unsigned_sha256: $unsigned}' > "$out/host.json"
fi
unsigned_sha=$(jq -r .unsigned_sha256 "$out/host.json")
write_record() {   # result "pass" only when the four cells passed; "host-only" when no device ran
  records finish "$out" --variant "$variant" --payload "$sha" --tag "$tag" --commit "$commit" \
    --unsigned "$unsigned_sha" --debug "$(sha256sum "$app" | cut -d' ' -f1)"
}
if [[ $host_only == true ]]; then
  write_record
  note "HOST-ONLY: host checks of $tag passed; the device cells were NOT run, and record.json says host-only, not pass. Unsigned SHA-256 $unsigned_sha"
  exit 0
fi
venv="$cache/venv"
suite_python=${PARSEH_SUITE_PYTHON:-${PARSEH_BUILD_PYTHON:-$(command -v python3.12 || command -v python3)}}
if ! "$venv/bin/python" -c 'import websockets, cryptography, numpy, PIL, fitz' 2>/dev/null; then
  rm -rf -- "$venv"
  "$suite_python" -m venv "$venv"
  "$venv/bin/pip" install -q 'websockets==15.0.1' cryptography numpy pillow 'PyMuPDF>=1.24'
  "$venv/bin/python" -c 'import websockets, cryptography, numpy, PIL, fitz'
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
  # Software drawing needs emulator 37.3.10 or later: 37.2.13 crashed in SwiftShader during film playback.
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
  # Keep the device log, across any adb reconnection, for diagnosing a failed cell.
  ( while true; do
      adb -s "$serial" wait-for-device
      adb -s "$serial" logcat -b all -v threadtime
      echo "--- adb lost $serial at $(date -u +%FT%TZ)"
      sleep 1
    done ) > "$out/cells/$label-$orientation.logcat" 2>&1 &
  local logcat=$!
  local status=0
  SERIAL=$serial ORIENTATION=$orientation DENY_NOTIFICATIONS=$deny TIMEOUT_WORKER=$timeout \
    APP=$app SENDER=$sender UNSIGNED=$unsigned UPSTREAM="$out/upstream" PYTHON="$venv/bin/python" SOURCE="$out/source" \
    bash tools/acceptance/run-cell.sh > "$log" 2>&1 || status=$?
  pkill -P "$logcat" 2>/dev/null || true
  kill "$logcat" 2>/dev/null || true
  adb -s "$serial" emu kill >/dev/null 2>&1 || true
  wait "$pid" 2>/dev/null || true
  return "$status"
}
run_cell() {
  local avd=$1 port=$2 label=$3 orientation=$4 deny=$5 timeout=$6 name="$3-$4"
  if [[ "$(cat "$out/cells/$name.result" 2>/dev/null)" == pass ]]; then return 0; fi
  # Keep an earlier attempt's logs beside the new ones.
  local attempt=1
  while [[ -e "$out/cells/attempt-$attempt/$name.log" ]]; do attempt=$((attempt + 1)); done
  if [[ -e "$out/cells/$name.log" ]]; then
    mkdir -p "$out/cells/attempt-$attempt"
    mv "$out/cells/$name".* "$out/cells/attempt-$attempt/"
  fi
  if cell "$avd" "$port" "$label" "$orientation" "$deny" "$timeout"; then
    echo pass > "$out/cells/$name.result"; records cell "$out" "$name" pass "$out/cells/$name.log"
    note "PASS: $label $orientation"
  else
    echo fail > "$out/cells/$name.result"; records cell "$out" "$name" fail "$out/cells/$name.log"
    note "FAIL: $label $orientation (see $out/cells/$name.log)"; return 1
  fi
}
lane() {
  local avd=$1 port=$2 label=$3 upright_args=$4 sideways_args=$5 result=0
  run_cell "$avd" "$port" "$label" upright $upright_args || result=1
  run_cell "$avd" "$port" "$label" sideways $sideways_args || result=1
  return "$result"
}
note "Running the four device cells"
# The phone covers the hourly worker's timeout upright and refused notifications sideways, as before in CI.
lane parseh_check_phone "$phone_port" phone "false true" "true false" & phone=$!
lane parseh_check_tablet "$tablet_port" tablet "false false" "false false" & tablet=$!
result=0
wait "$phone" || result=1
wait "$tablet" || result=1
if (( result )); then
  note "FAIL: release check of $tag"
  exit 1
fi
write_record
note "PASS: release check of $tag. Unsigned SHA-256 $unsigned_sha"
