#!/usr/bin/env bash
# Run every release check for a tag on this machine and record the result: one command, about 30 minutes.
# tools/sign-candidate.sh signs only a draft whose unsigned APK is the one checked here.
# By default: the build, the host checks, then ONE emulator (phone, upright) for the release smoke, the upgrade cell
# from the previous build and the app's own seams; Parseh's pages inside the app only when the payload's page files
# changed (tools/release_scope.py, tests/android/pages.json). Every cell (phone and tablet, upright and sideways, with
# the long suites) runs when the app's own code changed since the previous tag, or with --all-cells; still one
# emulator at a time. --with-pages forces Parseh's pages. scope.json and record.json say what ran and why.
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
all_cells=false
with_pages=false
cause=
# --resume runs the device tier of a check that refused it because the computer was busy (see below): the build is
# kept, and it is not the one retry.
resume=false
if [[ "${1:-}" == --resume ]]; then resume=true; retry=true; shift; fi
if [[ $resume == false && "${1:-}" == --retry ]]; then
  retry=true; shift
  if [[ "${1:-}" == --cause && -n "${2:-}" && -n "${2// /}" ]]; then cause=$2; shift 2; else
    echo '--retry needs --cause "what made the cell red", which the record keeps beside the red.' >&2
    exit 2
  fi
fi
while [[ "${1:-}" == --host-only || "${1:-}" == --all-cells || "${1:-}" == --with-pages ]]; do
  case $1 in --host-only) host_only=true;; --all-cells) all_cells=true;; --with-pages) with_pages=true;; esac
  shift
done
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
  echo 'Usage: tools/release-check.sh [--resume | --retry --cause TEXT | --host-only] [--all-cells] [--with-pages] [--provisional ZIP SHA256 CHECKOUT] android-aX.Y.Z-BUILD' >&2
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
[[ -f "$opusmt_dist/opus-mt-tr-en/encoder_model.int8.onnx" ]] || missing+=("the OPUS-MT models at $opusmt_dist (python3 tools/opusmt_models.py FOLDER gets them; then set PARSEH_OPUSMT_DIST)")
if (( ${#missing[@]} )); then
  echo "Install first: ${missing[*]}" >&2
  exit 1
fi
# PARSEH_CHECK_PORTS="PORT" moves the check's one emulator off a port another emulator already uses.
read -r phone_port _ <<< "${PARSEH_CHECK_PORTS:-5554}"
if [[ $host_only == false ]] && adb devices | grep -q "^emulator-$phone_port"; then
  echo "emulator-$phone_port is already running. Stop it first: the check needs a fresh emulator." >&2
  exit 1
fi

# The caches: wheels, the suites' Python, the payload kept for the pin (PARSEH_PAYLOAD_CACHE: a release's tests
# download nothing once the pin's archive is kept), the previous tags' kept builds (PARSEH_KEPT_BUILDS: the upgrade
# cell's previous APK and payload), the emulators (PARSEH_CHECK_AVD), and this check's folder (PARSEH_CHECK_OUT).
cache=${PARSEH_CHECK_CACHE:-$root/build/release-check}
kept_builds=${PARSEH_KEPT_BUILDS:-$cache}
export PARSEH_PAYLOAD_CACHE=${PARSEH_PAYLOAD_CACHE:-$cache/payloads}
out="${PARSEH_CHECK_OUT:-$cache}/$tag"
if [[ $variant == provisional ]]; then out="${PARSEH_CHECK_OUT:-$cache}/provisional-$tag"; fi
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
if [[ $resume == true ]]; then mode=resume; fi
if [[ $host_only == true ]]; then mode=host-only; fi
records begin "$out" --mode "$mode" --commit "$commit" ${cause:+--cause "$cause"}
note() { printf '%s %s\n' "$(date -u +%FT%TZ)" "$*" | tee -a "$record"; }
emulator_pid=
relay_pid=
cleanup() {
  if [[ -n $emulator_pid ]]; then stop_emulator; fi   # only the one this check started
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
# The device suite's stand-in for an online dictionary's site is the debug build's alone (SiteFixture): none of it in
# the APK people install, and the check is seen to find it in the debug APK, so it is not passing by finding nothing.
host "no site stand-in in the $variant APK" python3 -B tools/release_fixture_check.py "$unsigned"
host "the site stand-in check finds the debug APK's" bash -c "! python3 -B tools/release_fixture_check.py '$app'"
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
  # From the local Parseh repository when it holds the commit (PARSEH_CHECKOUT, default ../Parseh): nothing downloaded.
  local_parseh=${PARSEH_CHECKOUT:-$root/../Parseh}
  if git -C "$local_parseh" cat-file -e "$upstream_commit^{commit}" 2>/dev/null; then
    git -C "$out/upstream" fetch -q --depth 1 "$local_parseh" "$upstream_commit"
  else
    git -C "$out/upstream" fetch -q --depth 1 https://github.com/parseh-io/Parseh.git "$upstream_commit"
  fi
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

# A busy computer starves the emulator: its own system apps stop answering (ANR) and every unit times out, which says
# nothing about the build (25 December 2026, load 22-27 on 24 cores). Above the limit the device tier is refused in
# plain words, never a red and never a pass; --resume runs it later and is not the one retry.
load=$(cut -d' ' -f2 /proc/loadavg)   # the 5-minute average
max_load=${PARSEH_CHECK_MAX_LOAD:-$(( $(nproc) / 2 ))}
if awk -v l="$load" -v m="$max_load" 'BEGIN { exit !(l > m) }'; then
  records busy "$out" --load "$load" --limit "$max_load" --variant "$variant" --payload "$sha" --tag "$tag" \
    --commit "$commit" --unsigned "$unsigned_sha" --debug "$(sha256sum "$app" | cut -d' ' -f1)"
  note "NOT RUN: the device tier of $tag: the computer was busy (5-minute load $load, limit $max_load). The build and the host checks are kept; run tools/release-check.sh --resume $tag when the computer is quiet."
  exit 3
fi
note "Load before the device tier: $load (limit $max_load)"

# 4. What runs on the device, and why (tools/release_scope.py writes scope.json; the first attempt plans its units).
build=$("$tools/aapt" dump badging "$unsigned" | sed -n "s/^package: name='io.parseh.app' versionCode='\([0-9]*\)'.*/\1/p")
prev_tag=$(git tag -l 'android-*' | python3 -B -c "
import sys; sys.path.insert(0, 'tests/android'); from upgrade_cell import previous_tag
print(previous_tag(sys.stdin.read().split(), $build) or '')")
prev_apk=
if [[ -n $prev_tag ]]; then
  kept=$(python3 -B -c "
import sys; sys.path.insert(0, 'tests/android'); from upgrade_cell import kept_previous
print(kept_previous(sys.argv[1], sys.argv[2])[0] or '')" "$kept_builds" "$prev_tag")
  published="$kept_builds/$prev_tag/published"
  if [[ -n $kept ]]; then
    prev_apk=$kept
  elif (cd "$published" 2>/dev/null && sha256sum -c --status parseh-android.apk.sha256); then
    prev_apk="$published/parseh-android.apk"
  elif mkdir -p "$published" && gh release download "$prev_tag" -p 'parseh-android.apk*' -D "$published" --clobber \
      -R parseh-io/Parseh-android && (cd "$published" && sha256sum -c --status parseh-android.apk.sha256); then
    prev_apk="$published/parseh-android.apk"   # downloaded once, kept for the next check
  fi
fi
if [[ $retry == false ]]; then
  scope_args=(--commit "$commit" --prev-tag "$prev_tag" --new-apk "$unsigned")
  [[ -n $prev_apk ]] && scope_args+=(--prev-apk "$prev_apk")
  [[ $all_cells == true ]] && scope_args+=(--all-cells)
  [[ $with_pages == true ]] && scope_args+=(--with-pages)
  python3 -B tools/release_scope.py decide "$out" "${scope_args[@]}" > /dev/null
  records plan "$out" --scope "$out/scope.json"
fi
note "Scope: $(jq -r '"\(.cells.set): \(.cells.reason); Parseh pages: \(.pages.suites_run | join(", ") | if . == "" then "none" else . end) (\(.pages.reason)); upgrade from \(.upgrade.from // "nothing")"' "$out/scope.json")"
mapfile -t units < <(records pending "$out")
note "Device units to run, one emulator at a time: ${units[*]}"

# 5. The device units, one after another, each on a fresh emulator of its cell (the phone's AVD for the phone cells).
export ANDROID_AVD_HOME=${PARSEH_CHECK_AVD:-$cache/avd}
mkdir -p "$ANDROID_AVD_HOME"
avd_for() {   # phone-upright -> parseh_check_phone, created on first use
  local kind=${1%%-*} device=pixel_7
  [[ $kind == tablet ]] && device=pixel_tablet
  local name=parseh_check_$kind
  if [[ ! -f "$ANDROID_AVD_HOME/$name.ini" ]]; then
    echo no | avdmanager -s create avd -n "$name" -k 'system-images;android-36;google_apis;x86_64' \
      -d "$device" -p "$ANDROID_AVD_HOME/$name.avd" >/dev/null
    printf 'disk.dataPartition.size=10G\nhw.ramSize=4096\n' >> "$ANDROID_AVD_HOME/$name.avd/config.ini"
  fi
  echo "$name"
}
serial="emulator-$phone_port"
logcat_pid=
boot_emulator() {   # boot_emulator CELL: a freshly wiped emulator, its device log kept beside the units' logs
  local cell=$1 avd
  avd=$(avd_for "$cell")
  # The emulator drops adb when the device sends one very long message, so adb reaches it through tools/adb_relay.py,
  # which keeps them short. The serial stays the same; only the emulator's own adb port is another.
  python3 -B tools/adb_relay.py "$phone_port" > "$out/cells/$cell.adb-relay.log" 2>&1 &
  relay_pid=$!
  # Software drawing needs emulator 37.3.10 or later: 37.2.13 crashed in SwiftShader during film playback.
  ANDROID_ADB_SERVER_PORT=$((phone_port + 202)) emulator -avd "$avd" -ports "$phone_port,$((phone_port + 201))" \
    -wipe-data -no-window -no-boot-anim -no-snapshot -noaudio \
    -gpu software -feature -Vulkan > "$out/cells/$cell.emulator.log" 2>&1 &
  emulator_pid=$!
  local began=$SECONDS
  timeout 300 adb -s "$serial" wait-for-device || { note "FAIL: $cell: the emulator did not appear"; return 1; }
  until [[ "$(adb -s "$serial" shell getprop sys.boot_completed 2>/dev/null | tr -d '\r')" == 1 ]]; do
    sleep 5
    (( SECONDS - began < 600 )) || { note "FAIL: $cell: boot timed out"; return 1; }
  done
  for scale in window_animation_scale transition_animation_scale animator_duration_scale; do
    adb -s "$serial" shell settings put global "$scale" 0.0
  done
  ( while kill -0 "$emulator_pid" 2>/dev/null; do
      adb -s "$serial" wait-for-device
      adb -s "$serial" logcat -b all -v threadtime
      echo "--- adb lost $serial at $(date -u +%FT%TZ)"
      sleep 1
    done ) >> "$out/cells/$cell.logcat" 2>&1 &
  logcat_pid=$!
  note "Booted $avd for $cell in $((SECONDS - began)) s"
}
stop_emulator() {   # the one emulator this check started, by its own serial and PID
  [[ -n $logcat_pid ]] && { pkill -P "$logcat_pid" 2>/dev/null; kill "$logcat_pid" 2>/dev/null; logcat_pid=; }
  adb -s "$serial" emu kill >/dev/null 2>&1 || true
  if [[ -n $emulator_pid ]]; then
    timeout 120 tail --pid="$emulator_pid" -f /dev/null || kill "$emulator_pid" 2>/dev/null || true
    emulator_pid=
  fi
  [[ -n $relay_pid ]] && { kill "$relay_pid" 2>/dev/null; relay_pid=; }
  return 0
}
expected() {   # expected UNIT: the unit's own floor, else its suite's (phone-sideways/suite, then suite)
  jq -r --arg u "$1" --arg s "${1#*/}" '.[$u] // .[$s] // 1' tests/android/expected-passes.json
}
run_unit() {   # run_unit UNIT: its own log, its own entry in the record, held to its PASS floor
  local unit=$1 cell suite name log status=0 began=$SECONDS device_log="$out/cells/$current.logcat"
  local from; from=$(( $(wc -l < "$device_log" 2>/dev/null || echo 0) + 1 ))
  name=${unit//\//__}
  log="$out/cells/$name.log"
  # An earlier attempt's log stays beside the new one.
  if [[ -e $log ]]; then local n=1; while [[ -e "$out/cells/attempt-$n/$name.log" ]]; do n=$((n + 1)); done
    mkdir -p "$out/cells/attempt-$n"; mv "$log" "$out/cells/attempt-$n/"; fi
  case $unit in
    release-smoke) bash tools/acceptance/release-smoke.sh "$serial" "$unsigned" > "$log" 2>&1 || status=$? ;;
    upgrade) PARSEH_CHECK_CACHE=$kept_builds UPGRADE_DIAGNOSTICS="$out/cells/upgrade-screens" \
        bash tools/acceptance/upgrade-cell.sh "$serial" "$unsigned" "$sender" "$out/upstream" "$prev_tag" \
        > "$log" 2>&1 || status=$? ;;
    */*)
      cell=${unit%%/*} suite=${unit#*/}
      local args=(--serial "$serial" --orientation "${cell#*-}" --app "$app" --sender "$sender"
                  --fixture-checkout "$out/upstream")
      # The phone sideways refuses notifications; the phone upright delivers the hourly worker's timeout.
      [[ $cell == phone-sideways ]] && args+=(--deny-notifications)
      case $suite in
        locked-sync) args+=(--only locked-sync --lock-case first directions recovery idle) ;;
        locked-sync-hourly) args+=(--only locked-sync --lock-case hourly)
          [[ $cell == phone-upright ]] && args+=(--timeout-worker) ;;
        locked-sync-boot) args+=(--only locked-sync --lock-case boot) ;;
        suite) ;;
        *) args+=(--only "$suite") ;;
      esac
      (cd "$out/source" && PARSEH_OPUSMT_DIST="$opusmt_dist" "$venv/bin/python" -Bu tests/android/acceptance.py "${args[@]}") > "$log" 2>&1 || status=$?
      ;;
  esac
  local floor; floor=$(expected "$unit")
  # The device log of this unit's time: another app's ANR there marks a red as the environment's.
  tail -n +"$from" "$device_log" 2>/dev/null > "$out/cells/$name.logcat-window" || true
  if (( status == 0 )); then records cell "$out" "$unit" pass "$log" --expected "$floor" --device-log "$out/cells/$name.logcat-window"
  else records cell "$out" "$unit" fail "$log" --device-log "$out/cells/$name.logcat-window"; fi
  local result; result=$(records result "$out" "$unit")
  local anrs; anrs=$(python3 -B -c "
import sys; sys.path.insert(0, 'tools'); from release_record import system_anrs
print(', '.join(system_anrs(open(sys.argv[1], errors='replace').read().splitlines())))" "$out/cells/$name.logcat-window")
  note "$([[ $result == pass ]] && echo PASS || echo FAIL): $unit ($((SECONDS - began)) s, $(grep -c '^PASS: ' "$log") PASS lines, floor $floor)${anrs:+; the environment: ANR in $anrs}"
  [[ $result == pass ]]
}
note "Running the device units"
result=0 current=
for unit in "${units[@]}"; do
  case $unit in release-smoke|upgrade) want=phone-upright ;; *) want=${unit%%/*} ;; esac
  if [[ $want != "$current" ]]; then
    [[ -n $current ]] && stop_emulator
    current=$want
    if ! boot_emulator "$want"; then
      stop_emulator; result=1
      for skipped in "${units[@]}"; do
        [[ $skipped == "$want"/* || ( $want == phone-upright && ( $skipped == upgrade || $skipped == release-smoke ) ) ]] \
          && { echo "the $want emulator did not boot" > "$out/cells/${skipped//\//__}.log"; records cell "$out" "$skipped" fail "$out/cells/${skipped//\//__}.log"; }
      done
      continue
    fi
  fi
  [[ -n $emulator_pid ]] || continue   # its cell's emulator did not boot: already recorded red
  run_unit "$unit" || result=1
done
stop_emulator
if (( result )); then
  note "FAIL: release check of $tag. $(records finish "$out" --variant "$variant" --payload "$sha" --tag "$tag" --commit "$commit" --unsigned "$unsigned_sha" --debug "$(sha256sum "$app" | cut -d' ' -f1)" 2>&1 >/dev/null || true)"
  exit 1
fi
write_record
note "PASS: release check of $tag ($(jq -r .set "$out/record.json")). Unsigned SHA-256 $unsigned_sha"
